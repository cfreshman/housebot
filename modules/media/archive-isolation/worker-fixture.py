"""Only isolated generated storage. Fault injection occurs at the actual
archive.store boundary. No pairing or live files are used."""
import sys,os,json,time,threading,importlib.util
from pathlib import Path
here=Path(__file__).resolve().parent
state=Path(sys.argv[1]).resolve()
assert state.parent==here/'runs' and (state/'synthetic-only.json').is_file()
cfg=json.loads((state/'synthetic-only.json').read_text())
original=here.parent/'ipad-sensor-stage'
q=here.parent/'question-loop-stage'
sys.path[:0]=[str(q),str(q/'remote-microphones'),str(original)]
path=original if cfg['variant']=='original' else here/'candidate'
sys.path.insert(0,str(path))
import browser_sensor_ingest as impl
assert Path(impl.__file__).resolve()==path/'browser_sensor_ingest.py'
def note(event):
 with (state/'io.jsonl').open('a') as f:f.write(json.dumps(dict(event=event,at=round(time.time()*1000),pid=os.getpid()))+'\n')
note('worker-start')
store=impl.archive.store
def slow_store(*args,**kwargs):
 if (state/'stall').exists() and not (state/'stalled').exists():
  try:
   (state/'stalled').touch(exist_ok=False)
   note('writer-blocked');time.sleep(cfg['seconds']);note('writer-resumed')
  except FileExistsError:pass
 return store(*args,**kwargs)
impl.archive.store=slow_store
if cfg.get('fail'):
 def failing(*args,**kw):
  if (state/'stall').exists()and not (state/'resume').exists():
   if not (state/'stalled').exists():(state/'stalled').touch();note('writer-refusing')
   raise OSError('Fixture writer unavailable')
  return store(*args,**kw)
 impl.archive.store=failing
if os.environ.get("TEST_ARCHIVE_CRASH")=="1":
 finish=impl.archive.PartitionWriter.finish
 def crash_after_commit(self,*args,**kw):
  finish(self,*args,**kw)
  if (state/"stalled").exists() and not (state/"crash-fired").exists():
   (state/"crash-fired").touch(exist_ok=False)
   note("crash-after-shard-commit")
   os._exit(86)
 impl.archive.PartitionWriter.finish=crash_after_commit
impl.main()


