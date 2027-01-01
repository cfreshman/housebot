"""Independent Webcast gain. Pure calculations only; no device operation."""
import math
def logical_physical_percent(logical):
    if type(logical) is not int or not 0<=logical<=100:raise ValueError("invalid volume")
    return (logical*75+50)//100
def volume_gain(logical,reference):
    if type(reference) is not int or not 75<=reference<=100:raise ValueError("calibrate fixed master at 75–100 first")
    # PipeWire/PulseAudio's UI scalar is cubic; HTMLMediaElement.volume is linear.
    return (logical_physical_percent(logical)/reference)**3
def migration_gain(old_raw,target_raw,old_element=1.0):
    if type(old_raw) is not int or type(target_raw) is not int or not 0<=old_raw<=65536 or not 49152<=target_raw<=65536:
        raise ValueError("invalid measured reference")
    if type(old_element) not in (int,float) or not math.isfinite(old_element) or not 0<=old_element<=1:raise ValueError("invalid old gain")
    gain=old_element*(old_raw/target_raw)**3
    if gain>1:raise ValueError("target master too low to preserve actual music level")
    return gain
def valid_gain(value):
    return type(value) in (int,float) and math.isfinite(value) and 0<=value<=1
