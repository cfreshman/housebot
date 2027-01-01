import hashlib
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from housebot.runtime.observation import video_observation, pcm_observation
from housebot.runtime.perception_scheduler import LatestQueue, Request
from housebot.world.registration_guard import RegistrationGuard
from housebot.intercom.packet_provenance import PacketReceipts
from housebot.perception.sample_freshness import packet_delay_ms


class TestEvidence(unittest.TestCase):
    def test_separate_domains(self):
        clock = dict(sourceDomainId="browser", streamEpoch="first", sequence=1,
                     browserMonotonicMs=123.625, receivedUtcNs=2000000000000000000)
        def make(**fields):
            return video_observation("cam", "main", hashlib.sha256(b"fixture").hexdigest(),
                                     {**clock, **fields}, arrival_domain_id="receiver")
        original = make()
        self.assertEqual(original["sourceTime"]["value"], 989)
        self.assertEqual(original["sourceTime"]["timebaseDenominator"], 8000)
        self.assertIsNone(original["captureTime"])
        refined = make(receivedUtcNs=34, localClockWitness={"qpcBeforeNs":15})
        self.assertEqual(original["observationId"], refined["observationId"])
        self.assertNotEqual(original["observationId"], make(streamEpoch="second")["observationId"])

    def test_packet_and_intercom(self):
        packet = dict(epoch="a", sampleRate=48000, sampleTime=0, sampleCount=480, sequence=7)
        receipts = PacketReceipts()
        self.assertTrue(receipts.offer(packet, 180))
        self.assertIsNone(receipts.block("a",0,320,190))
        self.assertTrue(receipts.offer(dict(packet, sampleTime=480, sequence=8), 190))
        b = receipts.block("a",0,320,210)
        obs = pcm_observation("microphone", "pcm", "a", b["firstOriginalSampleTime"],
                              b["lastOriginalSampleEnd"], 48000, source_domain_id="adc",
                              arrival_ns=190000000, arrival_domain_id="receiver",
                              evidence_id="generated-span")
        self.assertEqual(obs["sourceTime"]["endValue"],960)
        self.assertIsNone(obs["captureTime"])
        self.assertIsNone(b["measuredCallbackToAecReadyUpperMs"])

    def test_registration_and_stale_data(self):
        guard = RegistrationGuard()
        now = datetime.now(timezone.utc)
        generation = "registration-a"
        def check(status, stamp):
            return guard.evaluate("fixture", {"registeredAt":generation},
                                 {"registrationGeneration":generation,"observedAt":stamp.isoformat(),
                                  "status":status,"needsRelocalization":status=="moved"},
                                 {"registrationGeneration":generation}, stamp)
        self.assertTrue(check("stable", now)["validForWorldGeometry"])
        self.assertFalse(check("moved", datetime.now(timezone.utc))["validForWorldGeometry"])

    def test_latest_only(self):
        q = LatestQueue(["cam"], clock=lambda: 2.)
        for t in [1.5, 1.8, 1.6]:
            q.offer(Request("cam", "realtime", t, t, 1.))
        self.assertEqual(q.take().value, 1.8)
        self.assertIsNone(q.take())

    def test_exact_pts_match(self):
        utc = "2024-01-01T00:00:00+00:00"
        s = dict(source="sample", observedAt=utc, captureClock=dict(sourcePts=1, decodedArrivalAt=utc,
            sourceTimebaseNumerator=1,sourceTimebaseDenominator=30,transportEpoch="a",
            decoderEpoch="b",decodedArrivalMonotonicNs=15000000))
        witness = dict(pts90k=3000, arrivalMonoNs=10000000, arrivalUtcNs=1704067199995000000)
        report = dict(source="sample",sourceEpoch="a",videoPTS=[witness])
        self.assertEqual(packet_delay_ms(s,report),5)
        self.assertIsNone(packet_delay_ms(s,dict(report,sourceEpoch="c")))
