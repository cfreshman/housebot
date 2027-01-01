"""Normal-light exact measured depth geometry, no models."""
import numpy as np
def point_from_depth(u,v,z,K,E,new_to_old):
 K=np.asarray(K,float);E=np.asarray(E,float);A=np.asarray(new_to_old,float)
 q=np.linalg.solve(K,np.array([u,v,1.],float))*float(z)
 X=E[:3,:3].T@(q-E[:3,3]);return A[:3,:3]@X+A[:3,3]
def projected_depth_pixel(X,K,E,new_to_old):
 A=np.asarray(new_to_old,float);E=np.asarray(E,float);K=np.asarray(K,float)
 new=np.linalg.solve(A[:3,:3],np.asarray(X,float)-A[:3,3])
 q=E[:3,:3]@new+E[:3,3];v=K@q;return np.r_[v[:2]/v[2],q[2]]

