import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from copy import copy
from command_parser import CommandArgs
from pathlib import Path

from common import *
from setup import setup
from util import *


IS_WINDOWS = platform.system() == "Windows"


def invoke_lit(test_paths: list[Path], config: Config):
    lit_args = [
        "--xunit-xml-output test_consolidator_report.xml",
        "--report-failures-only",
    ]
    lit_args.extend([path_absolute_str(p) for p in test_paths])

    if IS_WINDOWS:
        command = [
            "python3",
            path_absolute_str(config.llvm_binary_directory / "llvm-lit.py"),
        ]
        command.extend(lit_args)
        subprocess.call(" ".join(command),stdout=sys.stdout, stderr=sys.stderr)
    else:
        command = [
            path_absolute_str(config.llvm_binary_directory / "llvm-lit"),
        ]
        command.extend(lit_args)
        os.system(" ".join(command))


def benchmark(function_to_benchmark: Callable[[], None], label: str) -> int:
    """
    Benchmark `function_to_benchmark`
    Returns time from perf counter in NS
    """

    # Number of times to repeat each benchmark
    REPETITIONS = 3

    # Strategy for choosing the representative time from the repetitions
    REPETITION_RESOLUTION_STRATEGY = lambda timings: min(timings)

    print(f"Running benchmark: {label}")

    timings: list[int] = []
    for i in range(REPETITIONS):
        print(f"Repetition {i+1} of {REPETITIONS}")

        start_time = time.perf_counter_ns()
        function_to_benchmark()
        end_time = time.perf_counter_ns()

        timings.append((end_time - start_time))

    return REPETITION_RESOLUTION_STRATEGY(timings)


def benchmark_all(
    config: Config, 
    merged_directory: Path, 
    mergeable_directory: Path,
    other_directory: Path,
):
    print("Running all benchmarks")

    benchmark_results: dict[str, int] = {}

    benchmark_results["all-normal"] = benchmark(
        lambda: invoke_lit([other_directory, mergeable_directory], config),
        "All tests, no merging"
    )
    benchmark_results["all-merged"] = benchmark(
        lambda: invoke_lit([other_directory, merged_directory], config),
        "All tests, with merging"
    )
    benchmark_results["mergeable-normal"] = benchmark(
        lambda: invoke_lit([mergeable_directory], config),
        "Mergeable tests only, no merging"
    )
    benchmark_results["mergeable-merged"] = benchmark(
        lambda: invoke_lit([merged_directory], config),
        "Mergeable tests only, with merging"
    )

    with open("test_consolidation_benchmark_results.json", "w") as f:
        f.write(json.dumps(benchmark_results, indent=4))


def run_in_working_directory(working_directory: Path, args: CommandArgs):
    config_path = args.get_arg_value_or(ARG_CONFIG_PATH, DEFAULT_CONFIG_PATH)
    config = load_config(path=config_path)

    merged_directory    = working_directory / "Merged"    # Merged tests and their local lit configs
    mergeable_directory = working_directory / "Mergeable" # Mergeable (pre-merge) tests and their local lit configs
    other_directory     = working_directory / "Other"     # All files from the LLVM test directory except mergeable tests

    setup(
        config,
        args,
        working_directory,
        merged_directory,
        mergeable_directory,
        other_directory,
    )

    commands = {
        "q": 
            lambda: exit(0),
        "help":
            lambda: print(f"Available commands: {list(commands.keys())}"),
        "all-normal": 
            lambda: invoke_lit([other_directory, mergeable_directory], config),
        "all-merged": 
            lambda: invoke_lit([other_directory, merged_directory], config),
        "mergeable-normal": 
            lambda: invoke_lit([mergeable_directory], config),
        "mergeable-merged": 
            lambda: invoke_lit([merged_directory], config),
        "benchmark-all":
            lambda: benchmark_all(config, merged_directory, mergeable_directory, other_directory)
    }

    while True:
        command = input(">").strip()
        if command in commands:
            commands[command]()
        else:
            print(f"Unknown command: {command}")
            commands["help"]()


def main():
    args = CommandArgs(sys.argv[1:])

    if args.has_arg(ARG_WORKING_DIRECTORY):
        working_directory = Path(args.get_arg_value(ARG_WORKING_DIRECTORY))
        print(f"Using working directory {path_absolute_str(working_directory)}")

        # Clear permanent directory
        if working_directory.is_dir():
            print(f"Warning: Working directory {path_absolute_str(working_directory)} already exists. Delete it? (Y/n)")
            if input().upper().strip() == "N":
                exit(1)
            
            profile(
                lambda: shutil.rmtree(working_directory), 
                "Deleting previous working directory",
            )
        
        working_directory.mkdir()
        run_in_working_directory(working_directory, args)
    else:
        with tempfile.TemporaryDirectory() as temp_directory_name:
            print(f"Using temporary directory {temp_directory_name}")
            run_in_working_directory(Path(temp_directory_name), args)


if __name__ == "__main__":
    main()
