import sys,json,os
from pathlib import Path
sys.path.insert(0,sys.argv[3])
import server as m
# Actual server and handler, no discovery scan or media provider thread.
queue=Path(sys.argv[1]);receipt=Path(sys.argv[2]);app=m.App(queue,0);s=m.ThreadingHTTPServer(('127.0.0.1',0),m.handler(app));app.port=s.server_port;receipt.write_text(json.dumps({'pid':os.getpid(),'port':app.port}));
try:s.serve_forever()
except KeyboardInterrupt:receipt.write_text(json.dumps({'pid':os.getpid(),'port':app.port,'ordinaryKeyboardInterrupt':True}));
finally:s.server_close()
