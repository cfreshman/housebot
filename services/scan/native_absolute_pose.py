"""Standard COLMAP absolute pose adapter for existing scan localization correspondences."""
import numpy as np, pycolmap as pc, cv2
def solve(X,u,K,dist,size,train,test,tol):
    """Return the existing quality contract; keep native estimator output separate from world registration."""
    w,h=map(int,size);inferred=K is None
    # COLMAP default unexplained focal prior for images without EXIF is 1.2*max dimension.
    # The actual estimator recovers focal from correspondences using built-in PnP-with-focal.
    params=[1.2*max(w,h),w/2,h/2,0.] if inferred else [float(K[0,0]),float(K[0,2]),float(K[1,2]),float(dist[0])]
    camera=pc.Camera(model="SIMPLE_RADIAL",width=w,height=h,params=params)
    est=pc.AbsolutePoseEstimationOptions()
    est.estimate_focal_length=inferred
    est.ransac.max_error=tol;est.ransac.random_seed=501;est.ransac.num_threads=1
    ref=pc.AbsolutePoseRefinementOptions()
    ref.refine_focal_length=inferred;ref.refine_extra_params=inferred
    r=pc.estimate_and_refine_absolute_pose(u[train],X[train],camera,est,ref,return_covariance=True)
    if not r:return None
    M=r["cam_from_world"].matrix();R=M[:,:3];t=M[:,3];C=-R.T@t
    xyz=r["cam_from_world"]*X[test];uv=camera.img_from_cam(xyz)
    err=np.linalg.norm(uv-u[test],axis=1);err[~np.isfinite(err)]=np.inf
    good=(err<=tol)&(xyz[:,2]>0);inTest=test[good]
    # Exactly the preexisting evaluation criterion, not a new promotion algorithm.
    regions=len(set(map(tuple,np.floor(u[inTest]/size*[4,3]))))
    selected=int(r["num_inliers"]);median=float(np.median(err))
    accepted=len(inTest)>=6 and len(inTest)*2>=len(test) and regions>=3 and selected>=12
    # Existing scan-index diagnostic: resample training inliers only, using
    # standard OpenCV pose refinement. Retain this field for downstream Sim3
    # alignment weighting; it is conditional scatter, not absolute uncertainty.
    mask=r.get("inlier_mask")
    scatter=[]
    if mask is not None:
        selected_ids=train[np.asarray(mask,dtype=bool)]
        if len(selected_ids)>=10:
            rv=cv2.Rodrigues(R)[0];tv=t.reshape(3,1);f,cx,cy,k=camera.params
            kin=np.array([[f,0,cx],[0,f,cy],[0,0,1.]])
            din=np.array([k,0.,0.,0.])
            rng=np.random.default_rng(316)
            for _ in range(16):
                ids=rng.choice(selected_ids,len(selected_ids),replace=True)
                dr,dt=cv2.solvePnPRefineLM(X[ids],u[ids],kin,din,rv.copy(),tv.copy())
                scatter.append(float(np.linalg.norm((-cv2.Rodrigues(dr)[0].T@dt).ravel()-C)))
    cov=r.get("covariance")
    return dict(focalPx=float(camera.params[0]),radial=float(camera.params[3]),estimatedLens=inferred,
                xyz=C.tolist(),rotation=R.tolist(),matches=len(X),trainingInliers=selected,
                testCount=len(test),testInliers=int(len(inTest)),heldoutRegions=regions,
                allTestMedianPx=median if np.isfinite(median) else None,conditionalScatter90=float(np.percentile(scatter,90)) if scatter else None,
                accepted=bool(accepted),units="COLMAP map units",poseProvider="pycolmap-native-absolute-pose",
                engineVersion=pc.__version__,nativePoseCovariance=cov.tolist() if cov is not None and np.isfinite(cov).all() else None)
