import math
import os

from command_parser import CommandArgs
from common import *
from find_merge_candidates import find_merge_candidates
from merge_tests import merge_all_tests
from util import *


def create_lit_cfg(config: Config, temporary_test_dir: Path):
    # Make site.cfg.py, stealing the built LLVM one

    build_test_dir = config.llvm_clone_directory / "build/test"
    site_cfg_name =  "lit.site.cfg.py"

    with open(build_test_dir / site_cfg_name, "r") as f:
        site_cfg_content = f.read()

    # Must replace os.path.dirname(__file__) with expected path in LLVM build dir
    dirname = path_absolute_str(build_test_dir).replace("\\", "\\\\")
    site_cfg_content = site_cfg_content.replace("os.path.dirname(__file__)", f"'{dirname}'")

    # Replace path LLVM lit.cfg.py with our one (so hacky)
    site_cfg_content = site_cfg_content.replace(
        """os.path.join(config.llvm_src_root, "test/lit.cfg.py")""",
        """os.path.join(os.path.dirname(__file__), "lit.cfg.py")""",
    )

    with open(temporary_test_dir / site_cfg_name, "w") as f:
        f.write(site_cfg_content)

    # Make lit.cfg.py, pointing test directory at our test directory

    local_cfg_name =  "lit.cfg.py"

    with open(Path(os.path.dirname(__file__)) / "lit.cfg.py", encoding=FILE_ENCODING) as f:
        local_cfg_content = f.read()

    local_cfg_content = local_cfg_content.replace(
        "@TEST_SOURCE_ROOT@",
        escape_path_str(path_absolute_str(temporary_test_dir))
    )

    with open(temporary_test_dir / local_cfg_name, "w", encoding=FILE_ENCODING) as f:
        f.write(local_cfg_content)


def copy_all_other_test_files_to_temporary_directory(
    llvm_test_directory: Path,
    temp_mergeable_directory: Path,
    temp_other_directory: Path,
    mergeable: set[Path],
):
    for path in tqdm_if_present(list(llvm_test_directory.glob("**/*"))):
        if not path.is_file() or path.name == "lit.cfg.py":
            continue
        if path in mergeable:
            copy_make_parent(path, llvm_test_directory, temp_mergeable_directory)
        else:
            copy_make_parent(path, llvm_test_directory, temp_other_directory)


def setup(
    config: Config, 
    args: CommandArgs,
    working_directory: Path,
    merged_directory: Path, 
    mergeable_directory: Path,
    other_directory: Path,
):
    setup_start = time.perf_counter()

    test_paths = list(config.llvm_test_directory.glob("**/*.ll", ))

    # Find merging candidates
    merge_candidates = profile(
        lambda: find_merge_candidates(test_paths, config),
        "Finding merge candidates",
    )

    # Get set of mergeable tests
    mergeable = set([
        config.llvm_clone_directory / merged_test_path 
        for candidate in merge_candidates 
        for merged_test_path in candidate.test_paths
    ])

    # Print merging statistics
    percent_mergeable = math.floor((len(mergeable) / len(test_paths)) * 100)
    print(f"Total tests discovered: {len(test_paths)}")
    print(f"Mergeable: {len(mergeable)} ({percent_mergeable}%)")

    # Create merged tests
    profile(
        lambda: merge_all_tests(merge_candidates, config, merged_directory),
        "Creating merged tests",
    )

    # Copy other files to temporary directories
    if args.has_arg(ARG_SKIP_COPYING_ALL_TESTS):
        print("Skipped copying other test files (run options other than mergeable-merged will not work)")
    else:
        profile(
            lambda: copy_all_other_test_files_to_temporary_directory(
                llvm_test_directory=config.llvm_test_directory,
                temp_mergeable_directory=mergeable_directory,
                temp_other_directory=other_directory,
                mergeable=mergeable,
            ), 
            "Copying all other files to temporary directory",
        )

    # Create lit cfg for temporary test suite
    create_lit_cfg(config, working_directory)

    # Copy local lit cfgs to merged and mergeable directories
    for path in config.llvm_test_directory.glob("**/lit.local.cfg"):
        copy_make_parent(path, config.llvm_test_directory, mergeable_directory)
        copy_make_parent(path, config.llvm_test_directory, merged_directory)

    setup_end = time.perf_counter()
    setup_timedelta = datetime.timedelta(seconds=(setup_end-setup_start))
    print(f"Setup completed in {setup_timedelta}")
