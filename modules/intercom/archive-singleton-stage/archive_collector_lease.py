"""Collector lease owned by the kernel, not a PID file or timestamp."""
from contextlib import contextmanager
from pathlib import Path
import errno, os

@contextmanager
def collector_lease(state):
    state = Path(state).resolve(strict=True)
    path = state / '.historical-sensor-collector.lock'
    with path.open('a+b') as lock:
        lock.seek(0)
        acquired = False
        try:
            if os.name == 'nt':
                import msvcrt
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    acquired = True
                except OSError as e:
                    if e.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
            else:
                import fcntl
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except BlockingIOError:
                    pass
            yield acquired
        finally:
            if acquired:
                lock.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    # Never unlink: unlinking an existing locked inode permits a second lock.
