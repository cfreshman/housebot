"""Subscribe to an existing configured local fanout output without altering its producer."""
import argparse,socket,time,uuid
from pathlib import Path
from transport_archive import TransportArchive
p=argparse.ArgumentParser();p.add_argument("--state",required=True,type=Path);p.add_argument("--source",required=True);p.add_argument("--port",required=True,type=int);a=p.parse_args()
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.setsockopt(socket.SOL_SOCKET,socket.SO_RCVBUF,2*1024*1024)
# Exclusive loopback bind: if the producer's configured output already has a consumer, fail rather than steal packets.
s.bind(("127.0.0.1",a.port));s.settimeout(.5)
archive=TransportArchive(a.state,a.source,mode="subscriber");epoch=uuid.uuid4().hex
try:
    if archive.root is None:raise RuntimeError("Archive subscriber not enabled in policy")
    while True:
        try:raw,peer=s.recvfrom(65535)
        except socket.timeout:continue
        if peer[0]=="127.0.0.1":archive.offer(raw,time.monotonic_ns(),time.time_ns(),epoch)
finally:
    archive.close();s.close()
