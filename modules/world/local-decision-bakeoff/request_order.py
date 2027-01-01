"""Track pending callers by committed registration, using monotonic deadlines.
The existing OS lease, not this table, still authorizes access to the model.
No transaction remains open while waiting for a lease or running inference.
"""
import os
import sqlite3
import time
import uuid

import psutil

_SCHEMA = """CREATE TABLE IF NOT EXISTS pending (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    nonce TEXT NOT NULL UNIQUE,
    pid INTEGER NOT NULL,
    born TEXT NOT NULL,
    queued REAL NOT NULL,
    deadline REAL NOT NULL
)"""

def _busy(exc):
    return (getattr(exc, 'sqlite_errorcode', 0) & 255) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)

def _dead(pid, born):
    try:
        # Process creation time is an identity token, never used as a timer.
        return psutil.Process(pid).create_time().hex() != born
    except psutil.NoSuchProcess:
        return True
    except psutil.AccessDenied:
        return False

class Pending:
    def __init__(self, path, deadline):
        self.deadline = deadline
        self.queued = time.monotonic()
        self.nonce = uuid.uuid4().hex
        self.path = path
        self.db = None
        self.seq = None

    def head(self):
        try:
            if self.seq is None:
                if self.db is None:
                    self.path.parent.mkdir(parents=True,exist_ok=True)
                    self.db = sqlite3.connect(self.path, isolation_level=None, timeout=0.025)
                self.db.execute(_SCHEMA)
                proc = psutil.Process(os.getpid())
                self.seq = self.db.execute(
                    'INSERT INTO pending(nonce,pid,born,queued,deadline) VALUES(?,?,?,?,?)',
                    (self.nonce,proc.pid,proc.create_time().hex(),self.queued,self.deadline)
                ).lastrowid
            while time.monotonic() < self.deadline:
                row = self.db.execute(
                    'SELECT seq,nonce,pid,born,queued,deadline FROM pending ORDER BY seq LIMIT 1'
                ).fetchone()
                if row is None or row[0] > self.seq:
                    raise RuntimeError('native wait ticket disappeared')
                if row[0] == self.seq:
                    return row[1] == self.nonce
                seq,nonce,pid,born,queued,deadline = row
                now = time.monotonic()
                if queued <= now < deadline and not _dead(pid, born):
                    return False
                # Only pending metadata is reaped. A claim removes its own
                # ticket before service; a reaper can never revoke the OS lease.
                self.db.execute('DELETE FROM pending WHERE seq=? AND nonce=?', (seq,nonce))
            return False
        except sqlite3.OperationalError as exc:
            if not _busy(exc):
                raise
            return False

    def claim(self):
        """Recheck and consume only our own live head ticket under REQUEST_LOCK."""
        try:
            result = self.db.execute(
                'DELETE FROM pending WHERE seq=? AND nonce=? AND deadline>? '
                'AND seq=(SELECT min(seq) FROM pending)',
                (self.seq, self.nonce, time.monotonic())
            )
        except sqlite3.OperationalError as exc:
            if not _busy(exc):
                raise
            return False
        if result.rowcount != 1:
            return False
        self.seq = None
        return True

    def close(self):
        if self.db is None:
            return
        try:
            if self.seq is not None:
                self.db.execute('DELETE FROM pending WHERE seq=? AND nonce=?', (self.seq,self.nonce))
        except sqlite3.Error:
            # A later waiter can reap this ticket on process exit or expiry.
            pass
        finally:
            try:
                self.db.close()
            except sqlite3.Error:
                pass

def observe_begin(lock_path, deadline, timing):
    """Measure committed arrival order. This stage leaves admission unchanged."""
    ticket=None
    timing['orderMode']='observe'
    try:
        ticket=Pending(lock_path.with_name('box-model-pending.sqlite'), deadline)
        timing['firstInQueue']=ticket.head()
        timing['orderSeq']=ticket.seq
        if ticket.seq is None:
            timing['orderObservation']='registration-busy'
            ticket.close()
            return None
        return ticket
    except Exception as exc:
        timing['orderError']=type(exc).__name__
        if ticket is not None:ticket.close()
        return None


def observe_end(ticket, timing, acquired):
    if ticket is None:
        return
    try:
        if acquired:
            timing['orderObservation']=('first' if ticket.claim() else 'out-of-order-or-busy')
        else:
            timing['orderObservation']='withdrawn'
    except Exception as exc:
        timing['orderError']=type(exc).__name__
    finally:
        ticket.close()


def pending_request(path,deadline,timing):
    """Order attempts only. The OS lock is the sole authority in every path."""
    timing['orderMode']='fifo'
    try:
        return Pending(path.with_name('box-model-pending.sqlite'),deadline)
    except Exception as exc:
        timing['orderError']=type(exc).__name__
        return None


def in_order(ticket,timing,*,locked=False):
    """Check before the lease and atomically consume the same head under it.

    SQLite busy conditions are ordinary retries. A failure of the auxiliary
    ordering store preserves the original exclusive OS admission and is logged.
    """
    if ticket is None or 'orderError' in timing:
        return True
    try:
        if locked:
            granted=ticket.claim()
            if granted:timing['orderObservation']='first'
            return granted
        first=ticket.head()
        if ticket.seq is not None and 'orderSeq' not in timing:
            timing.update(orderSeq=ticket.seq,firstInQueue=first,
                          orderRegisterMs=round((time.monotonic_ns()-timing['queuedNs'])/1e6,3))
        return first
    except Exception as exc:
        timing.update(orderError=type(exc).__name__,orderObservation='OS-lock-only')
        ticket.close()
        return True
