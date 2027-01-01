"""Optional bounded FFmpeg/PyAV integration proof. No device handle or file input."""
import hashlib
import io
import subprocess
import sys
import threading
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "src"),str(root / "native/windows")]
from housebot.perception.capture_pts_pipe import timestamped_pipe_records
from housebot.runtime.observation import video_observation
witness=None
if sys.platform=="win32":
    from windows_clock_witness import WindowsClockWitness
    witness=WindowsClockWitness("fixture-host","fixture-arrival")
stream = subprocess.check_output(["ffmpeg","-hide_banner","-loglevel","error","-nostdin","-f","lavfi",
        "-i","testsrc=size=64x48:rate=30","-frames:v","60","-threads","1","-c:v","rawvideo",
        "-pix_fmt","rgb24","-f","nut","pipe:1"])
rows=[]
for _,mono,data,clock in timestamped_pipe_records(io.BytesIO(stream),"fixture-transport",
                                                  threading.Event(),local_clock_witness=witness):
    def normalize(c):
        return video_observation("cam","sample",hashlib.sha256(data).hexdigest(),c,
                arrival_domain_id="fixture-arrival",source_domain_id="fixture-source")
    new=normalize(clock)
    old=normalize({k:v for k,v in clock.items() if k!="localClockWitness"})
    assert new["observationId"]==old["observationId"] and new["captureTime"] is None
    assert new["sourceTime"]==old["sourceTime"] and new["arrivalTime"]["value"]==mono
    if witness:
        evidence=new["quality"]["localClockWitness"]
        assert evidence["legacyMonotonicNs"]==mono and evidence["captureTime"] is None
    rows.append(new)
assert len(rows)==len({r["observationId"] for r in rows})==60
print("60/60 video observations, exact identities, null exposure, native Windows witness:",bool(witness))
