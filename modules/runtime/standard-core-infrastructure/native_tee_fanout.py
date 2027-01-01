"""Native FFmpeg tee/fifo downstream live branch command builder.

The camera owner/timestamp probe and original datagram archive remain separate.
One existing-owner loopback handoff carries already received TS to the standard
FFmpeg tee worker; no extra camera socket, no new external media service.
"""
from pathlib import Path

def udp_input(port, timeout_us=6_000_000):
    return f"udp://127.0.0.1:{port}?localaddr=127.0.0.1&sources=127.0.0.1&fifo_size=4096&overrun_nonfatal=1&timeout={timeout_us}"

def udp_output(port):
    return f"udp://127.0.0.1:{port}?pkt_size=1316"

def native_tee_args(ff, input_url, outputs, probe_bytes=65536, analyze_us=100000):
    """All outputs are downstream *video* consumers, never original-byte archives.
    Native fifo isolates branches and resumes on a keyframe after native overflow.
    Keep default queue capacity until live pressure/age has been measured.
    """
    specs=[f"[f=mpegts:mpegts_copyts=1:onfail=ignore]{output}"for output in outputs]
    if not specs:raise ValueError("tee requires actual downstream outputs")
    return [
        str(ff),"-hide_banner","-loglevel","warning","-nostats","-nostdin",
        "-threads","1","-f","mpegts","-analyzeduration",str(analyze_us),
        "-probesize",str(probe_bytes),"-copyts","-i",input_url,
        "-map","0:v:0","-an","-sn","-dn","-c:v","copy",
        "-avoid_negative_ts","disabled","-flush_packets","1",
        "-f","tee","-use_fifo","1",
        "-fifo_options","drop_pkts_on_overflow=1:restart_with_keyframe=1",
        "|".join(specs),
    ]

