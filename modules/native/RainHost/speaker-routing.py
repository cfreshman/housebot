"""Owner-run adapter for Rain's PipeWire source-only bus.

Activate only after authenticated renderer scheduling readiness is verified.
Physical sink monitor remains the AEC reference. No module-loopback.
"""
import argparse,json,pathlib,subprocess,os,re,time
BUS="housebot_origin"; RENDER_TAG="Housebot Group Renderer"
def call(*args):return subprocess.check_output(["pactl",*args],text=True,timeout=8).strip()
def items(run,what):return json.loads(run("-f","json","list",what))
def inspect(run=call):
    sinks=items(run,"sinks");default=run("get-default-sink")
    capture=next((s for s in sinks if s["name"]==BUS),None)
    hardware=[{"id":s["name"],"index":s["index"],"sample_specification":s.get("sample_specification"),"monitor_source":s.get("monitor_source"),"state":s.get("state")} for s in sinks if s["name"]!=BUS]
    return {"default":default,"origin_bus":capture is not None,"hardware":hardware}
def groups_inputs(run,index):return [s for s in items(run,"sink-inputs") if int(s["sink"])==int(index)]
def render_stream(s):return s.get("properties",{}).get("application.name")==RENDER_TAG
def exact_renderer_inputs(run,pid=None):
    return [s for s in items(run,"sink-inputs") if render_stream(s) and (pid is None or str(s.get("properties",{}).get("application.process.id"))==str(pid))]
def verify_renderer(state,run=call):
    info=inspect(run);physical=next((x for x in info["hardware"] if x["id"]==state["physical"]),None)
    if physical is None:raise RuntimeError("enrolled physical output missing")
    expected=set(state.get("renderer_inputs",[]));actual=exact_renderer_inputs(run,state.get("renderer_pid"))
    if expected and {str(x["index"]) for x in actual}!=expected:raise RuntimeError("renderer input identity changed")
    if expected and any(int(x["sink"])!=int(physical["index"]) for x in actual):raise RuntimeError("renderer moved off physical output; origin loop prevented")
    if info["origin_bus"] and info["default"]!=BUS:raise RuntimeError("origin default changed")
    return {**info,"physicalRendererVerified":bool(expected),"rendererInputs":[{"index":x["index"],"sink":x["sink"]} for x in actual]}

def restore(state,run=call):
    physical=state["physical"]
    sinks=items(run,"sinks");bus=next((s for s in sinks if s["name"]==BUS),None)
    if run("get-default-sink")==BUS:run("set-default-sink",physical)
    if bus is not None:
        for s in groups_inputs(run,bus["index"]):run("move-sink-input",str(s["index"]),physical)
        module=state.get("module")
        if module is None:
            # Recover exact owned null sink even after a crash between module creation and receipt update.
            found=[m for m in items(run,"modules") if m["name"]=="module-null-sink" and re.search(r"(?:^| )sink_name=housebot_origin(?: |$)",m.get("argument",""))]
            if len(found)!=1:raise RuntimeError("cannot prove origin module identity; retaining rollback receipt")
            module=found[0]["index"]
        run("unload-module",str(module))
    return inspect(run)
def activate(*,renderer_ready,renderer_pid=None,run=call,on_state=lambda state:None):
    if not renderer_ready:raise ValueError("renderer must be clock-verified before source interception")
    info=inspect(run)
    if info["origin_bus"]:raise RuntimeError("existing origin bus: restore before activating")
    old=info["default"];physical=next((s for s in info["hardware"] if s["id"]==old),None)
    if physical is None or not re.fullmatch(r"[A-Za-z0-9_.:-]+",old):raise RuntimeError("no unambiguous physical default sink")
    renderers=exact_renderer_inputs(run,renderer_pid)
    if renderer_pid is not None and (len(renderers)!=1 or int(renderers[0]["sink"])!=int(physical["index"])):raise RuntimeError("exact native renderer not initially attached to physical sink")
    state={"physical":old,"module":None,"renderer_pid":renderer_pid,"renderer_inputs":[str(x["index"]) for x in renderers]};on_state(state)
    try:
        state["module"]=int(run("load-module","module-null-sink",f"sink_name={BUS}","rate=48000","channels=2","sink_properties=device.description=Housebot_Local_Origin"))
        on_state(state)
        run("set-default-sink",BUS)
        for s in groups_inputs(run,physical["index"]):
            if not render_stream(s) and s.get("properties",{}).get("application.name")!="Housebot Direct Cue":run("move-sink-input",str(s["index"]),BUS)
        # PipeWire session managers may move even explicitly connected streams when the default changes.
        # Re-pin only the exact enrolled native renderer, then check actual sink membership before capture.
        for s in exact_renderer_inputs(run,renderer_pid):
            if str(s["index"]) in state["renderer_inputs"] and int(s["sink"])!=int(physical["index"]):run("move-sink-input",str(s["index"]),old)
        if renderer_pid is not None:time.sleep(.1);verify_renderer(state,run)
        return state
    except Exception:
        restore(state,run);raise
def write_state(path,data):
    temp=path.with_suffix(".tmp")
    with temp.open("w") as f:
        os.chmod(temp,0o600);json.dump(data,f);f.flush();os.fsync(f.fileno())
    temp.replace(path)
def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=["inspect","activate","restore","verify"]);p.add_argument("--state",type=pathlib.Path,default=pathlib.Path.home()/".housebot-group-routing.json");p.add_argument("--renderer-verified",action="store_true");p.add_argument("--renderer-pid",type=int);args=p.parse_args()
    if args.action=="inspect":print(json.dumps(inspect()));return
    if args.action=="verify":print(json.dumps(verify_renderer(json.loads(args.state.read_text()))));return
    if args.action=="activate":
        if not args.renderer_verified:raise RuntimeError("renderer not verified")
        old=inspect()
        if old["origin_bus"]:raise RuntimeError("existing origin bus")
        with args.state.open("x") as f:
            os.chmod(args.state,0o600);json.dump({"physical":old["default"],"module":None},f);f.flush();os.fsync(f.fileno())
        try:
            state=activate(renderer_ready=True,renderer_pid=args.renderer_pid,on_state=lambda state:write_state(args.state,state))
            print(json.dumps(state))
        except Exception:
            # Preserve original receipt if restoration failed.
            if not inspect()["origin_bus"]:args.state.unlink(missing_ok=True)
            raise
    else:
        print(json.dumps(restore(json.loads(args.state.read_text()))))
        args.state.unlink()
if __name__=="__main__":main()
