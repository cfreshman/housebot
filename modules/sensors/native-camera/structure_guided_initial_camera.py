import sys,json
from initial_camera_calibration import discover,STATE,solve
from structural_initial_camera_calibration import run
requested=sys.argv[1] if len(sys.argv)>1 else None
for rec,row in discover(STATE):
 if requested and rec["id"]!=requested:continue
 st=run(rec,row);top=[p["scanView"] for p in st["closestScanViews"]]
 # derive candidate focal from two physically orthogonal line families, not room-specific camera priors
 fs=[x["focalPxAt640"]*row[1]["width"]/640 for x in st["sourceStructural"].get("conditionalFocalCandidates",[])]
 if not fs: print(json.dumps({"state":"inconclusive-no-structural-focal","structural":st}));break
 seeds=sorted(set(round(x*k,2) for x in fs for k in [.9,1,1.1] if .35*row[1]["width"]<x*k<2.2*row[1]["width"]))
 out=solve(rec,row,STATE,view_ids=top,focal_hypotheses=seeds)
 out["structureFocalHypotheses"]=seeds;out["structureRankedScanViews"]=top
 print(json.dumps(out),flush=True);break
else:print("no fresh source")
