"""Fit camera centers for uncalibrated video. Rejected fits never receive display coordinates."""
from localize import *
P=Path(__file__).resolve().parent
def fit(m,path):
 im=cv2.imread(str(path),cv2.IMREAD_GRAYSCALE)
 if im is None:return None
 h,w=im.shape;ratio=min(1600/max(h,w),1.)
 size=(round(w*ratio),round(h*ratio))
 small=cv2.resize(im,size,interpolation=cv2.INTER_AREA)
 kp,d=cv2.SIFT_create(nfeatures=3200,contrastThreshold=.02).detectAndCompute(small,None)
 if d is None:return None
 return m.solve(np.array([k.pt for k in kp]),d,None,None,size)
