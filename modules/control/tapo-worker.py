# A single persistent adapter process, called by existing Housebot owner provider.
# No public port. Credentials come from the install's private provider profile,
# never passed on the process command line or printed to logs.
import asyncio, importlib.util, json, os, sys
from pathlib import Path
from kasa import Credentials, Module, LightState
spec=importlib.util.spec_from_file_location("tapo_provider",Path(__file__).with_name("tapo-provider.py"))
provider=importlib.util.module_from_spec(spec);spec.loader.exec_module(provider)

async def run():
    devices={}
    username=os.environ.get("KASA_USERNAME");password=os.environ.get("KASA_PASSWORD")
    credentials=Credentials(username,password) if username and password else None
    while True:
        line=await asyncio.to_thread(sys.stdin.readline)
        if not line:break
        request=None
        try:
            request=json.loads(line);op=request.get("op");request_id=request["id"]
            if op=="discover":
                rows=await provider.discover_local(credentials)
                # Stable vendor IDs, not IP address or nickname. No control
                # command is issued by discovery alone.
                devices.update({desc["id"]:(desc,device) for desc,device in rows})
                data={"devices":[desc for desc,_ in rows]}
            elif op in ("read","write"):
                desc,dev=devices[request["endpoint"]]
                if op=="read":data=await provider.read_device(dev,Module.Light)
                else:data=await provider.write_device(dev,Module.Light,LightState,request["state"])
            else:raise ValueError("Unknown operation")
            reply={"id":request_id,"ok":True,"data":data}
        except Exception as err:
            # No library exception body, IP address, credential or config dump.
            reply={"id":request.get("id") if isinstance(request,dict) else None,"ok":False,"error":type(err).__name__}
        print(json.dumps(reply,separators=(",",":")),flush=True)
    for _,dev in devices.values():
        try:await dev.disconnect()
        except Exception:pass

if __name__=="__main__":
    asyncio.run(run())
