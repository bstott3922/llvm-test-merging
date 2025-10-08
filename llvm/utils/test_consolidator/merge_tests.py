import re
from pathlib import Path

from command_parser import CommandPipeline, parse_command_line
from common import *
from util import *

FILECHECK_DIRECTIVE_REGEX = re.compile(r"(?>[A-Za-z-][A-Za-z0-9-_]*)(?>{[A-Z][A-Z]*})?:")
FILECHECK_DIRECTIVE_SUFFIX_REGEX = re.compile("(?>((?>-LABEL)|(?>-NEXT)|(?>-NOT)|(?>-SAME)|(?>-EMPTY)|(?>-DAG)|(?>-COUNT-[0-9]*))*({?>[A-Z][A-Z]*})?:)")
FILECHECK_VARIABLE_DEFINITION_REGEX = re.compile(r"\[\[[\#\$]?(?>[A-Za-z_][A-Za-z0-9_]*)\:")
FILECHECK_VARIABLE_USAGE_REGEX = re.compile(r"\[\[[\#\$]?(?>[a-zA-Z_][a-zA-Z0-9_]*)\!:")

CONSOLIDATED_TOOL_COMMAND: dict[SupportedTool, str] = {
    SupportedTool.OPT: "optmany",
    SupportedTool.LLC: "llcmany",
}


def create_consolidated_run_directive(
    command_pipeline: CommandPipeline,
    tool: SupportedTool,
    directive: str,
    capture_stderr: bool,
    config: Config,
) -> str:
    tool_command = command_pipeline.commands[0]

    tool_name = CONSOLIDATED_TOOL_COMMAND[tool]
    tool_path = str((config.llvm_binary_directory / tool_name).absolute())

    tool_args = []
    if (
        (tool_command.file_in == "%s" or tool_command.args.has_arg("%s"))
            and not tool_command.args.has_arg("o")
    ):
        tool_args.append("-o -")

    if tool_command.file_in == "%s":
        # In the original test, the file came from stdin, so the file name would not be included in the test
        # So we use the hide-filenames flag to ensure it is hidden
        tool_args.append("-hide-filename")

    tool_args = " ".join(tool_args)

    directive = directive.replace(tool.as_str(), f"{tool_path} {tool_args}", count=1)
    directive = f"RUN: {directive}" 
    directive = directive.strip()

    return directive


def extract_check_prefixes(command_pipeline: CommandPipeline) -> list[str]:
    filecheck_command = command_pipeline.commands[1]
    assert filecheck_command.executable == "FileCheck"

    check_prefixes: list[str] = []
    check_prefixes.extend(filecheck_command.args.get_arg_values("check-prefix"))
    check_prefixes.extend(
        prefix 
        for prefixes in map(
            lambda s: s.split(","),
            filecheck_command.args.get_arg_values("check-prefixes")
        ) 
        for prefix in prefixes
    )

    # Default prefix 
    if not check_prefixes:
        check_prefixes.append("CHECK")

    return check_prefixes


def extract_filecheck_directives(path: Path, check_prefixes: list[str]) -> str:
    filecheck_directives: list[str] = []

    with open(path, "r", encoding=FILE_ENCODING) as f:
        lines = f.read().splitlines()

    for line in lines:
        directive_match = FILECHECK_DIRECTIVE_REGEX.search(line)
        if directive_match is None:
            continue

        suffix_match = FILECHECK_DIRECTIVE_SUFFIX_REGEX.search(line, pos=directive_match.start())
        assert suffix_match is not None

        check_prefix = line[directive_match.start():suffix_match.start()]
        if check_prefix in check_prefixes:
            directive = line[directive_match.start():]
            filecheck_directives.append(directive)

    return "\n".join(filecheck_directives)


def deduplicate_filecheck_variables(filecheck_directives: str, test_index: int) -> str:
    updated = filecheck_directives
    seen: set[str] = set()

    for variable_match in FILECHECK_VARIABLE_DEFINITION_REGEX.finditer(filecheck_directives):
        name = filecheck_directives[variable_match.start():variable_match.end()]
        name = name[2:-1] # Remove [[ :

        new_name = f"{name}__{test_index}"
        # update definition
        updated = updated.replace(f"[[{name}:", f"[[{new_name}:", count=1)
        if name not in seen:
            # update references
            # (dont look at this)
            updated = updated.replace(f"[[{name}]]", f"[[{new_name}]]")
            updated = updated.replace(f"[[{name} ", f"[[{new_name} ")
            updated = updated.replace(f"[[{name}+", f"[[{new_name}+")
            updated = updated.replace(f"[[{name}-", f"[[{new_name}-")

        seen.add(name)

    return updated


def merge_tests(candidate: MergeCandidate, config: Config) -> str:
    lines: list[str] = []

    command_pipeline = parse_command_line(candidate.key.run_directives[0])
    assert command_pipeline is not None

    lines.append(
        create_consolidated_run_directive(
            command_pipeline,
            candidate.key.tool,
            candidate.key.run_directives[0], 
            candidate.key.capture_stderr, 
            config
        )
    )

    lines.extend(candidate.key.other_directives)

    # Append file names for optmany
    lines.extend([
        "INPUT_FILE: " + str((config.llvm_clone_directory / test_path).absolute()) 
        for test_path in candidate.test_paths]
    )
    
    check_prefixes = extract_check_prefixes(command_pipeline)

    # Append filecheck directives
    for test_index, test_path in enumerate(candidate.test_paths):
        # Ensure FileCheck starts at the beginning of the test
        lines.extend([
            f"{check_prefixes[0]}: TEST_BEGIN",
            f"{check_prefixes[0]}-LABEL: INPUT_FILE {config.llvm_clone_directory.absolute() / test_path}",
        ])

        # Append original filecheck directives
        filecheck_directives = extract_filecheck_directives(
            config.llvm_clone_directory / test_path, 
            check_prefixes
        )
        filecheck_directives = deduplicate_filecheck_variables(filecheck_directives, test_index)

        lines.append(filecheck_directives)

        # Ensure FileCheck does not cross over the end of the test
        lines.append(
            f"{check_prefixes[0]}: TEST_END"
        )

    return "\n".join(lines)


def merge_all_tests(
    candidates: list[MergeCandidate], 
    config: Config, 
    merged_test_directory: Path, 
): 
    ensure_directory_exists(merged_test_directory)

    for (index, candidate) in tqdm_if_present(enumerate(candidates), total=len(candidates)):
        # Decide in which directory to place the merged test
        destination_directory = merged_test_directory
        if candidate.key.local_lit_cfg_directory is not None:
            destination_directory = destination_directory / candidate.key.local_lit_cfg_directory
            ensure_directory_exists(destination_directory)

        merged_test = merge_tests(candidate, config)

        with open(destination_directory / f"{index}.merged_test", "w", encoding=FILE_ENCODING) as f:
            f.write(merged_test)


