"""The key that signs sessions. Every test uses its own temporary folder."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.core import security

BACKEND = Path(__file__).resolve().parents[1]
# Every process waits for the same moment, so they really do compete.
START_SERVER = """
import sys, time
from pathlib import Path
from app.core.security import _local_key
while time.time() < float(sys.argv[2]):
    pass
print(_local_key(Path(sys.argv[1])).decode())
"""


@pytest.fixture(autouse=True)
def forget_key():
    security._local_key.cache_clear()
    yield
    security._local_key.cache_clear()


def read_key(folder: Path) -> bytes:
    """Read the key as a newly started server would."""
    return security._local_key.__wrapped__(folder)


def files(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


def test_first_start_creates_a_key_and_later_starts_keep_it(tmp_path) -> None:
    first = read_key(tmp_path)
    assert len(first) == 64
    stored = (tmp_path / security.KEY_FILE_NAME).read_bytes()
    assert [read_key(tmp_path) for _ in range(5)] == [first] * 5
    assert (tmp_path / security.KEY_FILE_NAME).read_bytes() == stored
    assert files(tmp_path) == [security.KEY_FILE_NAME]


def test_servers_that_start_together_share_one_key(tmp_path) -> None:
    import time

    for attempt in range(3):
        folder = tmp_path / str(attempt)
        start = str(time.time() + 3)
        servers = [
            subprocess.Popen(
                [sys.executable, "-c", START_SERVER, str(folder), start],
                cwd=BACKEND, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
            for _ in range(6)
        ]
        results = [server.communicate(timeout=60) for server in servers]
        assert [server.returncode for server in servers] == [0] * 6, results
        assert len({output.strip() for output, _ in results}) == 1
        assert files(folder) == [security.KEY_FILE_NAME]


def test_nobody_can_read_a_partly_written_key(tmp_path, monkeypatch) -> None:
    """A second server starts at the worst moment: just before the first one's key is complete."""
    seen: list[bytes] = []
    real_fsync = os.fsync

    def second_server_starts(descriptor: int) -> None:
        real_fsync(descriptor)
        monkeypatch.setattr(security.os, "fsync", real_fsync)
        seen.append(read_key(tmp_path))

    monkeypatch.setattr(security.os, "fsync", second_server_starts)
    first = read_key(tmp_path)
    assert seen == [first]
    assert files(tmp_path) == [security.KEY_FILE_NAME]


def test_an_interrupted_start_leaves_nothing_that_blocks_the_next(tmp_path, monkeypatch) -> None:
    def power_cut(descriptor: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(security.os, "fsync", power_cut)
    with pytest.raises(OSError):
        read_key(tmp_path)
    assert files(tmp_path) == []

    monkeypatch.undo()
    # A process that was killed cannot tidy up. Its leftover is ignored.
    leftover = tmp_path / f"{security.KEY_FILE_NAME}.0000.tmp"
    leftover.write_text("half a k")
    assert len(read_key(tmp_path)) == 64
    assert leftover.read_text() == "half a k"


@pytest.mark.parametrize("content", [b"", b"short", b"\xff\xfe" * 40, b" \n" * 40])
def test_a_damaged_key_is_reported_and_left_alone(tmp_path, content) -> None:
    path = tmp_path / security.KEY_FILE_NAME
    path.write_bytes(content)
    database = tmp_path / "voice2learn.sqlite3"
    database.write_bytes(b"learner progress")
    with pytest.raises(RuntimeError) as error:
        read_key(tmp_path)
    assert path.read_bytes() == content
    assert database.read_bytes() == b"learner progress"
    message = str(error.value)
    assert "delete" not in message.lower()
    assert "backup" in message and "progress is safe" in message


def test_threads_in_one_server_get_the_same_key(tmp_path) -> None:
    with ThreadPoolExecutor(16) as pool:
        keys = list(pool.map(lambda _: security._local_key(tmp_path), range(64)))
    assert len(set(keys)) == 1
