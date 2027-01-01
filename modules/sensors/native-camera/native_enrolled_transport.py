"""Enumerated native job codecs on the existing enrolled mTLS worker.
The phase selects exactly one locally installed typed schema, never a command.
The incumbent room-compose wire envelope remains unchanged.
"""
import json,zipfile,pathlib
from native_room_compose_transport import (
 digest_file,stream_copy,receive_atomic,verify_member,safe_name,require_digest,require_size,JOB
)
PHASES=("native-room-compose","native-registration-graph","native-hydra")
READY_STATES={"native-room-compose":"native-room-compose-candidate-ready",
              "native-registration-graph":"native-registration-graph-candidate-ready",
              "native-hydra":"native-hydra-candidate-ready"}
def codec(phase):
 if phase=="native-room-compose":
  import native_room_compose_transport as c
 elif phase=="native-registration-graph":
  import native_registration_graph_job as c
 elif phase=="native-hydra":
  import native_hydra_job as c
 else:raise ValueError("not an enumerated enrolled native job")
 return c

def inspect_archive(path,expected=None,result=False):
 with zipfile.ZipFile(path) as z:m=json.loads(z.read("manifest.json"))
 phase=m.get("phase")
 if phase not in PHASES or not JOB.fullmatch(m.get("jobId","")):raise ValueError("not an enrolled native phase")
 if expected and (expected.get("phase")!=phase or expected.get("jobId")!=m["jobId"]):raise ValueError("native job identity mismatch")
 return codec(phase).inspect_archive(path,expected,result)

