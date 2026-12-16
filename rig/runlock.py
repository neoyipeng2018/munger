"""The rig's run lock (#41, #36): one command that runs experiment or
shakedown runs at a time, so ``rule.MAX_PARALLEL_RUNS`` is the rig's limit,
not one command's.

``rig run-arm`` (rig/arm.py) and ``rig shakedown`` (rig/shakedown.py) hold an
``flock`` on ``paths.runs_lock_file`` (``$MUNGER_PRIVATE/runs.lock``) for as
long as they run. A second one is refused at once (it never waits), naming
the holder, which the lock file records (``<command> pid <pid>``). The kernel
drops the ``flock`` when its holder exits, however it exits, so a stale file
never blocks anything.

Plain ``rig run`` and ``rig selftest`` don't take it: one run each.

Not a RUNNER_FILES module: the run path never imports it.
"""

import contextlib
import fcntl
import os

from rig import paths, rule


class RunLockError(Exception):
    """Another command holds the run lock."""


@contextlib.contextmanager
def held(what, env=None):
    """Hold the run lock while the block runs, as ``what`` (e.g. ``"rig
    run-arm 001-x baseline"``); :class:`RunLockError` if it is held."""
    path = paths.runs_lock_file(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, "r+", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = fh.read().strip() or "another command"
            raise RunLockError("%s is already running (it holds %s): one command that runs "
                               "experiment or shakedown runs at a time, so at most %d runs "
                               "are in flight" % (holder, path, rule.MAX_PARALLEL_RUNS))
        try:
            fh.seek(0)
            fh.truncate()
            fh.write("%s pid %d\n" % (what, os.getpid()))
            fh.flush()
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
