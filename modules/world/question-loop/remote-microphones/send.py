"""Bounded concurrent native capture relay to one explicitly pinned mTLS peer."""
import argparse,hashlib,http.client,json,ssl,sys,time,socket,threading,collections
from pathlib import Path
def main():
    p=argparse.ArgumentParser();p.add_argument('--host',required=True);p.add_argument('--port',type=int,required=True);p.add_argument('--server-cert',required=True);p.add_argument('--cert',required=True);p.add_argument('--key',required=True);a=p.parse_args()
    peer=hashlib.sha256(ssl.PEM_cert_to_DER_cert(Path(a.server_cert).read_text(encoding='ascii'))).hexdigest()
    ctx=ssl.create_default_context(cafile=a.server_cert);ctx.check_hostname=False # exact enrolled cert pin checked after handshake
    ctx.load_cert_chain(a.cert,a.key);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    queue=collections.deque(maxlen=64);changed=threading.Condition();done=False
    def reader():
        nonlocal done
        try:
            for line in sys.stdin.buffer:
                if len(line)>512*1024:continue
                try:packet=json.loads(line)
                except ValueError:continue
                with changed:
                    queue.append((time.monotonic(),packet));changed.notify()
        finally:
            with changed:done=True;changed.notify()
    threading.Thread(target=reader,daemon=True).start()
    conn=None
    while True:
        with changed:
            while not queue and not done:changed.wait()
            if not queue and done:break
            first=queue[0][0];deadline=first+.18
            while len(queue)<8 and not done and time.monotonic()<deadline:changed.wait(max(0,deadline-time.monotonic()))
            now=time.monotonic();packets=[]
            while queue and len(packets)<8:
                received,p=queue.popleft()
                if now-received<=3:packets.append(p)
        if not packets:continue
        try:
            body=json.dumps({'packets':packets},separators=(',',':')).encode()
            if conn is None or conn.sock is None:
                conn=http.client.HTTPSConnection(a.host,a.port,context=ctx,timeout=3);conn.connect();conn.sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                if hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()!=peer:raise ValueError('server pin mismatch')
            conn.request('POST','/v1/microphone',body,{'Content-Type':'application/json'})
            r=conn.getresponse();reply=json.loads(r.read())
            if r.status!=200 or reply.get('acceptedPackets',0)!=len(packets):print('microphone batch partially unavailable',file=sys.stderr)
        except (OSError,ValueError,KeyError,http.client.HTTPException):
            if conn is not None:conn.close()
            conn=None
            print('microphone transport unavailable; batch dropped',file=sys.stderr)
    if conn:conn.close()
if __name__=='__main__':main()
