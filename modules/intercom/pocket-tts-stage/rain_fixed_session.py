"""Fixed owner SSH session for the existing Rain streaming sink.

No listener, route selection, shell commands or credentials on wire. The client
must authenticate before entering this program. One job at a time; protocol
failure terminates the session rather than risking a second playback.
"""
import json, os, sys, subprocess

def serve(sink, fd, output, *, read=os.read):
    def receipt(obj):
        output.write(json.dumps(obj,separators=(",",":"))+"\n")
        output.flush()
    receipt({"state":"session-ready","version":1})
    while True:
        op=read(fd,1)
        if not op:
            return
        if op not in (b"V",b"P"):
            raise ValueError("invalid fixed operation")
        sink.exact_target()
        receipt({"state":"ready","rate":24000,"channels":1,"format":"s16le"})
        source=iter(sink.frames(fd))
        result=(sink.verify_only(source,receipt=receipt) if op==b"V"
                else sink.deliver(source,receipt=receipt))
        expected="verified-no-playback" if op==b"V" else "delivered"
        if result.get("state")!=expected or result.get("samples",0)<=0:
            raise RuntimeError("job not confirmed")
        receipt(result)
        receipt({"state":"job-complete","version":1})

if __name__=="__main__":
    import rain_stream_voice as sink
    if sys.argv[1:]:
        raise SystemExit("fixed session protocol only")
    try:
        serve(sink,sys.stdin.fileno(),sys.stdout)
    except (OSError,ValueError,RuntimeError,EOFError,TimeoutError,subprocess.SubprocessError):
        print('{"state":"interrupted"}',flush=True)
        raise SystemExit(1)
