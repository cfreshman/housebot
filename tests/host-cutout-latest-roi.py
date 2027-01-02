import importlib.util,sys,pathlib,time,types, numpy as np
root=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(root));from host_cutout_compositor import inspect

def load(name,path):
 spec=importlib.util.spec_from_loader(name,loader=None);m=importlib.util.module_from_spec(spec);m.__file__=str(path);exec(compile(path.read_text(),str(path),'exec'),m.__dict__);return m
new=load('new',root/'host_cutout_worker.py')
class FakeModel:
 def __init__(self):self.calls=[]
 def __call__(self,im,**kwargs):
  self.calls.append((im.shape,int(im[0,0,0])));time.sleep(.235)
  if len(self.calls)==1:return types.SimpleNamespace(boxes=[],masks=None)
  h,w=im.shape[:2];mask=np.zeros((h,w),np.float32);mask[10:h-10,w//3:2*w//3]=1
  class Boxes:
   conf=[.9]
   def __len__(self):return 1
  return types.SimpleNamespace(boxes=Boxes(),masks=types.SimpleNamespace(data=np.array([mask])))
def run(mod,modern,epoch='source-epoch'):
 det=mod.MaskModel.__new__(mod.MaskModel);det.model=FakeModel();det.device='cpu';det.imgsz=320;det.previous={};det.last_stats={};det.reacquire={};det.measure_face=lambda im,m:(None,0)
 first=np.full((100,180,3),100,np.uint8);second=np.full((100,180,3),200,np.uint8);sample=('source-epoch',1,time.monotonic(),first)
 candidate=det.infer('neutral',sample,'full',refresh=lambda:(epoch,2,time.monotonic(),second)) if modern else det.infer('neutral',sample,'full')
 assert candidate is not None; age=round((time.monotonic()-candidate.captured)*1000);eligible=inspect(candidate,'full',time.monotonic()) is not None
 return {'ageMs':age,'nativeSequence':candidate.sequence,'eligible':eligible,'secondInputPixel':det.model.calls[1][1],'passes':len(det.model.calls),'consumed':det.last_stats.get('consumed')}
b=run(new,True);c=run(new,True,'different-epoch');print(b,c);assert b['eligible'] and b['nativeSequence']==2 and b['secondInputPixel']==200 and b['passes']==2 and b['consumed']==('source-epoch',2);assert not c['eligible'] and c['nativeSequence']==1 and c['secondInputPixel']==100
print('PASS exact detector method with generated neutral raster and measured two-pass delay; no real model, capture, identity, or calls.')
