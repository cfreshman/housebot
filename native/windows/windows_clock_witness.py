"""Windows native local clock witness. No offset fit, NTP client or clock control."""
from __future__ import annotations
import ctypes
import time
import uuid
import sys

class WindowsClockWitness:
    """Read QPC and precise UTC beside incumbent arrival clocks.

    Host/domain identifiers are supplied by the existing owner. The local
    witness epoch is distinct per instance, so even a restart cannot make a
    new witness silently equal to old source/arrival/capture epochs.
    """
    def __init__(self, host_domain_id: str, legacy_arrival_domain_id: str):
        if sys.platform != 'win32':
            raise OSError('Windows native witness is unavailable on this platform')
        if not host_domain_id or not legacy_arrival_domain_id:
            raise ValueError('Existing host and arrival domain IDs are required')
        if time.get_clock_info('perf_counter').implementation != 'QueryPerformanceCounter()':
            raise RuntimeError('perf_counter is not native QPC in this runtime')
        self.epoch = uuid.uuid4().hex
        self.host = host_domain_id
        self.arrival = legacy_arrival_domain_id
        self.qpc_domain = f'{host_domain_id}:qpc-ns:{self.epoch}'
        self.utc_domain = f'{host_domain_id}:system-utc-precise:{self.epoch}'
        self._precise = ctypes.WinDLL('kernel32', use_last_error=True).GetSystemTimePreciseAsFileTime
        self._precise.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
        self._precise.restype = None

    def read_arrival(self):
        """Return legacy mono/UTC exactly as before, plus bracketing evidence.

        Call only at the actual local arrival point. The UTC sample is a
        native wall-clock reading, not a cross-host calibration. Bracket
        includes both incumbent timestamp reads and native UTC read.
        """
        value = ctypes.c_uint64()
        qpc_before = time.perf_counter_ns()
        mono, utc = time.monotonic_ns(), time.time_ns()
        self._precise(ctypes.byref(value))
        qpc_after = time.perf_counter_ns()
        precise = (value.value - 116444736000000000) * 100
        return mono, utc, {
            'schema': 1,
            'method': 'Windows QPC + GetSystemTimePreciseAsFileTime',
            'hostDomainId': self.host,
            'witnessEpoch': self.epoch,
            'qpcDomainId': self.qpc_domain,
            'qpcBeforeNs': qpc_before,
            'qpcAfterNs': qpc_after,
            'preciseUtcDomainId': self.utc_domain,
            'preciseUtcNs': precise,
            'legacyArrivalDomainId': self.arrival,
            'legacyMonotonicMethod': time.get_clock_info('monotonic').implementation,
            'legacyUtcMethod': time.get_clock_info('time').implementation,
            'legacyMonotonicNs': mono,
            'legacyUtcNs': utc,
            'captureTime': None,
        }

