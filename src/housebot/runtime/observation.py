"""Common observation envelope for existing sensor evidence, not an additional store.

Source ticks and receiver-arrival clocks retain their independent domains. A caller
can add captureTime only from an independent clock calibration; neither source PTS
nor arrival time alone estimates optical exposure or microphone sample time.
"""
from __future__ import annotations

from collections.abc import Mapping
from fractions import Fraction
import hashlib
import json
import math


def _id(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must identify an existing source/domain/evidence")
    return value


def _int(value, name):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be integer ticks")
    return value


def _positive(value, name):
    value = _int(value, name)
    if value <= 0:
        raise ValueError(f"{name} must be positive")
    return value


def _source(value, numerator, denominator, domain, end=None):
    result = {
        "value": _int(value, "sourceTime.value"),
        "timebaseNumerator": _positive(numerator, "timebase numerator"),
        "timebaseDenominator": _positive(denominator, "timebase denominator"),
        "domainId": _id(domain, "source domain"),
    }
    if end is not None:
        result["endValue"] = _int(end, "sourceTime.endValue")
        if end <= value:
            raise ValueError("source span must have positive length")
    return result


def _arrival(value, domain):
    return {
        "value": _int(value, "arrivalTime.value"),
        "timebaseNumerator": 1,
        "timebaseDenominator": 1_000_000_000,
        "domainId": _id(domain, "arrival domain"),
    }


def _capture(value):
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("captureTime requires the caller's independent clock calibration")
    start = _int(value.get("startNs"), "captureTime.startNs")
    end = value.get("endNs")
    if end is not None and _int(end, "captureTime.endNs") < start:
        raise ValueError("captureTime.endNs must not precede startNs")
    uncertainty = _int(value.get("uncertaintyNs"), "captureTime.uncertaintyNs")
    if uncertainty < 0:
        raise ValueError("captureTime.uncertaintyNs cannot be negative")
    return {
        "startNs": start,
        "endNs": end,
        "clockDomainId": _id(value.get("clockDomainId"), "capture clock domain"),
        "uncertaintyNs": uncertainty,
        "method": _id(value.get("method"), "capture calibration method"),
        "calibrationId": _id(value.get("calibrationId"), "capture clock calibration ID"),
    }


def _geometry(value):
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("geometry must reference the existing frame and calibration")
    result = {"frameId": _id(value.get("frameId"), "geometry frame ID")}
    for name in ("mapVersion", "calibrationId", "units"):
        val = value.get(name)
        if val is not None and not isinstance(val, (str, int)):
            raise ValueError(f"geometry.{name} must identify existing geometry")
        result[name] = val
    return result


def _observation(sensor, stream, epoch, sequence, media, source, arrival, evidence,
                 capture_time, geometry=None, quality=None):
    identity = {
        "sensorId": _id(sensor, "sensor ID"),
        "streamId": _id(stream, "stream ID"),
        "captureEpoch": _id(epoch, "capture epoch"),
        "sequence": None if sequence is None else _int(sequence, "sequence"),
        "mediaType": media,
        "sourceTime": source,
        **evidence,
    }
    # Arrival, calibrated time, geometry and quality can be refined without
    # inventing a new capture or changing the immutable original evidence ID.
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True,
                                       separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
    result = {
        "observationId": "sha256:" + digest,
        **identity,
        "arrivalTime": arrival,
        "captureTime": _capture(capture_time),
        "geometry": _geometry(geometry),
        "quality": {} if quality is None else dict(quality),
    }
    return result


def _milliseconds_ticks(value):
    # Browser performance.now() is a decimal millisecond counter. Preserve all
    # digits received in JSON as integer ticks/rational timebase, not float ns.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("browserMonotonicMs must be numeric")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("browserMonotonicMs must be finite")
    ms = Fraction(str(value))
    return ms.numerator, 1, ms.denominator * 1000


def video_observation(sensor_id, stream_id, frame_sha256, capture_clock, *,
                      arrival_domain_id, geometry=None, capture_time=None,
                      source_domain_id=None, clock_witness=None):
    """Normalize the existing NUT, native macOS, or browser video captureClock.

    source_domain_id is explicitly provided by the adapter, or embedded in
    captureClock.sourceDomainId. For NUT, arrival_domain_id identifies the
    receiver's monotonic clock (decodedArrivalMonotonicNs); for native macOS
    and browser it identifies receiver UTC (receivedUtcNs). Do not share domains
    merely because timestamps use the same units.
    """
    if not isinstance(capture_clock, Mapping):
        raise ValueError("captureClock must identify actual source timing")
    clock = capture_clock
    domain = _id(source_domain_id if source_domain_id is not None else clock.get("sourceDomainId"),
                 "source domain")
    sequence = clock.get("sequence")
    if "sourcePts" in clock:
        epoch = clock.get("decoderEpoch")
        source = _source(clock["sourcePts"], clock.get("sourceTimebaseNumerator"),
                         clock.get("sourceTimebaseDenominator"), domain)
        arrival = _arrival(clock.get("decodedArrivalMonotonicNs"), arrival_domain_id)
        quality = {"clockBasis": "decoder-source-pts", "transportEpoch": clock.get("transportEpoch")}
    elif "ptsValue" in clock:
        epoch = clock.get("streamEpoch")
        source = _source(clock["ptsValue"], 1, clock.get("ptsTimescale"), domain)
        arrival = _arrival(clock.get("receivedUtcNs"), arrival_domain_id)
        quality = {"clockBasis": "native-source-pts"}
    elif "browserMonotonicMs" in clock:
        epoch = clock.get("streamEpoch")
        value, numerator, denominator = _milliseconds_ticks(clock["browserMonotonicMs"])
        source = _source(value, numerator, denominator, domain)
        arrival = _arrival(clock.get("receivedUtcNs"), arrival_domain_id)
        quality = {"clockBasis": "browser-monotonic"}
    else:
        raise ValueError("captureClock has no supported source tick counter")
    if clock_witness is None:
        clock_witness = clock.get("localClockWitness")
    if clock_witness is not None:
        quality["localClockWitness"] = dict(clock_witness)
    return _observation(sensor_id, stream_id, epoch, sequence, "video", source,
                        arrival, {"frameId": _id(frame_sha256, "frame SHA256")},
                        capture_time, geometry, quality)


def pcm_observation(sensor_id, stream_id, epoch, sample_start, sample_end, sample_rate, *,
                    source_domain_id, arrival_ns, arrival_domain_id, evidence_id,
                    capture_time=None, quality=None, clock_witness=None):
    """Normalize an existing PCM blob with half-open [sample_start, sample_end).

    Source and arrival clocks must be explicitly identified. No capture estimate
    is inferred from sample rate, arrival, buffering, or source clock alone.
    """
    source = _source(sample_start, 1, sample_rate, source_domain_id, sample_end)
    arrival = _arrival(arrival_ns, arrival_domain_id)
    if clock_witness is not None:
        quality = dict(quality or {})
        quality["localClockWitness"] = dict(clock_witness)
    return _observation(sensor_id, stream_id, epoch, None, "audio", source,
                        arrival, {"blobId": _id(evidence_id, "audio evidence ID")},
                        capture_time, None, quality)

"""Native observation channel identity derived at already existing ingress.
No new capture, device enumeration, clock assumption or extra PCM storage."""
def channel_observation(source,epoch,reported,wire,body):
    # Browser reported count is a MediaTrackSettings receipt, never physical
    # capsule geometry. Wire channels are stable only in this format epoch.
    if type(wire)is not int or wire<1 or len(body)%(4*wire):raise ValueError("native PCM channel shape")
    v=memoryview(body).cast("I")
    groups=[]
    for ch in range(wire):
        for g in groups:
            if v[ch::wire]==v[g[0]::wire]:
                g.append(ch);break
        else:groups.append([ch])
    return {"sourceIdentity":source,"identityBasis":"existing enrolled opaque microphone capability",
            "formatEpoch":epoch,"reportedCaptureChannels":reported if type(reported)is int and reported>0 else None,
            "reportedCountBasis":"browser track settings, not physical element count",
            "wireChannels":wire,"wireChannelIds":[source+":"+epoch+":wire:"+str(i)for i in range(wire)],
            "exactDuplicateChannelGroups":[g for g in groups if len(g)>1],
            "distinctWaveformGroups":len(groups),"relationshipBasis":"exact packed float32 bit equality within this packet",
            "physicalElementIdentity":None,"geometry":None,"independentSpatialChannelsEstablished":None}
def source_clock_observation(source,epoch,rate,start,end,browser_mono,browser_wall,received):
    return {"sampleDomainId":source+":"+epoch+":native-samples","sampleRate":rate,
            "sampleStart":start,"sampleEnd":end,
            "callbackDomainId":source+":"+epoch+":performance-now","browserMonotonicMs":browser_mono,
            "browserObservedAtMs":browser_wall,"arrivalDomainId":"box-utc-observed","receivedUtcNs":received,
            "captureAdcTime":None,"crossDeviceClockTransform":None,"crossDeviceSynchronization":"unverified",
            "basis":"source-local PCM sample counter, browser callback/UTC estimates and actual owner receipt retained separately"}
