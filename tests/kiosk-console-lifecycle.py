import subprocess,tempfile,time,pathlib,json,urllib.request,sys,os
root=pathlib.Path(__file__).parent;venv=sys.argv[1];helper=root.parent/'tools/kiosk_console_control.py'
with tempfile.TemporaryDirectory() as temp:
 d=pathlib.Path(temp);queue=d/'queue.json';receipt=d/'receipt.json';log=d/'stdout.log';si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
 def launch():
  receipt.unlink(missing_ok=True)
  with log.open('ab') as out:p=subprocess.Popen([venv,'-B',str(root/'kiosk-console-server.py'),str(queue),str(receipt),sys.argv[2]],cwd=root,creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=si,stdout=out,stderr=out)
  for _ in range(100):
   try:r=json.loads(receipt.read_text());break
   except (FileNotFoundError,ValueError):time.sleep(.05)
  else:raise RuntimeError('Fixture readiness failed')
  with urllib.request.urlopen(f"http://127.0.0.1:{r['port']}/status",timeout=3) as h:assert h.status==200
  return p,r
 def inspect(r):return json.loads(subprocess.check_output([sys.executable,'-B',str(helper),'inspect',str(r['pid'])],text=True))['members']
 p,r=launch();members=inspect(r);assert set(members)=={p.pid,r['pid']};before=queue.read_bytes()
 # Wrong exact expected pair must refuse without signaling this disposable server.
 wrong=subprocess.run([sys.executable,'-B',str(helper),'interrupt',str(r['pid']),str(p.pid),'1'],capture_output=True,text=True);assert wrong.returncode!=0 and p.poll() is None;assert inspect(r)==members
 result=json.loads(subprocess.check_output([sys.executable,'-B',str(helper),'interrupt',str(r['pid']),*map(str,members)],text=True));assert result['signal'] and result['members']==members;p.wait(timeout=10);assert json.loads(receipt.read_text())['ordinaryKeyboardInterrupt'];assert queue.read_bytes()==before
 print('Exact disposable console pair',members,'normal KeyboardInterrupt confirmed, queue bytes unchanged, exit',p.returncode)
 p,r=launch();members=inspect(r);assert set(members)=={p.pid,r['pid']};assert queue.read_bytes()==before;subprocess.check_output([sys.executable,'-B',str(helper),'interrupt',str(r['pid']),*map(str,members)],text=True);p.wait(timeout=10);assert json.loads(receipt.read_text())['ordinaryKeyboardInterrupt'];assert queue.read_bytes()==before
 print('PASS ordinary documented OS stop and same owner relaunch on disposable actual Kiosk server, exact console membership guard, no forced termination or real runtime action.')
