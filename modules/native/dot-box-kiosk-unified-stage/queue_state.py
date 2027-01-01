"""Durable FIFO of new distinct Kiosk completions; elapsed time requires visible ACK."""
import copy,json,os,tempfile,uuid
from pathlib import Path
MIN_MS=5*60*1000
MAX_MS=15*60*1000
HEARTBEAT_GRACE_MS=6000
class QueueState:
    def __init__(self,path,now):
        self.path=Path(path);self.last_beat=None
        if self.path.exists():
            self.state=json.loads(self.path.read_text())
            if self.state.get('version')!=1:raise ValueError('Unknown unified queue state')
        else:
            self.state={'version':1,'activatedAt':now(),'seen':[], 'queue':[], 'current':None}
            self.save()
    def save(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',dir=self.path.parent,prefix='.unified-',delete=False) as f:
            json.dump(self.state,f,ensure_ascii=False,separators=(',',':'));f.flush();os.fsync(f.fileno());tmp=f.name
        os.replace(tmp,self.path)
    def ingest(self,items):
        seen=set(self.state['seen']);dirty=False
        for item in sorted(items,key=lambda x:(x['completedAt'],x['key'])):
            key=item['key']
            if key in seen:continue
            # Initial activation is a durable cutover, not an album-history replay.
            if item['completedAt']<=self.state['activatedAt']:continue
            self.state['queue'].append(item);seen.add(key);self.state['seen'].append(key);dirty=True
        if dirty:
            self.state['queue'].sort(key=lambda x:(x['completedAt'],x['key']));self.save()
    def selected(self):return self.state['current']
    def _next(self):
        queue=self.state['queue'];self.last_beat=None
        self.state['current']={'item':queue.pop(0),'token':uuid.uuid4().hex,'visibleMs':0,'shown':False} if queue else None
    def heartbeat(self,at,visible,token=None,ready=False,failed=False):
        current=self.selected();dirty=False;newly_shown=None
        if not visible:
            self.last_beat=None
            return self.snapshot(),None
        if current and token==current['token']:
            if failed:
                # Explicit renderer error, not elapsed-time eviction of valid work.
                self._next();dirty=True
            elif ready:
                if not current['shown']:
                    current['shown']=True;newly_shown=current['item'];dirty=True
                if self.last_beat is not None and self.last_beat[0]==token:
                    delta=at-self.last_beat[1]
                    if 0<delta<=HEARTBEAT_GRACE_MS:
                        current['visibleMs']+=delta;dirty=True
                self.last_beat=(token,at)
            else:self.last_beat=None
        else:self.last_beat=None
        current=self.selected()
        if current and current['shown']:
            ms=current['visibleMs']
            if ms>=MAX_MS or (ms>=MIN_MS and self.state['queue']):
                self._next();dirty=True
        if self.selected() is None and self.state['queue']:
            self._next();dirty=True
        if dirty:self.save()
        return self.snapshot(),newly_shown
    def snapshot(self):
        c=self.selected()
        return {'current':copy.deepcopy(c),'queued':len(self.state['queue']),'mode':c['item']['kind'] if c else 'music','minMs':MIN_MS,'maxMs':MAX_MS}
