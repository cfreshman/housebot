import sys,json,time,subprocess
from pathlib import Path
import numpy as np
from sfm_candidate import stage,put
folder=Path(sys.argv[1]);r=folder/'reconstruction';source=r/'vio-triangulated';root=r/'vio-global-ba';root.mkdir(exist_ok=False);out=root/'sparse';out.mkdir()
try:
 stage(root,'bundle-adjustment',['bundle_adjuster','--input_path',source/'sparse','--output_path',out,'--BundleAdjustment.refine_focal_length','0','--BundleAdjustment.refine_principal_point','0','--BundleAdjustment.refine_extra_params','0','--BundleAdjustmentCeres.max_num_iterations','60'])
 tri=root/'triangulated';tri.mkdir();stage(root,'retriangulation',['point_triangulator','--database_path',source/'database.db','--image_path',r/'sfm'/'images','--input_path',out,'--output_path',tri,'--Mapper.num_threads','2','--Mapper.ba_refine_focal_length','0','--Mapper.ba_refine_extra_params','0'])
 exp=root/'export';exp.mkdir();stage(root,'export',['model_converter','--input_path',tri,'--output_path',exp,'--output_type','TXT']);pts=[x.split() for x in (exp/'points3D.txt').read_text().splitlines() if x and not x.startswith('#')];put(root/'status.json',dict(phase='candidate-done',points=len(pts),medianReprojectionPx=float(np.median([float(x[7]) for x in pts])) if pts else None,metricVerified=False,mapModified=False))
except BaseException as e:put(root/'status.json',dict(phase='incomplete',reason=str(e),mapModified=False));raise
