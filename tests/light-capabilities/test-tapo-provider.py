import asyncio, importlib.util
from dataclasses import dataclass
from pathlib import Path
spec=importlib.util.spec_from_file_location("tapo",Path(__file__).resolve().parents[2]/"modules/control/tapo-provider.py");p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
@dataclass
class LightState:
    light_on: bool|None=None
    brightness: int|None=None
    hue: int|None=None
    saturation: int|None=None
    color_temp: int|None=None
class Feature:
    minimum_value=2500
    maximum_value=6500
class Lamp:
    def __init__(self,dev):
        self.dev=dev;self.brightness=25;self.hsv=(0,100,25);self.color_temp=0
    def has_feature(self,k): return k in ("brightness","hsv")
    def get_feature(self,k): return Feature() if k=="color_temp" else None
    async def set_state(self,s):
        if s.light_on is not None:self.dev.is_on=s.light_on
        if s.brightness is not None:self.brightness=s.brightness
        if s.hue is not None:self.hsv=(s.hue,s.saturation,self.brightness);self.color_temp=0
        if s.color_temp is not None:self.color_temp=s.color_temp
class Dev:
    class Type:
        Plug="plug";WallSwitch="wall";StripSocket="outlet"
    def __init__(self,kind):
        self.device_type=kind;self.device_id=kind+"-fixture";self.alias="Mock "+kind;self.model="fixture"
        self.is_on=False;self.modules={"light":Lamp(self)} if kind=="bulb" else {}
    async def update(self):pass
    async def turn_on(self):self.is_on=True
    async def turn_off(self):self.is_on=False
async def main():
    d=Dev("bulb");a=p.descriptor(d,"light");assert a["kind"]=="light" and a["capability"]["colorTemperature"]=={"minK":2500,"maxK":6500};assert not d.is_on
    await p.write_device(d,"light",LightState,{"power":True,"brightness":72,"color":{"hue":180,"saturation":100}})
    s=(await p.read_device(d,"light"))["state"];assert s["power"] and s["brightness"]==72 and s["color"]=={"hue":180,"saturation":100}
    await p.write_device(d,"light",LightState,{"temperatureK":4000});assert (await p.read_device(d,"light"))["state"]["temperatureK"]==4000
    d=Dev("plug");assert p.descriptor(d,"light")["kind"]=="switch";await p.write_device(d,"light",LightState,{"power":True});assert d.is_on
    try:await p.write_device(d,"light",LightState,{"brightness":40})
    except ValueError:pass
    else:raise AssertionError("unsupported brightness accepted")
    assert p.descriptor(Dev("camera"),"light") is None
    print("PASS Tapo provider contract: actual capability-derived type and ranges, local state/command mapping, color and temperature, plug on/off, unrelated camera excluded (fake devices)")
asyncio.run(main())
