"""Tapo/Kasa provider boundary. No imports or I/O until the enrolled owner calls
the provider. A discovery result never authorizes an actuation."""
from time import time

def descriptor(dev, module_key):
    light = dev.modules.get(module_key)
    # Do not classify a socket as a light just because it has an indicator LED.
    kind = "light" if light is not None else "switch" if dev.device_type in (dev.Type.Plug, dev.Type.WallSwitch, dev.Type.StripSocket) else None
    if kind is None:
        return None
    cap = {"power": True}
    if light is not None:
        if light.has_feature("brightness"):
            cap["brightness"] = True
        if light.has_feature("hsv"):
            cap["hueSaturation"] = True
        if f := light.get_feature("color_temp"):
            cap["colorTemperature"] = {"minK": f.minimum_value, "maxK": f.maximum_value}
    # The provider ID is the library's stable unique ID, not IP/alias.
    return {"id": "tapo:" + dev.device_id, "deviceId": "tapo:" + dev.device_id,
            "provider": "python-kasa", "kind": kind,
            "label": dev.alias or dev.model, "capability": cap, "location": None}

def state(dev, module_key):
    desc = descriptor(dev, module_key)
    if desc is None:
        raise ValueError("Unsupported device type")
    cap = desc["capability"]
    result = {"power": dev.is_on if type(dev.is_on) is bool else None}
    light = dev.modules.get(module_key)
    if light is not None:
        if cap.get("brightness"):
            result["brightness"] = light.brightness
        if cap.get("colorTemperature"):
            value = light.color_temp
            result["temperatureK"] = value if cap["colorTemperature"]["minK"] <= value <= cap["colorTemperature"]["maxK"] else None
        if cap.get("hueSaturation"):
            h, s, _ = light.hsv
            result["color"] = {"hue": h, "saturation": s} if result.get("temperatureK") is None else None
    return {"available": True, "state": result, "reportedAtMs": int(time() * 1000)}

async def read_device(dev, module_key):
    await dev.update()
    return state(dev, module_key)

def _integer(v, lo, hi):
    if type(v) not in (int, float) or not lo <= v <= hi:
        raise ValueError("Invalid light property")
    return round(v)

async def write_device(dev, module_key, light_state, patch):
    await dev.update()
    desc = descriptor(dev, module_key)
    if desc is None or not isinstance(patch, dict) or not patch:
        raise ValueError("Unknown light or empty patch")
    cap = desc["capability"]
    kwargs = {}
    for key, value in patch.items():
        if key == "power" and type(value) is bool:
            kwargs["light_on"] = value
        elif key == "brightness" and cap.get("brightness"):
            kwargs["brightness"] = _integer(value, 0, 100)
        elif key == "temperatureK" and cap.get("colorTemperature"):
            kwargs["color_temp"] = _integer(value, cap["colorTemperature"]["minK"], cap["colorTemperature"]["maxK"])
        elif key == "color" and cap.get("hueSaturation") and isinstance(value, dict):
            kwargs["hue"] = _integer(value.get("hue"), 0, 360) % 360
            kwargs["saturation"] = _integer(value.get("saturation"), 0, 100)
            if cap.get("colorTemperature"): kwargs["color_temp"] = 0
        else:
            raise ValueError("Unsupported light property")
    if "temperatureK" in patch and "color" in patch:
        raise ValueError("Choose one color mode")
    light = dev.modules.get(module_key)
    if light is None:
        await (dev.turn_on() if kwargs["light_on"] else dev.turn_off())
    elif set(kwargs) == {"light_on"}:
        await (dev.turn_on() if kwargs["light_on"] else dev.turn_off())
    else:
        await light.set_state(light_state(**kwargs))
    # A command promise is not readback: the controller calls read_device again.
    return {"accepted": True}

async def discover_local(credentials=None):
    from kasa import Discover, Module
    devices = await Discover.discover(credentials=credentials)
    rows = []
    for dev in devices.values():
        try:
            await dev.update()
            for child in dev.children or [dev]:
                desc = descriptor(child, Module.Light)
                if desc:
                    rows.append((desc, child))
        except Exception:
            # Inaccessible/unsupported devices are not falsely registered.
            continue
    return rows
