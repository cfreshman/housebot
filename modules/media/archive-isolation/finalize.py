from pathlib import Path
import json,hashlib
folder=Path('candidate')
p=folder/'browser_sensor_ingest.py'
s=p.read_text()
def edit(a,b):
 global s
 assert s.count(a)==1,a
 s=s.replace(a,b)
edit("        atomic(self.state/'browser-sensors.json',{'schema':1,'sources':out,'observedAt':utc(time.time())})","""        try:
            atomic(self.state/'browser-sensors.json',{'schema':1,'sources':out,'observedAt':utc(time.time())})
            self.outbox.registry_error=None
        except OSError as exc:
            # The registry is a projection, not the durable sample receipt.
            # Keep the old complete file; re-publish on the next registry
            # update. Never extend or synthesize verified freshness.
            self.last_registry=0
            self.outbox.registry_error=type(exc).__name__
            self.outbox.registry_failures+=1""")
edit("                if accepted or self.outbox.pending(pid):return {", """                if accepted or self.outbox.pending(pid):
                    if self.outbox.registry_error:self.registry(force=True)
                    return {'registryPending':self.outbox.registry_error is not None,""")
edit("'durability':'durable-ingress','archivePending':True,","'durability':'durable-ingress','archivePending':True,'registryPending':self.outbox.registry_error is not None,'archiveError':self.outbox.last_error,")
edit("        if self.capacity_snapshot['blocked']:raise ValueError('Durable ingress capacity blocked')","""        if self.capacity_snapshot['blocked']:
            self.outbox.capacity_error='configured-ingress-capacity'
            raise ValueError('Durable ingress capacity blocked')""")
edit("        self.writer=archive.PartitionWriter();self.lock=", "        self.lock=")
edit("        self.outbox.close();self.writer.close();self.d.close()","        self.outbox.close();self.d.close()")
p.write_text(s,encoding='utf8')
p=folder/'browser_archive_outbox.py'
s=p.read_text()
if 'self.registry_error' not in s:
 edit('        self.progress=0','        self.registry_error=None;self.registry_failures=0')
 edit('failures=self.failures,error=reason)','failures=self.failures,error=reason,registryPending=self.registry_error is not None,\n                       registryError=self.registry_error,registryFailures=self.registry_failures)')
 p.write_text(s,encoding='utf8')
p=folder/'sensor-publisher.mjs'
s=p.read_text()
edit("import {SensorWorkQueue}","import {writeFile,rename} from 'node:fs/promises';\nimport {join} from 'node:path';\nimport {SensorWorkQueue}")
edit("export function localIngest(","function startArchiveWorker(")
edit("let current=null,stopped=false,markClosed;", "let current=null,stopped=false,markClosed,lastReason=null;")
edit("function fail(e){stopped=true;", "function fail(e){if(stopped)return;lastReason=e.message==='Sensor archive worker timeout'?'timeout':'child-unavailable';stopped=true;")
edit("return {execute,closed,close(){fail(", "return {execute,closed,failed:()=>stopped,reason:()=>lastReason,close(){fail(")
edit('export async function startSensorPublisher',Path('supervise.mjs').read_text()+'\nexport async function startSensorPublisher')
p.write_text(s,encoding='utf8')

