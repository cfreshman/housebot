"""Pinned mTLS durable microphone sender; source packets remain on disk until exact ACK."""
import argparse,hashlib,http.client,json,ssl,sys,time,socket,threading,sqlite3
from pathlib import Path
from relay_spool import DurableFIFO,CapacityBlocked
def main():
    p=argparse.ArgumentParser();p.add_argument('--host',required=True);p.add_argument('--port',type=int,required=True);p.add_argument('--server-cert',required=True);p.add_argument('--cert',required=True);p.add_argument('--key',required=True);p.add_argument('--spool');p.add_argument('--spool-max-bytes',type=int,default=1_000_000_000);a=p.parse_args()
    path=Path(a.spool or (Path.home()/'dev'/'housebot-remote-mic'/f'pending-{a.port}.sqlite'))
    peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(a.server_cert).read_text(encoding='ascii'))).hexdigest()
    ctx=ssl.create_default_context(cafile=a.server_cert);ctx.check_hostname=False
    ctx.load_cert_chain(a.cert,a.key);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    wake=threading.Event();done=threading.Event();fatal=[]
    def reader():
        q=DurableFIFO(path,a.spool_max_bytes)
        try:
            for line in sys.stdin.buffer:
                if len(line)>512*1024:raise ValueError('oversized microphone packet')
                packet=json.loads(line);blocked=False
                while True:
                    try:q.put(packet);wake.set();break
                    except CapacityBlocked:
                        if not blocked:print('microphone durable spool capacity blocked; upstream capture backpressure',file=sys.stderr);blocked=True
                        time.sleep(1)
        except (OSError,ValueError,RuntimeError,sqlite3.Error) as e:
            fatal.append(str(e));print('microphone capture queue failure: '+type(e).__name__,file=sys.stderr)
        finally:q.close();done.set();wake.set()
    q=DurableFIFO(path,a.spool_max_bytes)
    threading.Thread(target=reader,daemon=True).start()
    conn=None;backoff=.25;last_health=0
    try:
        while True:
            batch=q.head(8)
            if not batch:
                if done.is_set():break
                wake.wait(.10);wake.clear();continue
            if len(batch)<8 and not done.is_set():
                wake.wait(.12);wake.clear();batch=q.head(8)
            try:
                body=json.dumps({'immutablePackets':batch},separators=(',',':')).encode()
                if conn is None or conn.sock is None:
                    conn=http.client.HTTPSConnection(a.host,a.port,context=ctx,timeout=15);conn.connect();conn.sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    if hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()!=peer:raise ValueError('server pin mismatch')
                conn.request('POST','/v1/microphone',body,{'Content-Type':'application/json'})
                response=conn.getresponse();reply=json.loads(response.read())
                if response.status!=200:raise ValueError('receiver rejected immutable batch: '+str(reply.get('error','unknown'))[:100])
                q.ack(batch,reply.get('acknowledgedPackets'));backoff=.25
            except (OSError,ValueError,KeyError,http.client.HTTPException) as exc:
                if conn is not None:conn.close()
                conn=None;print('microphone batch retained for exact retry: '+type(exc).__name__+': '+str(exc)[:160],file=sys.stderr)
                time.sleep(backoff);backoff=min(10,backoff*2)
            if time.monotonic()-last_health>=10:
                print('microphone relay health '+json.dumps(q.health()),file=sys.stderr);q.compact();last_health=time.monotonic()
    finally:
        if conn:conn.close()
        q.close()
    if fatal:raise RuntimeError('capture reader failed')
if __name__=='__main__':main()



