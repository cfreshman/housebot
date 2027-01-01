"""Existing loopback-only archive subscriber, with packet writer supervision."""
import argparse,socket,time,uuid
from pathlib import Path
from transport_archive_subscriber_resilient import TransportArchive
p=argparse.ArgumentParser();p.add_argument("--state",required=True,type=Path);p.add_argument("--source",required=True);p.add_argument("--port",required=True,type=int);a=p.parse_args()
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,2*1024*1024)
s.bind(("127.0.0.1",a.port));s.settimeout(.5)
archive=TransportArchive(a.state,a.source,mode="subscriber");epoch=uuid.uuid4().hex
restarts=0;lost=0;retry_at=0.
try:
    if archive.root is None:raise RuntimeError("Archive subscriber not enabled in policy")
    while True:
        try:raw,peer=s.recvfrom(65535)
        except socket.timeout:raw=None;peer=None
        if not archive.thread.is_alive():
            now=time.monotonic()
            if retry_at==0.:
                lost+=archive.q.qsize()+archive.dropped;retry_at=now+1.
                print("archive-worker-dead",archive.error,"uncommitted-or-dropped",lost,flush=True)
            if now>=retry_at:
                archive.close();restarts+=1;epoch=uuid.uuid4().hex
                archive=TransportArchive(a.state,a.source,mode="subscriber",supervisor_restarts=restarts,supervisor_lost=lost)
                retry_at=0.
            else:
                if raw is not None and peer[0]=="127.0.0.1":lost+=1
                continue
        if raw is not None and peer[0]=="127.0.0.1":archive.offer(raw,time.monotonic_ns(),time.time_ns(),epoch)
finally:
    archive.close();s.close()


