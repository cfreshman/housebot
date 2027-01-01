"""Disposable process/socket fixture for exact scoped transaction; no home listeners."""
import argparse,hashlib,json,sqlite3,sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
p=argparse.ArgumentParser();p.add_argument('--entry',required=True);p.add_argument('--receipt',required=True);p.add_argument('--db',required=True);a=p.parse_args()
entry=Path(a.entry);version=entry.read_text(encoding='utf8').strip();db=Path(a.db)
with sqlite3.connect(db) as c:c.execute('CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,value TEXT)');c.execute('INSERT INTO events(value) VALUES(?)',(version,))
if version=='fail-ready':raise SystemExit(7)
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  with sqlite3.connect(db) as c:count=c.execute('SELECT count(*) FROM events').fetchone()[0]
  import os
  data={'pid':os.getpid(),'version':version,'programHash':hashlib.sha256(entry.read_bytes()).hexdigest(),'count':count,'busy':(db.parent/'busy').exists()}
  body=json.dumps(data).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(body)
 def log_message(self,*args):pass
s=ThreadingHTTPServer(('127.0.0.1',0),Handler)
Path(a.receipt).write_text(json.dumps({'port':s.server_port}),encoding='utf8');s.serve_forever()
