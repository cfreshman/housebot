"""Local, expressly enabled PC wake-word input. Emits only post-wake PCM.

No remote network, audio file writes, subprocess commands, or speaker playback. Local numeric status and loopback RMS only. The caller
owns UI state and explicitly starts/stops this process.
"""
import argparse
import base64
from collections import deque
import json
import math
import queue
import socket
import uuid
import os
import time
from pathlib import Path

SAMPLE_RATE = 16000
FRAME_SAMPLES = 1280
FRAME_BYTES = FRAME_SAMPLES * 2
FRAME_MS = 80

# PortAudio can leave a stream object active but permanently stop callbacks
# after endpoint topology changes. A silent stream still supplies PCM frames.
class CaptureHeartbeat:
    def __init__(self,clock=time.monotonic,timeout=4.):
        self.clock=clock;self.timeout=timeout;self.last_valid=clock()
    def observed(self):self.last_valid=self.clock()
    def expired(self):return self.clock()-self.last_valid>=self.timeout


def reset_on_pink_loss(usable,was_unavailable,reset_wake,reset_vad):
    """Invalidate detector history on loss once, rather than repeatedly compute
    reset embeddings when no verified microphone frame may enter either model.
    """
    if not usable and not was_unavailable:
        reset_wake();reset_vad()
    return not usable

class MicGain:
    """Bounded local auto gain; learn quiet-room RMS, not speech content."""

    def __init__(self, *, max_gain=24., target_rms=2970.):
        import numpy as np
        self.np = np
        self.max_gain = max_gain
        self.target_rms = target_rms
        self.room = deque(maxlen=64)
        self.gain = 1.
        self.latest_rms = 0.

    def process(self, data, *, learn=True):
        np = self.np
        samples = data.astype(np.float32)
        peak = float(np.max(np.abs(samples)))
        if peak == 0:
            if learn:
                self.room.append(0.)
            self.gain = 1.
            self.latest_rms = 0.
            return data
        # Remove DC from the RMS estimate only; do not filter stored samples.
        rms = float(np.sqrt(np.mean((samples - samples.mean()) ** 2)))
        self.latest_rms = rms
        # Relative quiet-room floor keeps steady background from being lifted.
        floor = max(12., float(np.percentile(self.room, 20))) if len(self.room) >= 6 else max(12., rms)
        if learn:
            self.room.append(rms)
        strength = min(1., max(0., (rms / floor - 1.25) / 1.25))
        wanted = 1. + strength * (min(self.max_gain, max(1., self.target_rms / max(1., rms))) - 1.)
        # Fast reduction, slower boost, hard headroom before integer conversion.
        self.gain = min(wanted, self.gain + .5 * (wanted - self.gain)) if wanted > self.gain else wanted
        self.gain = min(self.gain, 32000. / peak)
        return np.rint(samples * self.gain).astype("<i2")


def mic_level_windows(samples, frame_end_ms):
    # Two measured 40ms RMS windows from the existing 80ms capture block.
    # Raw levels exclude DC exactly like the original microphone meter.
    import numpy as np
    points = []
    for i in range(2):
        part = samples[i * 640:(i + 1) * 640].astype(np.float32)
        rms = float(np.sqrt(np.mean((part - part.mean()) ** 2)))
        points.append({"at": frame_end_ms - 60 + i * 40, "rms": round(min(32768., max(0., rms)), 1)})
    return points


class MicStatus:
    """Local latest numeric heartbeat only, no audio, text or history."""
    def __init__(self):
        root = os.environ.get("LOCALAPPDATA")
        self.path = Path(root) / "OrbitLocal" / "jarvis-mic-level.json" if root else None
        self.level_socket = None
        try:
            self.level_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.level_socket.setblocking(False)
        except OSError:
            pass
        self.next = 0.
        self.was_recording = False
        self.wake_at = 0
        self.ended_at = 0
        self.scores = deque(maxlen=25)
        self.long_scores = deque(maxlen=375)
        self.raw_scores = deque(maxlen=375)
        self.housebot_threshold = None
        self.wake_trigger = None
        self.failure = None
        self.failure_at = 0
        self.input_device = None
        if self.path:
            try:
                prior = json.loads(self.path.read_text(encoding="utf8"))
                self.wake_at = int(prior.get("wakeAt", 0))
                self.ended_at = int(prior.get("endedAt", 0))
                self.failure = prior.get("failure") if prior.get("failure") in (
                    "capture_status", "frame_size", "capture_queue", "wake_inference",
                    "voice_inference", "microphone", "frame_processing", "capture_timeout") else None
                self.failure_at = int(prior.get("failureAt", 0)) if self.failure else 0
            except (OSError, ValueError, TypeError):
                pass

    def publish_levels(self, samples, frame_end_ms, recording, score=None, raw_score=None, aligned_vad=None, cleaned=None, aec_mode=None):
        if self.level_socket is None:
            return
        try:
            body = {"points": mic_level_windows(samples, frame_end_ms), "recording": bool(recording)}
            if cleaned is not None:
                for p, c in zip(body["points"], mic_level_windows(cleaned, frame_end_ms)):
                    p["cleanRms"] = c["rms"]
                    p["aecMode"] = aec_mode or "shadow"
            if self.housebot_threshold is not None and raw_score is not None:
                body["points"][-1].update(wakeScore=float(score or 0.),wakeRawScore=float(raw_score),
                                          wakeVAD=float(aligned_vad or 0.),wakeThreshold=self.housebot_threshold)
            self.level_socket.sendto(json.dumps(body, separators=(",", ":")).encode("utf8"), ("127.0.0.1", 18781))
        except OSError:
            pass

    def fail(self, reason):
        self.failure = reason
        self.failure_at = int(time.time() * 1000)
        self.next = 0.
        self.update(0., False)
    def update(self, rms, recording, score=None, raw_score=None, aligned_vad=None):
        if recording:
            self.scores.clear()
        elif score is not None:
            self.scores.append(float(score))
            if self.housebot_threshold is not None:
                self.long_scores.append((int(time.time()*1000),float(score)))
        now = time.monotonic()
        at = int(time.time() * 1000)
        while self.long_scores and at - self.long_scores[0][0] > 30000:
            self.long_scores.popleft()
        peak=max(self.long_scores,key=lambda x:x[1],default=(0,0.))
        if raw_score is not None: self.raw_scores.append((at,float(raw_score),float(aligned_vad or 0.)))
        while self.raw_scores and at - self.raw_scores[0][0] > 30000: self.raw_scores.popleft()
        raw_peak=max(self.raw_scores,key=lambda x:x[1],default=(0,0.,0.))
        transition = bool(recording) != self.was_recording
        if transition:
            if recording:
                self.wake_at = at
            else:
                self.ended_at = at
        self.was_recording = bool(recording)
        if not self.path or (not transition and now < self.next):
            return
        self.next = now + .25
        temp = self.path.with_suffix(".tmp")
        try:
            body = {"at": at, "rms": round(min(32768., max(0., rms)), 1),
                    "recording": bool(recording), "wakeAt": self.wake_at, "endedAt": self.ended_at,
                    "wakeScoreMax": round(max(self.scores, default=0.), 4),
                    "failure": self.failure, "failureAt": self.failure_at, "inputDevice": self.input_device}
            if hasattr(self,"speech_gain_info"):body["speechGain"]=self.speech_gain_info
            if self.housebot_threshold is not None:
                body.update(wakeTrigger=self.wake_trigger,housebotThreshold=self.housebot_threshold,housebotPeak30s=round(peak[1],4),housebotPeakAt=peak[0],housebotRawPeak30s=round(raw_peak[1],4),housebotRawPeakAt=raw_peak[0],housebotVADAtRawPeak=round(raw_peak[2],4))
            temp.write_text(json.dumps(body, separators=(",", ":")), encoding="utf8")
            os.replace(temp, self.path)
        except OSError:
            pass

class WakeGate:
    def __init__(self, emit, *, threshold=.6, start_ms=4000, silence_ms=2400,
                 max_ms=600000, cooldown_ms=2500):
        self.emit = emit
        self.threshold = threshold
        self.start_ms = start_ms
        self.silence_ms = silence_ms
        self.max_ms = max_ms
        self.cooldown_ms = cooldown_ms
        self.session = None
        self.cooldown = 0
        self.elapsed = 0
        self.quiet = 0
        self.voiced = 0
        self.part = 0

    def _event(self, kind, **fields):
        self.emit({"kind": kind, "session": self.session, **fields})

    def _end(self, cancelled=False):
        if self.session is not None:
            self._event("cancel" if cancelled else "end", part=self.part,
                        bytes=self.part * FRAME_BYTES)
        self.session = None
        self.cooldown = self.cooldown_ms
        self.elapsed = self.quiet = self.voiced = self.part = 0

    def cancel(self):
        self._end(True)

    def feed(self, pcm, score=0, speaking=False):
        if len(pcm) != FRAME_BYTES:
            self.cancel()
            raise ValueError("Invalid microphone frame")
        if self.session is None:
            self.cooldown = max(0, self.cooldown - FRAME_MS)
            if self.cooldown == 0 and score >= self.threshold:
                self.session = str(uuid.uuid4())
                self._event("wake")
            # No idle audio leaves this function, including the wake phrase.
            return
        self.elapsed += FRAME_MS
        if speaking:
            self.voiced += FRAME_MS
            self.quiet = 0
        else:
            self.quiet += FRAME_MS
        self._event("chunk", part=self.part,
                    samples=base64.b64encode(pcm).decode("ascii"))
        self.part += 1
        if not self.voiced and self.elapsed >= self.start_ms:
            self._end(True)
        elif ((self.voiced >= 240 and self.quiet >= self.silence_ms)
              or self.elapsed >= self.max_ms):
            self._end(self.voiced < 240)


def emit(value):
    print(json.dumps(value, separators=(",", ":")), flush=True)


class HousebotShadow:
    """Opt-in numeric-only trial; no PCM, transcripts, or wake dispatch."""
    def __init__(self, directory, trial_id):
        self.path = directory / "shadow-scores.json"
        self.trial_id = trial_id
        self.started = int(time.time() * 1000)
        self.frames = 0
        self.events = deque(maxlen=128)
        self.peak = 0.
        self.recent = deque(maxlen=25)
        self.last_hit = -100000
        self.last_write = 0

    def update(self, score, at):
        score = max(0., min(1., float(score)))
        self.frames += 1
        self.peak = max(self.peak, score)
        self.recent.append(score)
        hit = score >= 1.0 and at - self.last_hit >= 2500
        if hit:
            self.last_hit = at
            self.events.append({"at": at, "score": score})
        if not hit and at - self.last_write < 500:
            return
        data = {"mode": "housebot-numeric-shadow", "trialId": self.trial_id,
                "pid": os.getpid(), "startedAt": self.started, "observedAt": at,
                "threshold": 1.0, "frames": self.frames, "score": score,
                "recentMax": max(self.recent, default=0.), "peak": self.peak,
                "events": list(self.events)}
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf8")
            os.replace(temp, self.path)
            self.last_write = at
        except OSError:
            # The existing microphone stream must never depend on a reader.
            pass


def housebot_shadow_config():
    directory = Path(__file__).resolve().parent.parent / "work" / "housebot-wake"
    config = directory / "shadow-test.json"
    if not config.exists():
        return None
    value = json.loads(config.read_text(encoding="utf-8-sig"))
    if value.get("mode") != "housebot-numeric-shadow" or not value.get("trialId"):
        raise ValueError("Invalid signed-off Housebot shadow configuration")
    model = directory / "hey_housebot.onnx"
    import hashlib
    if hashlib.sha256(model.read_bytes()).hexdigest() != "c45874e54716263333d5a10a847d9f90dad6babee0c44e8f430f67b59b3bde59":
        raise ValueError("Housebot shadow model integrity mismatch")
    return model, HousebotShadow(directory, value["trialId"])

def conversation_trigger(settings):
    """Trigger is independent of the Housebot conversational backend."""
    if settings.get("active") is not True:
        raise ValueError("Housebot conversation is not active")
    trigger=settings.get("trigger","hey_housebot")
    if trigger=="hey_jarvis":
        # Exact historic Jarvis detector gate; same original ONNX and VAD=.5.
        return trigger,.6
    threshold=settings.get("threshold")
    if trigger!="hey_housebot" or not isinstance(threshold,(int,float)) or not 0 < threshold <= 1:
        raise ValueError("Invalid active Housebot threshold")
    return trigger,float(threshold)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--enabled", action="store_true")
    parser.add_argument("--device", type=int)
    parser.add_argument("--housebot-model")
    parser.add_argument("--housebot-threshold", type=float)
    args = parser.parse_args()
    if not args.enabled:
        parser.error("Explicit microphone enable required")
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"
    # Wake worker runs one 80ms PCM stream; avoid two large OpenBLAS pools.
    # Runner-local only; no system/environment configuration changes.
    os.environ["OPENBLAS_NUM_THREADS"]="1"
    import numpy as np
    import sounddevice as sd
    from openwakeword.model import Model
    from openwakeword.vad import VAD

    # Only the expressly configured numeric trial replaces active wake inference.
    # No wake gate is armed in trial mode. Ordinary Jarvis remains unchanged.
    conversation = bool(args.housebot_model)
    wake_trigger = "hey_housebot" if conversation else "hey_jarvis"
    if conversation:
        import hashlib
        model_file=Path(args.housebot_model)
        config_file=model_file.parent / "conversation-active.json"
        wake_trigger,args.housebot_threshold=conversation_trigger(json.loads(config_file.read_text(encoding="utf-8-sig")))
        def configured_threshold():
            trigger, threshold=conversation_trigger(json.loads(config_file.read_text(encoding="utf-8-sig")))
            if trigger != wake_trigger:
                raise ValueError("Rearm microphone to change its wake trigger")
            return threshold
        if wake_trigger == "hey_housebot":
            if not model_file.is_file():
                parser.error("Explicit installed Housebot model required")
            if hashlib.sha256(model_file.read_bytes()).hexdigest() != "c45874e54716263333d5a10a847d9f90dad6babee0c44e8f430f67b59b3bde59":
                parser.error("Housebot wake model integrity mismatch")
    configured = None if conversation else housebot_shadow_config()
    shadow = configured[1] if configured else None
    models = ([str(model_file)] if wake_trigger == "hey_housebot" else ["hey_jarvis"]) if conversation else [str(configured[0])] if configured else ["hey_jarvis"]
    model = Model(wakeword_models=models, inference_framework="onnx",
                  vad_threshold=.5)
    speech = VAD()
    gain = MicGain()
    speech_gain_enabled = False
    event_tap = clean_tap = postgain_tap = None
    postgain_epoch=str(uuid.uuid4());postgain_sample_end=0;postgain_window_sequence=0;last_archive_frame_end=None
    intercom_raw_hook = None
    try:
        from housebot_audio_event_tap_quality_candidate import AudioEventTap
        event_tap = AudioEventTap()
        if conversation:
            clean_tap = AudioEventTap('pc-mic-echo-cancelled')
            postgain_tap = AudioEventTap('pc-mic-postgain')
    except (ImportError, OSError, RuntimeError):
        pass
    mic_status = MicStatus()
    if conversation: mic_status.housebot_threshold=args.housebot_threshold;mic_status.wake_trigger=wake_trigger
    # Echo cancellation only affects the Jarvis path; retain the raw world-model tap.
    aec = reference = mac_reference = physical_reference = None
    group_references={};group_reference_errors={};group_coverage=None;diagnostic_capture=None;scheduled_consumers=[];path_receipt=None;quiet_calibration=None
    mac_reference_error = physical_reference_error = None
    aec_mode = "shadow"
    barge_in = False
    aec_config = Path(__file__).resolve().parents[1] / "work" / "housebot-wake" / "aec.json"
    aec_status = Path(os.environ.get("LOCALAPPDATA", ".")) / "OrbitLocal" / "jarvis-aec-status.json"
    aec_next = 0.
    pause_marker = aec_config.parent / "station-paused"
    was_paused = False
    was_pink_unavailable = False
    if conversation:
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "work"))
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Housebot" / "intercom"))
            from aec_realtime import RainReference, AlignedEcho
            try:
                boot_cfg=json.loads(aec_config.read_text(encoding="utf-8-sig"))
            except (OSError,ValueError,TypeError):boot_cfg={}
            rain=boot_cfg.get("rainTimedReference",{})
            if rain.get("enabled") is True and rain.get("stereo") is True:
                from aec_rain_stereo_timed_reference_candidate import TimedStereoRainReference
                reference=TimedStereoRainReference(rain["outputUid"])
                # Explicit stereo enrollment requires both physical channels.
                # No silent mono fallback if the verified stereo producer fails.
                refs=dict(reference.refs)
            else:
                if rain.get("enabled") is True:
                    from aec_rain_timed_reference_candidate import TimedRainReference
                    reference=TimedRainReference(rain["outputUid"])
                else:reference=RainReference()
                aec=AlignedEcho(reference);refs={"rain":reference}
            # All enrolled physical playback references are independent of
            # the original raw microphone and of any origin/mixer bus.
            try:
                mac=boot_cfg.get("macPlaybackReference",{})
                if mac.get("enabled") is True:
                    from aec_multireference_candidate import TLSMacReference
                    tls_dir=Path(__file__).resolve().parents[1]/"work"/"dot-kiosk-archive"/"archive-tls"
                    mac_reference=TLSMacReference(mac["bind"],int(mac["port"]),tls_dir)
                    refs["mac"]=mac_reference
            except (OSError,ValueError,TypeError,KeyError,RuntimeError,ImportError) as e:
                mac_reference_error=type(e).__name__
                if mac_reference:mac_reference.close();mac_reference=None
            try:
                physical=boot_cfg.get("windowsPlaybackReference",{})
                if physical.get("enabled") is True:
                    from aec_wasapi_reference_parent_lease_candidate import PhysicalEndpointReference
                    physical_reference=PhysicalEndpointReference(physical["endpointUid"],physical["sourceId"])
                    refs.update(physical_reference.refs)
            except (OSError,ValueError,TypeError,KeyError,RuntimeError,ImportError) as e:
                physical_reference_error=type(e).__name__
                if physical_reference:physical_reference.close();physical_reference=None
            # Independent actual post-mix reference per enrolled physical renderer.
            for group_ref in boot_cfg.get("groupRendererReferences",[]):
                if group_ref.get("enabled") is not True:continue
                device_id=group_ref.get("deviceId","invalid-group-device")
                try:
                    if device_id in refs:raise ValueError("duplicate reference identity")
                    from aec_group_renderer_reference_lowlatency_candidate import GroupRendererReference
                    group_reference=GroupRendererReference(device_id,group_ref["outputUid"],group_ref["tokenFile"])
                    group_references[device_id]=group_reference;refs[device_id]=group_reference
                except (OSError,ValueError,TypeError,KeyError,RuntimeError,ImportError) as e:
                    group_reference_errors[device_id]=type(e).__name__
            try:
                from aec_group_coverage_candidate import GroupCoverage
                status_file=Path(__file__).resolve().parents[1]/"work"/"dot-linked-speakers"/"status.json"
                coverage_map=dict(boot_cfg.get("groupCoverageSourceMap",{}))
                if rain.get("enabled") is True and rain.get("stereo") is True:coverage_map["rain-speaker"]=["rain:ch1","rain:ch2"]
                group_coverage=GroupCoverage(status_file,coverage_map)
            except (ValueError,TypeError,ImportError):pass
            try:
                dc=boot_cfg.get("diagnosticCapture",{})
                if dc.get("enabled") is True:
                    from aec_original_diagnostic_capture_bounded_candidate import DiagnosticCapture,ScheduledOnlyReference
                    diagnostic_capture=DiagnosticCapture(dc["fixtureRoot"],refs,Path(__file__).resolve().parents[1]/"work"/"dot-linked-speakers"/"status.json")
                    from aec_path_receipt_rain_native_candidate import PathTimingReceipt
                    path_receipt=PathTimingReceipt(dc["fixtureRoot"],Path(__file__).resolve().parents[1]/"work"/"dot-linked-speakers"/"status.json")
                    from aec_quiet_path_capture_candidate import QuietPathCapture
                    quiet_calibration=QuietPathCapture(dc["fixtureRoot"],refs,Path(__file__).resolve().parents[1]/"work"/"dot-linked-speakers"/"status.json")
                    for group_reference in group_references.values():group_reference.scheduled_sink=diagnostic_capture.scheduled
                    for sr in boot_cfg.get("scheduledOnlyReferences",[]):
                        if sr.get("enabled") is True:scheduled_consumers.append(ScheduledOnlyReference(sr["deviceId"],sr["outputUid"],sr["tokenFile"],diagnostic_capture.scheduled))
            except (ImportError,OSError,RuntimeError,KeyError,ValueError,TypeError):pass
            if len(refs)>1:
                from aec_multireference_intercom_integrated_candidate import MultiAlignedEcho
                multi=MultiAlignedEcho(refs,quiet_calibration)
                if aec:aec.close()
                aec=multi
        except (ImportError, OSError, RuntimeError):
            if reference: reference.close()
            reference = None
    # Optional staged near-end speech gain. OFF unless explicitly enabled in
    # existing owner-local AEC config. Does not change microphone or AEC policy.
    if conversation:
        try:
            gain_cfg=boot_cfg.get("speechConditionedGain",{})
            if gain_cfg.get("enabled") is True:
                from speech_conditioned_agc import SpeechConditionedAGC
                estimator=None
                if gain_cfg.get("measurement","raw")=="band":
                    from spectral_speech_measurement import BandMeasurement
                    estimator=BandMeasurement()
                elif gain_cfg.get("measurement","raw")!="raw":
                    raise ValueError("unsupported speech-level measurement")
                gain=SpeechConditionedAGC(vad=speech,measurement=estimator);speech_gain_enabled=True
                print('speech gain candidate enabled:',gain_cfg.get('measurement','raw'),file=sys.stderr)
        except (NameError,ImportError,OSError,ValueError,RuntimeError) as e:
            # Exact existing gain remains available; never stop mic/AEC.
            print("speech gain candidate unavailable:",type(e).__name__,file=sys.stderr)
    next_threshold_check=0.
    commands = queue.Queue()
    if conversation:
        from housebot_conversation_gate import ConversationGate
        from housebot_echo_vad import residual_dominated
        from housebot_conversation_lookback import ConversationLookback
        from wake_preroll import WakePreRoll
        preroll=WakePreRoll(2000)
        import sys, threading
        gate = ConversationGate(emit)
        external_session=None;lookback=ConversationLookback()
        def read_commands():
            for line in sys.stdin:
                try:
                    value=json.loads(line)
                    if isinstance(value, dict): commands.put(value)
                except (TypeError, ValueError): pass
        threading.Thread(target=read_commands,daemon=True).start()
    else:
        gate = WakeGate(emit)
    frames = queue.Queue(maxsize=96)
    failed = [None]
    def record(data, count, timing, status):
        if status or count != FRAME_SAMPLES:
            failed[0] = "capture_status" if status else "frame_size"
            return
        try:
            wall_ms=time.time()*1000
            adc_end_ms=None
            if path_receipt:
                from aec_path_receipt_rain_native_candidate import adc_frame_end_ms
                adc_end_ms=adc_frame_end_ms(timing,wall_ms,count,SAMPLE_RATE)
            frames.put_nowait((bytes(data), int(wall_ms), adc_end_ms))
        except queue.Full:
            failed[0] = "capture_queue"

    stage = "microphone"
    try:
        # Resolve and validate an input device fresh in each supervisor-spawned
        # process; an HDMI output cannot pass this input-only selection.
        selected_device=args.device if args.device is not None else sd.default.device[0]
        selected_info=sd.query_devices(selected_device,"input")
        if int(selected_info["max_input_channels"])<1:raise RuntimeError("no input channels")
        mic_status.input_device={"index":int(selected_device),"name":selected_info["name"],
                                 "hostApi":sd.query_hostapis(selected_info["hostapi"])["name"]}
        if conversation:
            try:
                from intercom_raw_hook_candidate import IntercomRawHook
                intercom_raw_hook=IntercomRawHook(Path(os.environ.get("LOCALAPPDATA","."))/"OrbitLocal",mic_status.input_device)

            except (ImportError,OSError,ValueError,KeyError,RuntimeError):pass
        heartbeat=CaptureHeartbeat()
        with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=FRAME_SAMPLES,
                               dtype="int16", channels=1, device=selected_device,
                               callback=record):
            emit({"kind": "ready", "phrase": ("Hey Jarvis" if wake_trigger=="hey_jarvis" else "Hey Housebot") if conversation else "Hey Housebot (numeric test)" if shadow else "Hey Jarvis"})
            frame_started_wall=frame_started_cpu=None
            previous_frame_wall_ms=previous_frame_cpu_ms=None
            while True:
                if frame_started_wall is not None:
                    previous_frame_wall_ms=(time.monotonic()-frame_started_wall)*1000
                    previous_frame_cpu_ms=(time.thread_time()-frame_started_cpu)*1000
                    frame_started_wall=frame_started_cpu=None
                stage = "frame_processing"
                if heartbeat.expired():
                    # Cancel only this capture and exit under existing ownership.
                    # The existing supervisor opens a fresh PortAudio instance.
                    stage="microphone"
                    mic_status.fail("capture_timeout")
                    raise RuntimeError("microphone callbacks stopped")
                if conversation:
                    while True:
                        try:
                            prior=gate.session
                            command=commands.get_nowait()
                            if isinstance(command,dict) and command.get("action")=="intercom-session-open":
                                sid=command.get("session")
                                if not gate.session and isinstance(sid,str) and len(sid)==36:
                                    external_session=sid
                                    gate.silence_ms=800;gate.idle_ms=45000;gate.default_pre_frames=10;gate.pre=__import__("collections").deque(maxlen=10)
                                    gate.start(session_id=sid);speech.reset_states();preroll.clear()
                                else:emit({"kind":"housebotEnd","session":sid,"reason":"busy"})
                                continue
                            if isinstance(command,dict) and command.get("action")=="intercom-session-close":
                                if external_session==gate.session==command.get("session"):gate.close("context-ended")
                                continue
                            gate.command(command)
                            if prior and not gate.session: model.reset();speech.reset_states()
                        except queue.Empty: break
                if failed[0]:
                    reason, failed[0] = failed[0], None
                    gate.cancel()

                    mic_status.fail(reason)
                    # An incomplete turn is never sent. Discard queued frames
                    # and immediately re-arm the same explicitly enabled input.
                    while True:
                        try:
                            frames.get_nowait()
                        except queue.Empty:
                            break
                    model.reset()
                    speech.reset_states()
                    if aec: aec.reset_capture()
                    if postgain_tap:postgain_tap.gap()
                    postgain_epoch=str(uuid.uuid4());postgain_sample_end=0;postgain_window_sequence=0;last_archive_frame_end=None
                    if conversation: preroll.clear()
                    continue
                try:
                    pcm, frame_end_ms, adc_end_ms = frames.get(timeout=1)
                except queue.Empty:
                    continue
                heartbeat.observed()
                frame_started_wall=time.monotonic();frame_started_cpu=time.thread_time()
                capture_age_ms=max(0.,time.time()*1000-frame_end_ms);queued_frames=frames.qsize()
                if last_archive_frame_end is not None and not 40<=frame_end_ms-last_archive_frame_end<=120:
                    postgain_epoch=str(uuid.uuid4());postgain_sample_end=0;postgain_window_sequence=0
                    if postgain_tap:postgain_tap.gap()
                last_archive_frame_end=frame_end_ms;postgain_sample_end+=FRAME_SAMPLES
                raw_archive_tick=bool(event_tap and event_tap.offer(pcm, frame_end_ms))
                if raw_archive_tick:postgain_window_sequence+=1
                raw = np.frombuffer(pcm, dtype="<i2")
                cleaned = None
                aec_info = {}
                if aec is not None:
                    try:
                        aec_started_wall=time.monotonic();aec_started_cpu=time.thread_time()
                        candidate, aec_info = aec.process(raw,frame_end_ms) if hasattr(aec,"alignments") else aec.process(raw)
                        aec_info["captureTiming"]={"queueFrames":queued_frames,"captureAgeMs":round(capture_age_ms,1),"aecWallMs":round((time.monotonic()-aec_started_wall)*1000,2),"aecThreadCpuMs":round((time.thread_time()-aec_started_cpu)*1000,2),"previousFrameWallMs":round(previous_frame_wall_ms,2) if previous_frame_wall_ms is not None else None,"previousFrameThreadCpuMs":round(previous_frame_cpu_ms,2) if previous_frame_cpu_ms is not None else None}
                        if "sources" not in aec_info:
                              aec_info["sources"]={"rain":{"referenceStage":aec_info.get("referenceStage"),"mode":aec_info.get("mode")},
                                                   "mac":{"mode":"unavailable" if mac_reference_error else "disabled","referenceFailure":mac_reference_error}}
                              aec_info["referenceCoverage"]="partial" if mac_reference_error or physical_reference_error else "rain-only"
                        if mac_reference_error:
                            aec_info["sources"]["mac"]={"mode":"unavailable","referenceFailure":mac_reference_error}
                            aec_info["referenceCoverage"]="partial"
                        if physical_reference_error:
                            aec_info["sources"]["windowsPlaybackReference"]={"mode":"unavailable","referenceFailure":physical_reference_error}
                            aec_info["referenceCoverage"]="partial"
                        if group_reference_errors:
                            aec_info["sources"].update({k:{"mode":"unavailable","referenceFailure":v} for k,v in group_reference_errors.items()})
                            aec_info["referenceCoverage"]="partial"
                        if group_coverage: group_coverage.update(aec_info)
                        if diagnostic_capture: diagnostic_capture.observe_aec(frame_end_ms,aec_info)
                        if path_receipt:
                            try:path_receipt.observe(frame_end_ms,adc_end_ms,mic_status.input_device,aec_info)
                            except (ValueError,TypeError,KeyError,RuntimeError):pass
                        if aec_info["mode"] in ("cancelled", "silent-reference", "partial-silent-reference"):
                            cleaned = candidate
                        now = time.monotonic()
                        if now >= aec_next:
                            aec_next = now + 1.
                            try:
                                cfg = json.loads(aec_config.read_text(encoding="utf-8-sig"))
                                aec_mode = cfg.get("mode") if cfg.get("mode") in ("shadow", "active") else "shadow"
                                barge_in = cfg.get("bargeIn") is True
                            except (OSError, ValueError, TypeError): aec_mode = "shadow";barge_in=False
                            try:
                                tmp = aec_status.with_suffix(".tmp")
                                tmp.write_text(json.dumps({"at":frame_end_ms,"configuration":aec_mode,**aec_info,"voiceInputEligible":bool(aec_mode=="active" and cleaned is not None and aec_info.get("mode") in ("cancelled","silent-reference") and aec_info.get("referenceCoverage") in ("complete","rain-only") and not aec_info.get("unavailableSources") and not aec_info.get("missingPhysicalGroupRenderers")),"voiceInputSource":"pink-only"}),encoding="utf-8")
                                os.replace(tmp,aec_status)
                            except OSError: pass
                    except Exception:
                        cleaned = None
                        aec.reset_capture()
                if clean_tap is not None:
                    processed=cleaned is not None and aec_mode=="active"
                    quality={"mode":aec_info.get("mode","unverified") if processed else "passthrough",
                             "referenceCoverage":aec_info.get("referenceCoverage","unknown"),"processed":processed,
                             "unavailableSources":aec_info.get("unavailableSources",[])}
                    clean_tap.offer((cleaned if processed else raw).tobytes(),frame_end_ms,quality)
                # The owner explicitly requires only verified echo-cancelled pink
                # for EVERY wake model/VAD/decoder frame. Raw capture still serves
                # sensor/accepted call policies above, but never voice inference.
                voice_usable=bool(aec_mode=="active" and cleaned is not None and aec_info.get("mode") in ("cancelled","silent-reference") and aec_info.get("referenceCoverage") in ("complete","rain-only") and not aec_info.get("unavailableSources") and not aec_info.get("missingPhysicalGroupRenderers"))
                # Compute the ordinary Jarvis normalized pink exactly once.
                # Accepted all-known intercom reuses precisely these samples.
                learn_gain=gate.session is None and not (intercom_raw_hook and intercom_raw_hook.active())
                gain_started=time.perf_counter()
                try:data=gain.process(cleaned,learn=learn_gain) if voice_usable else None
                except (OSError,ValueError,RuntimeError) as e:
                    if not speech_gain_enabled:raise
                    # Candidate failure retains exact existing verified pink path.
                    print("speech gain candidate failed; prior gain restored:",type(e).__name__,file=sys.stderr)
                    gain=MicGain();speech_gain_enabled=False
                    data=gain.process(cleaned,learn=learn_gain) if voice_usable else None
                if speech_gain_enabled:
                    mic_status.speech_gain_info={"enabled":True,"input":"pink-only","measurement":gain_cfg.get("measurement","raw"),"frameEndMs":frame_end_ms,"computeMs":round((time.perf_counter()-gain_started)*1000,2),"samples":0 if data is None else len(data),**(gain.last or {} if data is not None else {"mode":"pink-unavailable"})}
                elif hasattr(mic_status,"speech_gain_info"):mic_status.speech_gain_info={"enabled":False,"reason":"fallback"}
                if postgain_tap is not None:
                    if data is None or not voice_usable:postgain_tap.gap()
                    else:
                        gain_info=(gain.last or {}) if speech_gain_enabled else {};level_db=20*math.log10(max(1e-12,float(gain.gain)))
                        postgain_tap.offer(data.tobytes(),frame_end_ms,{"mode":aec_info.get("mode"),"referenceCoverage":aec_info.get("referenceCoverage"),"processed":True,"voiceInputEligible":True,"unavailableSources":aec_info.get("unavailableSources",[]),"captureEpoch":postgain_epoch,"captureSampleEnd":postgain_sample_end,"captureWindowSequence":postgain_window_sequence,"gainStartDb":gain_info.get("gainStartDb",level_db),"gainEndDb":gain_info.get("gainEndDb",level_db),"gainMode":gain_info.get("mode","mic-gain")},emit=raw_archive_tick)
                if intercom_raw_hook is not None:
                    try:intercom_raw_hook.offer(raw,frame_end_ms,adc_end_ms,aec,pink=cleaned if voice_usable else None,pink_gained=data,pink_quality=aec_info,gain_state=gain)
                    except (OSError,ValueError,RuntimeError,TypeError):
                        intercom_raw_hook.close();intercom_raw_hook=None
                if speech_gain_enabled and not voice_usable and not was_pink_unavailable:gain.reset()
                was_pink_unavailable=reset_on_pink_loss(voice_usable,was_pink_unavailable,model.reset,speech.reset_states)
                if not voice_usable:
                    if conversation:
                        contextual=bool(external_session and gate.session==external_session)
                        if pause_marker.exists() and gate.session and not contextual:gate.close("owner-stop")
                        lookback.bind(gate.session);lookback.pre.clear()
                        if gate.phase=="listening":gate.capture_continuous=False
                        gate.pre.clear();preroll.clear()
                    mic_status.update(gain.latest_rms,False)
                    mic_status.publish_levels(raw,frame_end_ms,False,cleaned=cleaned,aec_mode=aec_mode)
                    continue
                detector_data=gain.detector_pcm if speech_gain_enabled else data
                if aec_info.get("referenceStage")=="stream" and aec_info.get("mode")!="silent-reference":detector_data=cleaned
                pcm = data.tobytes()
                context_active=bool(conversation and external_session and gate.session==external_session)
                ordinary_session=bool(conversation and gate.session and not pause_marker.exists())
                ordinary_active=bool(ordinary_session and gate.phase in ("conversation-idle","listening","speaking") and aec_mode=="active")
                if conversation:lookback.bind(gate.session if context_active or ordinary_session else None)
                if context_active or ordinary_active:
                    usable=voice_usable
                    far=[]
                    if usable and aec_info.get("mode")=="cancelled":
                        current_ref=getattr(aec,"intercom_frame",None)
                        if current_ref and current_ref[0]==frame_end_ms:
                            far=[f for key,f in current_ref[1].items() if key in aec_info.get("cancelledSources",[])]
                    dominated=usable and residual_dominated(cleaned,far)
                    speaking=usable and (gain.last["vad"] if speech_gain_enabled else float(speech.predict(data,frame_size=640)))>=.5 and not dominated
                    if gate.phase in ("thinking","speaking"):
                        # Capture only verified pink, while the same ordinary decoder
                        # finishes/assistant speaks. No second capture or archive.
                        if usable and not dominated:lookback.offer(gate.session,pcm,speaking,frame_end_ms)
                    else:
                        lookback.drain(gate)
                        if gate.phase in ("thinking","speaking"):
                            if usable and not dominated:lookback.offer(gate.session,pcm,speaking,frame_end_ms)
                        elif usable:
                            if gate.phase!="conversation-idle" or not dominated:gate.feed(pcm,speaking=speaking,capture_end_ms=frame_end_ms)
                            else:gate.pre.clear()
                        elif gate.phase=="listening" and context_active:gate.close("capture-gap")
                        else:gate.pre.clear()
                    mic_status.update(gain.latest_rms,gate.phase=="listening")
                    mic_status.publish_levels(raw,frame_end_ms,gate.phase=="listening",cleaned=cleaned,aec_mode=aec_mode)
                    continue
                if conversation and external_session and gate.session!=external_session:
                    external_session=None;gate.silence_ms=2000;gate.idle_ms=30000;gate.default_pre_frames=3;gate.pre=__import__("collections").deque(maxlen=3);speech.reset_states();preroll.clear()
                if conversation and pause_marker.exists():
                    if not was_paused:
                        if gate.session: gate.close("owner-stop")
                        model.reset();speech.reset_states();preroll.clear()
                    was_paused = True
                    mic_status.update(gain.latest_rms, False)
                    mic_status.publish_levels(raw, frame_end_ms, False, cleaned=cleaned, aec_mode=aec_mode)
                    continue
                if was_paused:
                    was_paused = False;model.reset();speech.reset_states();preroll.clear()
                busy_wake = conversation and barge_in and aec_mode == "active" and (gate.phase == "thinking" or (gate.phase == "speaking" and cleaned is not None))
                if conversation:
                    if gate.session is None or busy_wake:
                        preroll.push(pcm,frame_end_ms)
                    else:preroll.clear()
                score = None
                raw_score = aligned_vad = None
                if gate.session is None:
                    stage = "wake_inference"
                    predictions = model.predict(detector_data)
                    if conversation:
                        now=time.monotonic()
                        if now>=next_threshold_check:
                            next_threshold_check=now+1.
                            try:
                                args.housebot_threshold=configured_threshold()
                                mic_status.housebot_threshold=args.housebot_threshold
                            except (OSError,ValueError,TypeError): pass
                        score = predictions.get(wake_trigger, 0.)
                        prior_scores=model.prediction_buffer.get(wake_trigger, ())
                        raw_score=float(prior_scores[-1]) if prior_scores else 0.
                        vad_frames=list(model.vad.prediction_buffer)[-7:-4]
                        aligned_vad=float(max(vad_frames,default=0.))
                        if score >= args.housebot_threshold:
                            gate.start(preroll.take());speech.reset_states();model.reset()
                    elif shadow:
                        score = predictions.get("hey_housebot", 0.)
                        shadow.update(score, frame_end_ms)
                        # Intentionally do not call WakeGate in numeric-only test.
                    else:
                        score = predictions.get("hey_jarvis", 0.)
                        gate.feed(pcm, score=score)
                        if gate.session is not None:
                            speech.reset_states()
                else:
                    stage = "voice_inference"
                    if conversation and gate.phase in ("thinking","speaking"):
                        if busy_wake:
                            predictions=model.predict(detector_data)
                            score=predictions.get(wake_trigger,0.)
                            prior_scores=model.prediction_buffer.get(wake_trigger, ())
                            raw_score=float(prior_scores[-1]) if prior_scores else 0.
                            aligned_vad=float(max(list(model.vad.prediction_buffer)[-7:-4],default=0.))
                            if score>=args.housebot_threshold and gate.interrupt(preroll.take()):
                                model.reset();speech.reset_states()
                        else:model.reset()
                    else:
                        gate.feed(pcm, speaking=(gain.last["vad"] if speech_gain_enabled else float(speech.predict(data, frame_size=640))) >= .5,**({"capture_end_ms":frame_end_ms} if conversation else {}))
                    if gate.session is None:
                        model.reset()
                recording = gate.phase == "listening" if conversation else gate.session is not None
                mic_status.update(gain.latest_rms, recording, score, raw_score, aligned_vad)
                mic_status.publish_levels(raw, frame_end_ms, recording, score, raw_score, aligned_vad, cleaned, aec_mode)
    except KeyboardInterrupt:
        gate.cancel()
        mic_status.update(0., False)
    except Exception:
        gate.cancel()
        if mic_status.failure!="capture_timeout" or stage!="microphone":mic_status.fail(stage)
        emit({"kind": "error", "reason": stage})
        raise
    finally:
        if reference: reference.close()
        if mac_reference: mac_reference.close()
        if physical_reference: physical_reference.close()
        for consumer in scheduled_consumers:consumer.close()
        if intercom_raw_hook:intercom_raw_hook.close()
        if diagnostic_capture:diagnostic_capture.close()
        for group_reference in group_references.values():group_reference.close()
        if aec: aec.close()
        if postgain_tap: postgain_tap.close()
        if clean_tap: clean_tap.close()
        if event_tap: event_tap.close()


if __name__ == "__main__":
    main()
