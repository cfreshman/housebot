d=Path(__file__).parent
samples=[health(),health()]
print(json.dumps({"phase":"preflight","samples":samples}),flush=True)
if any(s["memoryFreePercentage"]<30 or s["cpuIdlePercentage"]<50 for s in samples):
 reasons=[k for k,failed in (("memory-pressure",any(s["memoryFreePercentage"]<30 for s in samples)),("cpu-idle",any(s["cpuIdlePercentage"]<50 for s in samples))) if failed]
 print(json.dumps({"state":"deferred-unhealthy","reasons":reasons}),flush=True);sys.exit(0)
env=dict(os.environ,OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",VECLIB_MAXIMUM_THREADS="1",MKL_NUM_THREADS="1")
source,depth_file,result_file,query_file=sys.argv[1:5]
out=d/result_file
cmd=["generated-child-only"]
p=subprocess.Popen(cmd,env=env,start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);busy=0;worst=100;start=time.monotonic()
while p.poll() is None:
 h=health();worst=min(worst,h["memoryFreePercentage"])
 if h["cpuIdlePercentage"]<50:busy+=1
 else:busy=0
 if h["memoryFreePercentage"]<30 or busy>=2 or time.monotonic()-start>120:
  reasons=[k for k,failed in (("memory-pressure",h["memoryFreePercentage"]<30),("cpu-idle",busy>=2),("elapsed-time",time.monotonic()-start>120)) if failed]
  os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=15);print(json.dumps({"state":"stopped-own-pair-pressure","health":h,"worstMemoryFree":worst,"reasons":reasons}),flush=True);sys.exit(0)
 time.sleep(1)
print(json.dumps({"state":"pair-exited","exitCode":p.returncode,"worstMemoryFree":worst,"after":health()}),flush=True)
