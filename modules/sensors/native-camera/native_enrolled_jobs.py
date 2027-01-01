"""Existing coordinator's three explicit fixed native queues, no extra listener."""
from pathlib import Path

def dispatch_pending(state_root,serve,dry_run=False):
 state=Path(state_root)
 from native_room_compose_offload import dispatch_pending as room
 # Completed scan composition has owner-requested priority; cameras have already
 # been offered by the caller. Each invocation serves at most one native job.
 r=room(state/"room-captures",serve,dry_run=dry_run)
 if r is not None:return r
 from native_hydra_job import dispatch_pending as hydra
 r=hydra(state,serve,dry_run=dry_run)
 if r is not None:return r
 from native_registration_graph_job import dispatch_pending as registration
 return registration(state,serve,dry_run=dry_run)
