def guard_telemetry(output):
 # Only declared numerical host health and guard outcomes, not child results or text.
 def health(x):
  if not isinstance(x,dict):return None
  m=x.get("memoryFreePercentage");c=x.get("cpuIdlePercentage")
  if type(m) not in (int,float) or type(c) not in (int,float) or not 0<=m<=100 or not 0<=c<=100:return None
  return {"memoryFreePercentage":m,"cpuIdlePercentage":c}
 records=[]
 for line in (output or "").splitlines():
  try:x=json.loads(line)
  except (ValueError,TypeError):continue
  if not isinstance(x,dict):continue
  if x.get("phase")=="preflight" and isinstance(x.get("samples"),list) and len(x["samples"])==2:
   samples=[health(v) for v in x["samples"]]
   if all(samples):records.append({"phase":"preflight","samples":samples})
  elif x.get("state") in ("deferred-unhealthy","stopped-own-pair-pressure","pair-exited"):
   row={"state":x["state"]}
   reasons=x.get("reasons",[])
   if isinstance(reasons,list):row["reasons"]=[v for v in reasons if v in ("memory-pressure","cpu-idle","elapsed-time")]
   for k in ("health","after"):
    if v:=health(x.get(k)):row[k]=v
   for k in ("exitCode","worstMemoryFree"):
    v=x.get(k)
    if type(v) is int:row[k]=v
   records.append(row)
 return records
