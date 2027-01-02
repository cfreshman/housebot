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
        self.capture_diagnostics=None;self.tap_diagnostics=[]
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
            if hasattr(self,"active_input"):body["activeInput"]=self.active_input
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
            if hasattr(self,"dictation_buffer_info"):body["dictationBuffer"]=self.dictation_buffer_info
            if hasattr(self,"active_input"):body["activeInput"]=self.active_input
            if hasattr(self,"failure_details"):body["failureDetails"]=self.failure_details
            if self.housebot_threshold is not None:
                body.update(wakeTrigger=self.wake_trigger,housebotThreshold=self.housebot_threshold,housebotPeak30s=round(peak[1],4),housebotPeakAt=peak[0],housebotRawPeak30s=round(raw_peak[1],4),housebotRawPeakAt=raw_peak[0],housebotVADAtRawPeak=round(raw_peak[2],4))
            if self.capture_diagnostics is not None:body["captureDiagnostics"]=self.capture_diagnostics.snapshot()
            if self.tap_diagnostics:body["archiveTapDiagnostics"]=[tap.telemetry() for tap in self.tap_diagnostics]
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
    # AGC needs its own detector before output gain. The conversational VAD
    # must instead see the final, verified post-gain PCM that the decoder receives.
    interval_vad = VAD(n_threads=1)
    def reset_speech_states():
        speech.reset_states();interval_vad.reset_states()
    gain = MicGain()
    speech_gain_enabled = False
    event_tap = clean_tap = postgain_tap = frame_acquisition = None
    postgain_epoch=str(uuid.uuid4());postgain_sample_end=0;postgain_window_sequence=0;last_archive_frame_end=None
    intercom_raw_hook = None;remote_runtime=None
    try:
        from housebot_audio_event_tap_quality_candidate import AudioEventTap,frame_acquisition
        event_tap = AudioEventTap(acquisition=True)
        if conversation:
            clean_tap = AudioEventTap('pc-mic-echo-cancelled',acquisition=True)
            postgain_tap = AudioEventTap('pc-mic-postgain',acquisition=True)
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
    aec_exception_count=0; aec_last_exception=None
    pause_marker = aec_config.parent / "station-paused"
    was_paused = False
    was_pink_unavailable = False
    residual_evidence=None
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
                # Existing per-source typed clock enrollment, independently of
                # optional buffered dictation; no device-specific rate constants.
                rate_cfg=boot_cfg.get("bufferedDictation",{})
                domains={k:tuple(v) for k,v in rate_cfg.get("clockDomains",{}).items() if k in refs and isinstance(v,list) and len(v)==3}
                if domains and isinstance(rate_cfg.get("boxClockPeer"),str):
                    try:multi.configure_reference_rate(aec_config.parents[1]/"dot-linked-speakers"/"status.json",domains,rate_cfg["boxClockPeer"])
                    except (ImportError,OSError,ValueError,RuntimeError,TypeError):pass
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
        from housebot_conversation_gate import ConversationGate,CONVERSATION_PREROLL_FRAMES,SHORT_REPLY_SILENCE_MS
        from housebot_echo_vad import residual_dominated
        from housebot_conversation_lookback import ConversationLookback
        from wake_preroll import WakePreRoll
        preroll=WakePreRoll(2000)
        import sys, threading
        gate = ConversationGate(emit)
        external_session=None;lookback=ConversationLookback()
        from causal_residual_evidence import CausalResidualEvidence
        residual_evidence=CausalResidualEvidence()
        def read_commands():
            for line in sys.stdin:
                try:
                    value=json.loads(line)
                    if isinstance(value, dict): commands.put(value)
                except (TypeError, ValueError): pass
        threading.Thread(target=read_commands,daemon=True).start()
    else:
        gate = WakeGate(emit)
    if conversation and locals().get("boot_cfg",{}).get("preferredMic",{}).get("enabled") is True:
        from selected_capture_event_mux import CaptureEventMux,REMOTE
        frames=CaptureEventMux(96)
    else:frames=queue.Queue(maxsize=96);REMOTE=object()
    failed = [None]
    try:
        from housebot_audio_event_tap_quality_candidate import WindowDiagnostics
        capture_diagnostics=WindowDiagnostics()
    except (ImportError,OSError,RuntimeError):capture_diagnostics=None
    mic_status.capture_diagnostics=capture_diagnostics
    mic_status.tap_diagnostics=[tap for tap in (event_tap,clean_tap,postgain_tap) if tap is not None]
    prior_callback=[None]
    try:
        from shared_sample_clock_evidence import PortAudioClockCapture,CaptureClockEvidence
        clock_capture=PortAudioClockCapture(SAMPLE_RATE);clock_evidence=CaptureClockEvidence(SAMPLE_RATE)
    except (ImportError,OSError,RuntimeError):clock_capture=clock_evidence=None
    def record(data, count, timing, status):
        qpc_entry_ns=time.perf_counter_ns();arrival_utc_ns=time.time_ns()
        if status or count != FRAME_SAMPLES:
            if clock_capture is not None:clock_capture.invalidate()
            failed[0] = "capture_status" if status else "frame_size"
            if capture_diagnostics:capture_diagnostics.mark(failed[0],int(time.time()*1000),frames=int(count))
            return
        try:
            wall_ms=time.time()*1000
            if prior_callback[0] is not None and not 40<=wall_ms-prior_callback[0]<=120:
                if capture_diagnostics:capture_diagnostics.mark("callback-wall-discontinuity",int(wall_ms),previousFrameEndMs=int(prior_callback[0]),deltaMs=round(wall_ms-prior_callback[0]))
            prior_callback[0]=wall_ms
            adc_end_ms=None
            if path_receipt:
                from aec_path_receipt_rain_native_candidate import adc_frame_end_ms
                adc_end_ms=adc_frame_end_ms(timing,wall_ms,count,SAMPLE_RATE)
            frames.put_nowait((bytes(data), int(wall_ms), adc_end_ms, clock_capture.offer(count,timing,qpc_entry_ns,arrival_utc_ns) if clock_capture is not None else None))
        except queue.Full:
            if clock_capture is not None:clock_capture.invalidate()
            failed[0] = "capture_queue"
            if capture_diagnostics:capture_diagnostics.mark("capture-queue-full",int(time.time()*1000),depth=frames.qsize())

    native_capture=None
    def record_native(frame,wall_ms,adc_end_ms):
        # Same fixed wake queue; exact native ADC time when valid, existing
        # callback receipt otherwise. Invalid clock never deletes real PCM.
        if len(frame.pcm)!=FRAME_BYTES:
            failed[0]="frame_size"
            if capture_diagnostics:capture_diagnostics.mark("frame_size",int(wall_ms),frames=len(frame.pcm)//2)
            return
        frame_ms=int(adc_end_ms) if frame.anchor.valid and adc_end_ms is not None else int(wall_ms)
        try:frames.put_nowait((frame.pcm,frame_ms,adc_end_ms,frame.anchor))
        except queue.Full:
            failed[0]="capture_queue"
            if capture_diagnostics:capture_diagnostics.mark("capture-queue-full",int(wall_ms),depth=frames.qsize())
    def native_gap(gap):
        if not gap.pcmContinuous:failed[0]="capture_status"
        if capture_diagnostics:capture_diagnostics.mark("native-clock-flag-contiguous" if gap.pcmContinuous else "native-data-discontinuity",int(time.time()*1000),discardedFrames=gap.discardedNativeFrames,nativeEpoch=gap.epoch,reason=gap.reason,flags=gap.flags,expectedPosition=gap.expectedPosition,packetPosition=gap.packetPosition,missingNativeFrames=gap.missingNativeFrames,nativeTimestampDeltaNs=gap.nativeTimestampDeltaNs)
    def native_error(reason):
        failed[0]="capture_status"
        if capture_diagnostics:capture_diagnostics.mark("native-capture-error",int(time.time()*1000),reason=reason)
    stage = "microphone"
    try:
        # Resolve and validate an input device fresh in each supervisor-spawned
        # process; an HDMI output cannot pass this input-only selection.
        try:native_cfg=json.loads(aec_config.read_text(encoding="utf-8-sig")).get("nativeMicCapture",{})
        except (OSError,ValueError,AttributeError,TypeError):native_cfg={}
        if native_cfg.get("enabled") is True:
            # Explicit exact-device enrollment; never silently select the
            # WASAPI default or open PortAudio simultaneously.
            if args.device is not None and args.device!=native_cfg.get("legacyDeviceIndex"):raise ValueError("native mic conflicts with explicitly selected input")
            from native_microphone_capture import NativeMicCapture
            native_capture=NativeMicCapture(native_cfg["endpointUid"],native_cfg["helperExe"],native_cfg["nativeRate"],native_cfg["exeSha256"],native_cfg["dllSha256"],record_native,native_gap,native_error)
            native_capture.describe()
            mic_status.input_device={"index":native_cfg.get("reportedWasapiIndex",-1),"name":native_cfg["name"],"hostApi":"Windows WASAPI native","endpointUid":native_cfg["endpointUid"]}
        else:
            selected_device=args.device if args.device is not None else sd.default.device[0]
            selected_info=sd.query_devices(selected_device,"input")
            if int(selected_info["max_input_channels"])<1:raise RuntimeError("no input channels")
            mic_status.input_device={"index":int(selected_device),"name":selected_info["name"],
                                     "hostApi":sd.query_hostapis(selected_info["hostapi"])["name"]}
        if conversation:
            try:
                preferred_cfg=locals().get("boot_cfg",{}).get("preferredMic",{})
                if preferred_cfg.get("enabled") is True and speech_gain_enabled and aec is not None:
                    from owner_selected_runtime_candidate import OwnerSelectedRuntime
                    hub=Path(__file__).resolve().parents[1]/"work"/"dot-linked-speakers"/"status.json"
                    remote_runtime=OwnerSelectedRuntime(preferred_cfg,refs,locals().get("coverage_map",{}),hub,pc_source="pc-mic",errors=tuple(group_reference_errors)+tuple(v for v in (mac_reference_error,physical_reference_error) if v),notify=frames.notify_remote)
                    from intercom_raw_hook_selected_candidate import IntercomRawHook
                else:
                    from intercom_raw_hook_candidate import IntercomRawHook
                intercom_raw_hook=IntercomRawHook(Path(os.environ.get("LOCALAPPDATA","."))/"OrbitLocal",mic_status.input_device)

            except (ImportError,OSError,ValueError,KeyError,RuntimeError):
                if remote_runtime is not None:remote_runtime.close();remote_runtime=None
        heartbeat=CaptureHeartbeat()
        stream=native_capture if native_capture is not None else sd.RawInputStream(samplerate=SAMPLE_RATE,blocksize=FRAME_SAMPLES,dtype="int16",channels=1,device=selected_device,callback=record)
        delayed_dictation=None;DelayedVoiceFrame=None;was_live_pink_unavailable=False;buffered_shadow=True
        if native_capture is not None and conversation and aec is not None and speech_gain_enabled and remote_runtime is None:
            try:
                buffered_cfg=boot_cfg.get("bufferedDictation",{})
                if buffered_cfg.get("enabled") is True:
                    buffered_shadow=buffered_cfg.get("mode")!="active"
                    from delayed_verified_speex_runtime import DelayedVerifiedSpeex,VoiceDelayMux,VoiceFrame
                    native_refs={k:a.ref for k,a in aec.alignments.items()}
                    domains={k:tuple(v) for k,v in buffered_cfg["clockDomains"].items() if k in native_refs and isinstance(v,list) and len(v)==3}
                    delayed_dictation=VoiceDelayMux(DelayedVerifiedSpeex(native_refs,aec_config.parents[1]/"dot-linked-speakers"/"status.json",domains,box_clock_peer=buffered_cfg["boxClockPeer"]))
                    DelayedVoiceFrame=VoiceFrame
            except (ImportError,OSError,ValueError,KeyError,RuntimeError,TypeError):delayed_dictation=None
        with stream:
            emit({"kind": "ready", "phrase": ("Hey Jarvis" if wake_trigger=="hey_jarvis" else "Hey Housebot") if conversation else "Hey Housebot (numeric test)" if shadow else "Hey Jarvis"})
            frame_started_wall=frame_started_cpu=None
            previous_frame_wall_ms=previous_frame_cpu_ms=None
            while True:
                if frame_started_wall is not None:
                    previous_frame_wall_ms=(time.monotonic()-frame_started_wall)*1000
                    previous_frame_cpu_ms=(time.thread_time()-frame_started_cpu)*1000
                    frame_started_wall=frame_started_cpu=None
                stage = "frame_processing"
                if heartbeat.expired() and not (remote_runtime is not None and remote_runtime.route.waiting_for_remote()):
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
                                    gate.silence_ms=SHORT_REPLY_SILENCE_MS;gate.idle_ms=45000;gate.default_pre_frames=CONVERSATION_PREROLL_FRAMES;gate.pre=__import__("collections").deque(maxlen=CONVERSATION_PREROLL_FRAMES)
                                    gate.start(session_id=sid);reset_speech_states();preroll.clear()
                                else:emit({"kind":"housebotEnd","session":sid,"reason":"busy"})
                                continue
                            if isinstance(command,dict) and command.get("action")=="intercom-session-close":
                                if external_session==gate.session==command.get("session"):gate.close("context-ended")
                                continue
                            gate.command(command)
                            if prior and not gate.session: model.reset();reset_speech_states()
                        except queue.Empty: break
                if failed[0]:
                    reason, failed[0] = failed[0], None
                    keep_remote=remote_runtime is not None and remote_runtime.route.waiting_for_remote()
                    if not keep_remote:
                        gate.cancel()
                        mic_status.fail(reason)
                    # An incomplete turn is never sent. Discard queued frames
                    # and immediately re-arm the same explicitly enabled input.
                    discarded=0;first_discarded=None;last_discarded=None
                    while True:
                        try:
                            _,discarded_at,_,_=frames.get_nowait()
                            discarded+=1
                            if first_discarded is None:first_discarded=discarded_at
                            last_discarded=discarded_at
                        except queue.Empty:
                            break
                    if capture_diagnostics:capture_diagnostics.mark("capture-flush",last_discarded,firstFrameEndMs=first_discarded,discardedFrames=discarded,reason=reason)
                    if not keep_remote:
                        model.reset()
                        reset_speech_states()
                        if residual_evidence is not None:residual_evidence.reset()
                    if aec: aec.reset_capture()
                    if clock_evidence is not None:clock_evidence.reset()
                    for tap in (event_tap,clean_tap,postgain_tap):
                        if tap:tap.gap("capture-discontinuity")
                    postgain_epoch=str(uuid.uuid4());postgain_sample_end=0;postgain_window_sequence=0;last_archive_frame_end=None
                    if conversation and not keep_remote: preroll.clear()
                    continue
                try:
                    event=frames.get(timeout=.08 if remote_runtime is not None else 1)
                except queue.Empty:
                    continue
                is_remote=event is REMOTE
                selected_remote=None;selected_reference=None;choice=None;remote_end=None
                if is_remote:
                    if remote_runtime is None:continue
                    choice,remote_end=remote_runtime.choose(boundary=aec_mode=="active" and gate.session is None and not (intercom_raw_hook and intercom_raw_hook.active()))
                    selected_remote=choice.block
                    raw_archive_tick=False;native_acquisition=None
                else:
                    pcm,frame_end_ms,adc_end_ms,capture_clock_anchor=event
                    heartbeat.observed()
                    frame_started_wall=time.monotonic();frame_started_cpu=time.thread_time()
                    capture_age_ms=max(0.,time.time()*1000-frame_end_ms);queued_frames=frames.qsize()
                    if last_archive_frame_end is not None and not 40<=frame_end_ms-last_archive_frame_end<=120:
                        postgain_epoch=str(uuid.uuid4());postgain_sample_end=0;postgain_window_sequence=0
                        for tap in (event_tap,clean_tap,postgain_tap):
                            if tap:tap.gap("capture-timestamp-discontinuity")
                    last_archive_frame_end=frame_end_ms;postgain_sample_end+=FRAME_SAMPLES
                    native_acquisition=frame_acquisition(capture_clock_anchor,pcm) if callable(frame_acquisition) else None
                    raw_archive_tick=bool(event_tap and event_tap.offer(pcm,frame_end_ms,acquisition=native_acquisition))
                    if raw_archive_tick:postgain_window_sequence+=1
                    raw = np.frombuffer(pcm, dtype="<i2")
                    cleaned = None
                    aec_info = {}
                    if aec is not None:
                        try:
                            aec_started_wall=time.monotonic();aec_started_cpu=time.thread_time()
                            if hasattr(aec,"set_reference_rate_capture"):
                                rate_capture={}
                                if native_capture is not None:
                                    try:
                                        z=native_capture.status(capture_clock_anchor)
                                        rate_capture={**z["captureClock"],"basis":"native WASAPI device position/QPC","processedAnchor":z["processedAnchor"]}
                                    except (ValueError,RuntimeError,AttributeError,KeyError,TypeError):pass
                                aec.set_reference_rate_capture(rate_capture)
                            if getattr(aec,"idle_wait_supported",False):
                                # Raw archive already received this capture. No
                                # additional wait while accepted intercom or a
                                # remote voice source is active.
                                def dictation_idle_wait():
                                    return aec_mode=="active" and not (intercom_raw_hook and intercom_raw_hook.active()) and (remote_runtime is None or (remote_runtime.route.active==remote_runtime.route.pc and not remote_runtime.route.waiting_for_remote()))
                                candidate,aec_info=aec.process(raw,frame_end_ms,await_idle=dictation_idle_wait)
                            else:candidate, aec_info = aec.process(raw,frame_end_ms) if hasattr(aec,"alignments") else aec.process(raw)
                            if native_acquisition is not None:aec_info["captureObservation"]=native_acquisition["observation"]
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
                            if clock_evidence is not None and native_capture is None:
                                try:
                                    counts=[s.get("micSampleCount") for s in aec_info.get("sources",{}).values() if type(s.get("micSampleCount")) is int]
                                    clock_evidence.offer(capture_clock_anchor,counts[0] if counts and len(set(counts))==1 else None)
                                except Exception:clock_evidence.reset()  # numeric diagnostic only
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
                                if native_capture is not None:
                                    try:
                                        z=native_capture.status(capture_clock_anchor)
                                        aec_info["nativeMicCapture"]=z
                                        aec_info["captureClock"]={**z["captureClock"],"basis":"native WASAPI device position/QPC","processedAnchor":z["processedAnchor"]}
                                    except Exception as e:aec_info["captureClock"]={"state":"unavailable","diagnosticError":type(e).__name__}
                                elif clock_evidence is not None:
                                    try:aec_info["captureClock"]=clock_evidence.status()
                                    except Exception as e:aec_info["captureClock"]={"state":"unavailable","diagnosticError":type(e).__name__}
                                try:
                                    tmp = aec_status.with_suffix(".tmp")
                                    tmp.write_text(json.dumps({"at":frame_end_ms,"configuration":aec_mode,**aec_info,"aecExceptionCount":aec_exception_count,"lastAecException":aec_last_exception,"voiceInputEligible":bool(aec_mode=="active" and cleaned is not None and aec_info.get("mode") in ("cancelled","silent-reference") and aec_info.get("referenceCoverage") in ("complete","rain-only") and not aec_info.get("unavailableSources") and not aec_info.get("missingPhysicalGroupRenderers")),"voiceInputSource":"pink-only"}),encoding="utf-8")
                                    os.replace(tmp,aec_status)
                                except OSError: pass
                        except Exception as e:
                            aec_exception_count+=1
                            site=e.__traceback__
                            while site is not None and site.tb_next is not None:site=site.tb_next
                            aec_last_exception={"type":type(e).__name__,"file":Path(site.tb_frame.f_code.co_filename).name if site is not None else None,"function":site.tb_frame.f_code.co_name if site is not None else None,"line":site.tb_lineno if site is not None else None,"atMs":frame_end_ms}
                            cleaned = None
                            aec.reset_capture()
                    if clean_tap is not None:
                        processed=cleaned is not None and aec_mode=="active"
                        quality={"mode":aec_info.get("mode","unverified") if processed else "passthrough",
                                 "referenceCoverage":aec_info.get("referenceCoverage","unknown"),"processed":processed,
                                 "unavailableSources":aec_info.get("unavailableSources",[])}
                        clean_tap.offer((cleaned if processed else raw).tobytes(),frame_end_ms,quality,acquisition=native_acquisition)
                    # The owner explicitly requires only verified echo-cancelled pink
                    # for EVERY wake model/VAD/decoder frame. Raw capture still serves
                    # sensor/accepted call policies above, but never voice inference.
                    voice_usable=bool(aec_mode=="active" and cleaned is not None and aec_info.get("mode") in ("cancelled","silent-reference") and aec_info.get("referenceCoverage") in ("complete","rain-only") and not aec_info.get("unavailableSources") and not aec_info.get("missingPhysicalGroupRenderers"))
                    # Remote voice is independently scheduled. Native frames
                    # continue only the PC archive while remote selection is fresh.
                    if remote_runtime is not None and remote_runtime.route.waiting_for_remote():
                        if postgain_tap:postgain_tap.gap("different-selected-source",last_archive_frame_end)
                        continue
                    if remote_runtime is not None and remote_runtime.route.active!=remote_runtime.route.pc:
                        choice,remote_end=remote_runtime.choose(boundary=False)
                        selected_remote=choice.block
                # Exact shared selected voice path; no wait for native PC tick.
                if choice is not None:
                    if choice.transition!="none":
                        model.reset();reset_speech_states();residual_evidence.reset()
                        if speech_gain_enabled:gain.reset()
                        else:gain=MicGain()
                        if gate.phase=="listening":gate.capture_continuous=False
                        gate.pre.clear();preroll.clear();lookback.pre.clear()
                    if selected_remote is not None:
                        raw=np.frombuffer(selected_remote.raw,dtype="<i2")
                        cleaned=np.frombuffer(selected_remote.pink,dtype="<i2")
                        frame_end_ms=remote_end;adc_end_ms=None
                        aec_info=selected_remote.quality
                        voice_usable=aec_mode=="active"
                        selected_reference=(frame_end_ms,{k:np.frombuffer(v,dtype="<i2") for k,v in selected_remote.aligned_refs.items()},selected_remote.alignment_sources)
                        mic_status.active_input={"id":selected_remote.source,"name":remote_runtime.label,"sourceEpoch":selected_remote.source_epoch,"rtcEpoch":selected_remote.rtc_epoch,"captureGeneration":selected_remote.generation,"selectionGeneration":remote_runtime.generation,"clockBasis":selected_remote.quality.get("clockBasis","rtc-decoded-receiver"),"transport":selected_remote.quality.get("transport"),"nativeAdcVerified":False,"sourceBreak":choice.transition!="none"}
                    else:
                        mic_status.active_input={"id":"pc-mic","name":mic_status.input_device["name"],"selectionGeneration":remote_runtime.generation,"clockBasis":"native-adc","sourceBreak":choice.transition!="none"}
                    if intercom_raw_hook is not None and hasattr(intercom_raw_hook,"select_source"):
                        intercom_raw_hook.select_source(selected_remote,remote_runtime.label,choice.transition)
                if is_remote and selected_remote is None:continue
                # Compute the ordinary Jarvis normalized pink exactly once.
                # Accepted all-known intercom reuses precisely these samples.
                learn_gain=gate.session is None and not (intercom_raw_hook and intercom_raw_hook.active())
                gain_started=time.perf_counter()
                echo_evidence={"farActive":False,"legacyFarActive":False}
                if residual_evidence is not None:
                    try:
                        playback=residual_evidence.observe_playback(aec_info.get("sources",{}),frame_end_ms)
                        if voice_usable and aec_info.get("mode")=="cancelled":
                            current_ref=selected_reference if selected_remote is not None else getattr(aec,"intercom_frame",None)
                            if current_ref and current_ref[0]==frame_end_ms:
                                aligned_far_frames={k:f for k,f in current_ref[1].items() if k in aec_info.get("cancelledSources",[])}
                                echo_evidence=residual_evidence.offer(cleaned,aligned_far_frames,current_ref[2],frame_end_ms)
                                echo_evidence["legacyFarActive"]=bool(any(np.any(f) for f in aligned_far_frames.values()) or echo_evidence.get("correlation",0)>0.1)
                            else:
                                residual_evidence.history.clear();echo_evidence={"legacyFarActive":True}
                        else:
                            # A partial/quiet frame does not erase actual same-generation playback
                            # history. No unknown reference or raw PCM is used for voice.
                            residual_evidence.history.clear()
                        if voice_usable:echo_evidence=residual_evidence.condition_gain(echo_evidence,playback)
                    except (ValueError,TypeError,ArithmeticError,AttributeError):
                        residual_evidence.history.clear()
                        echo_evidence={"farActive":True,"playbackRecent":True,"legacyFarActive":bool(aec_info.get("mode")=="cancelled")}
                try:data=(gain.process(cleaned,learn=learn_gain,voice_evidence=echo_evidence) if speech_gain_enabled else gain.process(cleaned,learn=learn_gain)) if voice_usable else None
                except (OSError,ValueError,RuntimeError) as e:
                    if not speech_gain_enabled:raise
                    # Candidate failure retains exact existing verified pink path.
                    print("speech gain candidate failed; prior gain restored:",type(e).__name__,file=sys.stderr)
                    gain=MicGain();speech_gain_enabled=False
                    data=gain.process(cleaned,learn=learn_gain) if voice_usable else None
                if diagnostic_capture and selected_remote is None:
                    try:diagnostic_capture.observe_shadow(frame_end_ms,raw,data,getattr(aec,"intercom_frame",None),aec_info)
                    except Exception:pass
                if speech_gain_enabled:
                    mic_status.speech_gain_info={"enabled":True,"input":"pink-only","measurement":gain_cfg.get("measurement","raw"),"frameEndMs":frame_end_ms,"computeMs":round((time.perf_counter()-gain_started)*1000,2),"samples":0 if data is None else len(data),**(gain.last or {} if data is not None else {"mode":"pink-unavailable"})}
                elif hasattr(mic_status,"speech_gain_info"):mic_status.speech_gain_info={"enabled":False,"reason":"fallback"}
                if postgain_tap is not None and not is_remote:
                    if selected_remote is not None:postgain_tap.gap("different-selected-source",last_archive_frame_end)
                    elif data is None or not voice_usable:postgain_tap.gap("tap-pink-unavailable",frame_end_ms)
                    else:
                        gain_info=(gain.last or {}) if speech_gain_enabled else {};level_db=20*math.log10(max(1e-12,float(gain.gain)))
                        postgain_tap.offer(data.tobytes(),frame_end_ms,{"mode":aec_info.get("mode"),"referenceCoverage":aec_info.get("referenceCoverage"),"processed":True,"voiceInputEligible":True,"unavailableSources":aec_info.get("unavailableSources",[]),"captureEpoch":postgain_epoch,"captureSampleEnd":postgain_sample_end,"captureWindowSequence":postgain_window_sequence,"gainStartDb":gain_info.get("gainStartDb",level_db),"gainEndDb":gain_info.get("gainEndDb",level_db),"gainMode":gain_info.get("mode","mic-gain")},emit=raw_archive_tick,acquisition=native_acquisition)
                if intercom_raw_hook is not None:
                    try:intercom_raw_hook.offer(raw,frame_end_ms,adc_end_ms,aec,pink=cleaned if voice_usable else None,pink_gained=data,pink_quality=aec_info,gain_state=gain)
                    except (OSError,ValueError,RuntimeError,TypeError):
                        intercom_raw_hook.close();intercom_raw_hook=None
                # Intercom has already received its exact immediate samples above.
                # The optional slower branch feeds only the ordinary wake/dictation
                # consumer. Separate live gain loss from delayed consumer loss.
                if speech_gain_enabled and not voice_usable and not was_live_pink_unavailable:gain.reset()
                was_live_pink_unavailable=not voice_usable
                voice_gain_info=dict(gain.last or {}) if speech_gain_enabled and data is not None else {}
                voice_detector=(gain.detector_pcm if speech_gain_enabled else data) if voice_usable else None
                if voice_usable and aec_info.get("referenceStage")=="stream" and aec_info.get("mode")!="silent-reference":voice_detector=cleaned
                voice_context=(external_session if conversation and external_session and gate.session==external_session else None,aec_mode,bool(conversation and pause_marker.exists()))
                delayed_frames=None
                if delayed_dictation is not None:
                    f=None
                    try:
                        try:
                            z=native_capture.status(capture_clock_anchor)
                            aec_info={**aec_info,"captureClock":{**z["captureClock"],"basis":"native WASAPI device position/QPC","processedAnchor":z["processedAnchor"]}}
                        except (AttributeError,TypeError,ValueError,KeyError,RuntimeError):
                            # A missing anchor is a per-frame exact baseline fallback,
                            # not a reason to disable future qualified buffered frames.
                            aec_info={**aec_info,"captureClock":{"state":"unavailable"}}
                        a=capture_clock_anchor
                        starts={q["micSampleCount"]-FRAME_SAMPLES for q in aec_info.get("sources",{}).values() if type(q.get("micSampleCount")) is int}
                        cstart=next(iter(starts)) if len(starts)==1 else getattr(a,"outputSampleStart",0)
                        captured=time.perf_counter_ns()/1e6-max(0,time.time()*1000-frame_end_ms)
                        f=DelayedVoiceFrame(frame_end_ms,raw.copy(),cleaned.copy() if voice_usable else None,data.copy() if voice_usable else None,voice_detector.copy() if voice_usable else None,voice_gain_info,aec_info,voice_context,getattr(a,"epoch",-1),cstart,captured,speech_gain_enabled,learn_gain=learn_gain)
                        if delayed_dictation.worker.failure is not None:raise RuntimeError("buffered dictation worker unavailable")
                        delayed_frames=delayed_dictation.step(f)
                    except (AttributeError,TypeError,ValueError,KeyError,RuntimeError,ArithmeticError):
                        # Preserve the prior exact gained PCM when timing evidence
                        # is temporarily unavailable; do not silently use raw PCM.
                        if f is None:f=DelayedVoiceFrame(frame_end_ms,raw.copy(),cleaned if voice_usable else None,data if voice_usable else None,voice_detector if voice_usable else None,voice_gain_info,aec_info,voice_context,-1,0,time.perf_counter_ns()/1e6,speech_gain_enabled,learn_gain=learn_gain)
                        delayed_frames=delayed_dictation.fallback_all(f)
                        delayed_dictation.close();delayed_dictation=None
                        mic_status.dictation_buffer_info={"enabled":False,"reason":"candidate-failed-exact-baseline-restored"}
                    if delayed_dictation is not None:mic_status.dictation_buffer_info={"enabled":True,"mode":"shadow" if buffered_shadow else "active",**delayed_dictation.status()}
                    if buffered_shadow:delayed_frames=None
                if delayed_frames is None:delayed_frames=[None]
                if not delayed_frames:
                    mic_status.update(gain.latest_rms,gate.phase=="listening" if conversation else gate.session is not None)
                    mic_status.publish_levels(raw,frame_end_ms,gate.phase=="listening" if conversation else gate.session is not None,cleaned=cleaned,aec_mode=aec_mode)
                    continue
                for delayed_frame in delayed_frames:
                    frame_speech_gain_enabled=speech_gain_enabled
                    if delayed_frame is not None:
                        current_context=(external_session if conversation and external_session and gate.session==external_session else None,aec_mode,bool(conversation and pause_marker.exists()))
                        if delayed_frame.context!=current_context:continue
                        raw=delayed_frame.raw;frame_end_ms=delayed_frame.wall;cleaned=delayed_frame.clean;data=delayed_frame.data;voice_usable=data is not None
                        voice_gain_info=delayed_frame.gain_info;voice_detector=delayed_frame.detector;aec_info=delayed_frame.aec_info;frame_speech_gain_enabled=delayed_frame.speech_gain_enabled
                        if frame_speech_gain_enabled:mic_status.speech_gain_info={"enabled":True,"input":"pink-only","measurement":gain_cfg.get("measurement","raw"),"frameEndMs":frame_end_ms,"samples":0 if data is None else len(data),"dictationSource":delayed_frame.source,"dictationReason":delayed_frame.reason,**voice_gain_info}
                    was_pink_unavailable=reset_on_pink_loss(voice_usable,was_pink_unavailable,model.reset,reset_speech_states)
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
                    reference_only=bool(frame_speech_gain_enabled and voice_gain_info.get("referenceOnsetSelf"))
                    reference_onset_unconfirmed=bool(frame_speech_gain_enabled and voice_gain_info.get("referenceOnsetUnconfirmed"))
                    detector_data=voice_detector if voice_detector is not None else data
                    # One canonical PCM frame for speech intervals and transcription.
                    # Do not reuse the AGC VAD (which receives independently normalized PCM).
                    pcm = data.tobytes()
                    interval_score = float(interval_vad.predict(np.frombuffer(pcm,dtype="<i2"),frame_size=640))
                    if frame_speech_gain_enabled:
                        mic_status.speech_gain_info["dictationIntervalVad"]=interval_score
                        mic_status.speech_gain_info["dictationIntervalSource"]="exact-postgain-pink-pcm"
                    context_active=bool(conversation and external_session and gate.session==external_session)
                    ordinary_session=bool(conversation and gate.session and not pause_marker.exists())
                    ordinary_active=bool(ordinary_session and gate.phase in ("conversation-idle","listening","speaking") and aec_mode=="active")
                    if conversation:lookback.bind(gate.session if context_active or ordinary_session else None)
                    if context_active or ordinary_active:
                        usable=voice_usable
                        far=[]
                        if usable and aec_info.get("mode")=="cancelled":
                            current_ref=selected_reference if selected_remote is not None else getattr(aec,"intercom_frame",None)
                            if current_ref and current_ref[0]==frame_end_ms:
                                far=[f for key,f in current_ref[1].items() if key in aec_info.get("cancelledSources",[])]
                        dominated=usable and (reference_only if frame_speech_gain_enabled else residual_dominated(cleaned,far))
                        speaking=usable and interval_score>=.5 and not dominated and not reference_onset_unconfirmed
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
                        external_session=None;gate.silence_ms=2000;gate.idle_ms=30000;gate.default_pre_frames=CONVERSATION_PREROLL_FRAMES;gate.pre=__import__("collections").deque(maxlen=CONVERSATION_PREROLL_FRAMES);reset_speech_states();preroll.clear()
                    if conversation and pause_marker.exists():
                        if not was_paused:
                            if gate.session: gate.close("owner-stop")
                            model.reset();reset_speech_states();preroll.clear()
                        was_paused = True
                        mic_status.update(gain.latest_rms, False)
                        mic_status.publish_levels(raw, frame_end_ms, False, cleaned=cleaned, aec_mode=aec_mode)
                        continue
                    if was_paused:
                        was_paused = False;model.reset();reset_speech_states();preroll.clear()
                    busy_wake = conversation and barge_in and aec_mode == "active" and (gate.phase == "thinking" or (gate.phase == "speaking" and cleaned is not None))
                    if conversation:
                        if (gate.session is None or busy_wake) and not reference_only:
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
                            if score >= args.housebot_threshold and not reference_only and not reference_onset_unconfirmed:
                                gate.start(preroll.take());reset_speech_states();model.reset()
                        elif shadow:
                            score = predictions.get("hey_housebot", 0.)
                            shadow.update(score, frame_end_ms)
                            # Intentionally do not call WakeGate in numeric-only test.
                        else:
                            score = predictions.get("hey_jarvis", 0.)
                            gate.feed(pcm, score=0. if reference_only or reference_onset_unconfirmed else score)
                            if gate.session is not None:
                                reset_speech_states()
                    else:
                        stage = "voice_inference"
                        if conversation and gate.phase in ("thinking","speaking"):
                            if busy_wake:
                                predictions=model.predict(detector_data)
                                score=predictions.get(wake_trigger,0.)
                                prior_scores=model.prediction_buffer.get(wake_trigger, ())
                                raw_score=float(prior_scores[-1]) if prior_scores else 0.
                                aligned_vad=float(max(list(model.vad.prediction_buffer)[-7:-4],default=0.))
                                if score>=args.housebot_threshold and not reference_only and not reference_onset_unconfirmed and gate.interrupt(preroll.take()):
                                    model.reset();reset_speech_states()
                            else:model.reset()
                        else:
                            gate.feed(pcm, speaking=interval_score >= .5 and not reference_only and not reference_onset_unconfirmed,**({"capture_end_ms":frame_end_ms} if conversation else {}))
                        if gate.session is None:
                            model.reset()
                    recording = gate.phase == "listening" if conversation else gate.session is not None
                    mic_status.update(gain.latest_rms, recording, score, raw_score, aligned_vad)
                    mic_status.publish_levels(raw, frame_end_ms, recording, score, raw_score, aligned_vad, cleaned, aec_mode)
    except KeyboardInterrupt:
        gate.cancel()
        mic_status.update(0., False)
    except Exception as exc:
        gate.cancel()
        tb=exc.__traceback__;locations=[]
        while tb is not None:
            locations.append({"module":Path(tb.tb_frame.f_code.co_filename).name,"line":int(tb.tb_lineno)});tb=tb.tb_next
        mic_status.failure_details={"type":type(exc).__name__,"locations":locations[-4:]}
        # This numeric-only latest receipt is separate from mutable live meter,
        # so the existing supervisor can rearm without overwriting the cause.
        if locals().get("native_cfg",{}).get("enabled") is True:
            try:
                root=os.environ.get("LOCALAPPDATA")
                if root:
                    receipt=Path(root)/"OrbitLocal"/"jarvis-native-mic-wake-error.json"
                    tmp=receipt.with_suffix("."+str(os.getpid())+".tmp")
                    tmp.write_text(json.dumps({"at":int(time.time()*1000),"pid":os.getpid(),"stage":stage,**mic_status.failure_details}),encoding="utf-8")
                    os.replace(tmp,receipt)
            except OSError:pass
        if mic_status.failure!="capture_timeout" or stage!="microphone":mic_status.fail(stage)
        emit({"kind": "error", "reason": stage})
        raise
    finally:
        if locals().get("delayed_dictation") is not None:delayed_dictation.close()
        if reference: reference.close()
        if mac_reference: mac_reference.close()
        if physical_reference: physical_reference.close()
        for consumer in scheduled_consumers:consumer.close()
        if remote_runtime:remote_runtime.close()
        if intercom_raw_hook:intercom_raw_hook.close()
        if diagnostic_capture:diagnostic_capture.close()
        for group_reference in group_references.values():group_reference.close()
        if aec: aec.close()
        if postgain_tap: postgain_tap.close()
        if clean_tap: clean_tap.close()
        if event_tap: event_tap.close()


if __name__ == "__main__":
    main()

