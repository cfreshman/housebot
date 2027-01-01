"""Choose a candidate 15-minute trigger phase between the other lanes."""
import argparse,datetime,time,json
def complementary_phase(phases,period=900):
 p=sorted({float(x)%period for x in phases})
 if not p:return 0.
 arcs=[((p[(i+1)%len(p)]-v)%period or period,v) for i,v in enumerate(p)]
 gap,start=max(arcs,key=lambda x:(x[0],-x[1]));return (start+gap/2)%period
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('existing_phase_seconds',nargs='*',type=float);a=p.parse_args()
 now=time.time();phase=complementary_phase(a.existing_phase_seconds);target=now-now%900+phase
 if target<=now:target+=900
 print(json.dumps({'phase_seconds':phase,'first_trigger_utc':datetime.datetime.fromtimestamp(target,datetime.timezone.utc).isoformat(),'repeat_seconds':900}))
