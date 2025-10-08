import datetime
import json
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional

from util import FILE_ENCODING, hash_list, hash_set


ARG_CONFIG_PATH            = "config-path"
ARG_WORKING_DIRECTORY      = "working-directory"
ARG_SKIP_COPYING_ALL_TESTS = "skip-copying-all-tests"
DEFAULT_CONFIG_PATH        = "test_consolidator.json"


def profile[ReturnType](task: Callable[[], ReturnType], task_desc: str) -> ReturnType:
    print(f"{task_desc}...")

    start_time = time.perf_counter()
    ret = task()
    end_time = time.perf_counter()

    time_delta = datetime.timedelta(seconds=(end_time - start_time))
    print(f"...Completed in {time_delta}")
    return ret


@dataclass
class Config:
    llvm_clone_directory: Path
    llvm_binary_directory: Path
    llvm_test_directory: Path
    min_files_to_merge: int
    setup_workers: int

    @staticmethod
    def from_dict(d: dict[str, Any]) -> "Config":
        return Config(
            llvm_clone_directory=Path(d["llvm_clone_directory"]),
            llvm_binary_directory=Path(d["llvm_binary_directory"]),
            llvm_test_directory=Path(d["llvm_test_directory"]),
            min_files_to_merge=int(d["min_files_to_merge"]),
            setup_workers=int(d["setup_workers"]),
        )


def load_config(path: str = DEFAULT_CONFIG_PATH) -> Config:
    with open(path, "r", encoding=FILE_ENCODING) as config_file:
        config_text = config_file.read()

    return Config.from_dict(json.loads(config_text))


class SupportedTool(Enum):
    OPT = 0
    LLC = 1

    def as_str(self) -> str:
        match self:
            case SupportedTool.OPT:
                return "opt"
            case SupportedTool.LLC:
                return "llc"

    @staticmethod
    def from_str(s: str) -> "SupportedTool":
        match s:
            case "opt":
                return SupportedTool.OPT
            case "llc":
                return SupportedTool.LLC
            case _:
                raise RuntimeError(f"unknown tool {s}")


SUPPORTED_TOOLS: dict[str, SupportedTool] = {
    "opt": SupportedTool.OPT,
    "llc": SupportedTool.LLC,
}


@dataclass
class MergeKey:
    """
    Represents the information about a test that must match for two tests to be mergeable
    """
    tool: SupportedTool
    run_directives: list[str]
    other_directives: set[str] # XFAIL, REQUIRES, UNSUPPORTED
    capture_stderr: bool
    # If the test's parent directory contained a local lit config, it is important that the test is 
    # only merged with tests in the same directory.
    # If the parent directory contains a lit config, this is the path to the parent directory from the test directory
    # Otherwise it will be None
    local_lit_cfg_directory: Optional[Path]

    def __eq__(self, other) -> bool:
        return (
            self.tool == other.tool
                and self.run_directives == other.run_directives
                and self.other_directives == other.other_directives
                and self.capture_stderr == other.capture_stderr
                and self.local_lit_cfg_directory == other.local_lit_cfg_directory
        )

    def __hash__(self) -> int: 
        return hash((
            self.tool.as_str(),
            hash_list(self.run_directives),
            hash_set(self.other_directives),
            self.capture_stderr,
            self.local_lit_cfg_directory,
        ))


@dataclass
class MergeCandidate:
    key: MergeKey
    test_paths: list[Path]
