"""Runner-local file-backed SQLite read optimization; no schema or query changes."""
import sqlite3
MAPPED_BYTES=128*1024*1024
def enable_read_mapping(conn,limit=MAPPED_BYTES):
    """Configure bounded read-only mapping before BEGIN. Unsupported/error falls back to existing reads.
    No additional SQLite page cache, file changes, retained connection or WAL snapshot.
    """
    if conn.in_transaction:
        raise ValueError('mapping must be configured before read snapshot')
    try:
        if conn.execute('PRAGMA query_only').fetchone()[0]!=1:
            raise ValueError('mapping helper requires query-only connection')
        row=conn.execute('PRAGMA mmap_size='+str(int(limit))).fetchone()
        return int(row[0]) if row else 0
    except sqlite3.Error:
        return 0
