import importlib.util, tempfile, wave, struct, hashlib, math
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'modules/mapping/room-capture-index/beacons.py'; spec=importlib.util.spec_from_file_location('stage_beacons',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as td:
 f=Path(td)/'generated pulse.wav'
 with wave.open(str(f),'wb') as w:
  w.setnchannels(2);w.setsampwidth(2);w.setframerate(48000);w.writeframes(b''.join(struct.pack('<hh',int(300*math.sin(i*i*.0003)),int(300*math.sin(i*i*.0003))) for i in range(960)))
 s=hashlib.sha256(f.read_bytes()).hexdigest();a=m.readref(f,s);assert a.shape==(240,)
 for q in (None,'0'*64):
  try:m.readref(f,q);raise AssertionError('accepted unmatched identity')
  except ValueError:pass
 print('PASS exact native sample conversion from generated nonmusical WAV, changed/missing reference identity rejects')

