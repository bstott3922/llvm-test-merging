import collections
import functools
import importlib.util
import operator
import shutil
from pathlib import Path
from typing import Optional


has_tqdm = importlib.util.find_spec("tqdm") is not None
if has_tqdm:
    import tqdm



FILE_ENCODING = "utf8"


def tqdm_if_present(iter, total: Optional[int] = None):
    if has_tqdm:
        return tqdm.tqdm(iter, total=total)
    else:
        return iter

def hash_list[T](l: list[T]):
    """
    Hash a list
    """
    return hash(tuple(l))


def hash_set[T](s: set[T]):
    """
    Hash a set 
    """
    return functools.reduce(
        operator.xor,
        map(lambda elem: hash(elem), s),
        0,
    )


def ensure_directory_exists(path: Path):
    assert not path.is_file()

    if not path.is_dir():
        path.mkdir(parents=True)


def ensure_parent_directory_exists(path: Path):
    ensure_directory_exists(path.parents[0])


def copy_make_parent(file_path: Path, root_directory: Path, destination_directory: Path):
    copy_path = destination_directory / file_path.relative_to(root_directory)
    ensure_directory_exists(copy_path.parent)
    shutil.copy(file_path, copy_path)


def path_absolute_str(p: Path) -> str:
    return str(p.absolute())


def escape_path_str(s: str) -> str:
    s = s.replace("\\", "\\\\")
    s = "'" + s + "'"
    return s


def consume_iterator(it):
    for _ in it:
        pass
