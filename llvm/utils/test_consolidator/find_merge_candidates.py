import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from command_parser import parse_command_line
from common import *
from merge_tests import FILECHECK_DIRECTIVE_REGEX
from util import *


CL_ARG_REGEX = re.compile("[a-zA-Z0-9-_<%'\"][a-zA-Z0-9-_<%'\"]*")

LIT_LOCAL_CONFIG_FILE_NAMES = [
    "lit.local.cfg"
]


@dataclass
class RunInfo:
    tool: SupportedTool


def extract_run_directives(lines: list[str]) -> list[str]:
    """
    From a list of test lines, extract the RUN directives
    Returns only the part of the line after "RUN:", with no leading or trailing whitespace
    """

    return [
        line.split(":", maxsplit=1)[1].strip()
        for line in lines
        if "RUN:" in line
    ]


def join_run_directives(run_directives: list[str]):
    """
    Convert...
    thing1 \
    thing2
    ...into thing1 thing2
    """

    i = 0
    while i < len(run_directives):
        if run_directives[i][len(run_directives[i]) - 1] == "\\":
            curr = run_directives[i][0:len(run_directives[i]) - 2] # Chop off \
            next = run_directives[i+1],
            run_directives[i] = f"{curr} {next}"
        else:
            i += 1


def parse_run_directive(run_directive: str) -> Optional[RunInfo]:
    """
    Can merge tests with one run directive of the form
    `{supported_tool} {params}`
    or
    `{supported_tool} {params} | FileCheck {params}`

    If merging is possible, returns RunInfo for this directive
    """

    DISALLOWED_STRINGS = [
        "-disable-output", 
        "%S", 
        "%p", 
        "%/S", 
        "%/p", 
        "%{S",
        "%{p",
        "%:S",
        "%:p",
        "pgo", 
        "function-sections",
        "basic-block-sections",
        "run-twice",
        "compile-twice",
    ]
    if any(s in run_directive for s in DISALLOWED_STRINGS):
        return None
    if "pgo" in run_directive:
        return None

    tokens = run_directive.split()
    tokens.reverse()

    command_pipeline = parse_command_line(run_directive)

    if command_pipeline is None:
        return None
    if len(command_pipeline.commands) != 2:
        return None
    if command_pipeline.commands[0].executable not in SUPPORTED_TOOLS.keys():
        return None
    if command_pipeline.commands[1].executable != "FileCheck":
        return None
    if not command_pipeline.commands[1].args.has_arg("%s"):
        return None

    # Ensure input file to tool is %s
    uses_file_in = command_pipeline.commands[0].file_in is not None
    if uses_file_in:
        if command_pipeline.commands[0].file_in != "%s":
            return None
    else:
        if not command_pipeline.commands[0].args.has_arg("%s"):
            return None


    tool = SUPPORTED_TOOLS[command_pipeline.commands[0].executable]

    return RunInfo(tool)


def extract_non_check_filecheck_directives(lines: list[str]) -> list[str]:
    """
    Extract FileCheck directives that aren't checks
    """

    NON_CHECK_DIRECTIVES = [
        "XFAIL:",
        "REQUIRES:",
        "UNSUPPORTED:",
    ]

    other_directives: list[str] = []
    for line in lines:
        if not any(
            directive in line 
            for directive in NON_CHECK_DIRECTIVES
        ): 
            continue

        # Ensure found directive is first filecheck directive on line
        match = FILECHECK_DIRECTIVE_REGEX.search(line)

        if match is None:
            continue

        match_str = line[match.start():match.end()]
        if match_str not in NON_CHECK_DIRECTIVES:
            continue

        other_directives.append(line)

    return other_directives


def get_merge_keys(test_path: Path, config: Config) -> list[MergeKey]:
    """
    If the test at `path` is suitable for merging, returns its merge key.
    Otherwise returns None.
    Tests can be merged if they have the same merge key.
    """

    try:
        with open(test_path, "r", encoding=FILE_ENCODING) as f:
            lines = f.readlines()
    except Exception as e:
        print(f"Warning: Couldn't read test file {test_path}: {e}")
        return []

    run_directives = extract_run_directives(lines)

    join_run_directives(run_directives)

    other_directives = extract_non_check_filecheck_directives(lines)

    # Search for parent directory with lit.local.cfg
    local_lit_cfg_directory = None
    for parent in test_path.parents:
        if parent == config.llvm_test_directory:
            break
        elif (parent / "lit.local.cfg").is_file():
            local_lit_cfg_directory = parent.relative_to(config.llvm_test_directory)
            break

    keys: list[MergeKey] = []
    for run_directive in run_directives:
        run_info = parse_run_directive(run_directive)
        if run_info is None:
            return []

        # FIXME detect this better (?) and adapt programs to work with these tests
        capture_stderr = "2>&1" in run_directive
        if capture_stderr:
            return []

        keys.append(MergeKey(
            tool=run_info.tool,
            run_directives=[run_directive],
            other_directives=set(other_directives),
            capture_stderr=capture_stderr,
            local_lit_cfg_directory=local_lit_cfg_directory,
        ))

    return keys


def find_merge_candidates(
    test_paths: list[Path],
    config: Config,
) -> list[MergeCandidate]:
    """
    Returns list of merge candidates sorted by number of files descending
    """

    assert config.llvm_test_directory.exists()

    # Create map of merge keys to test files with the same merge key
    mergeable_test_map: dict[MergeKey, list[Path]] = {}

    for test_path in tqdm_if_present(test_paths):
        file_path_relative_to_root = test_path.relative_to(config.llvm_clone_directory)
        keys = get_merge_keys(test_path, config)

        for key in keys:
            if key in mergeable_test_map:
                mergeable_test_map[key].append(file_path_relative_to_root)
            else:
                mergeable_test_map[key] = [file_path_relative_to_root]

    # Create list of candidates
    merge_candidates = [
        MergeCandidate(key, paths)
        for (key, paths) in mergeable_test_map.items()
        if len(paths) >= config.min_files_to_merge
    ]

    # Sort candidates by number of files descending (most promising first)
    merge_candidates.sort(key=lambda candidate: -len(candidate.test_paths))
    
    return merge_candidates

