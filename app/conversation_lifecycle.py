"""Coordinate saved conversation mutations and replay across service processes."""
from contextlib import contextmanager
import errno
import os
import re

from fastapi import HTTPException


@contextmanager
def hold(store, cid):
    if not re.fullmatch(r"[0-9a-f]{32}", cid):
        raise HTTPException(404, "Conversation not found.")
    directory = store.directory / "reply-regeneration-locks"
    directory.mkdir(exist_ok=True)
    # Keep the file in place so every worker locks the same file identity.
    with (directory / cid).open("a+b") as lock_file:
        lock_file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise
            raise HTTPException(409, "This conversation is busy. Wait for the current operation to finish.") from None
        yield
