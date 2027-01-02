"""Neutral scan timing regression; no camera, network or actual capture."""
import json, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'modules/mapping/room-capture-index'))
import inertial_scan as scan

class TimingEvidence(unittest.TestCase):
    def test_missing_duplicate_and_four_stamp(self):
        events=[('preview',0,[10,0,1,10,5,9,9]),('preview',0,[20,0,2,20,None,9,9]),('preview',0,[30,0,3,30,24,9,9]),
                ('motion',0,[4]),('motion',0,[4]),('motion',0,[12]),
                ('clock',0,dict(t0=10,t3=40,w0=100,w3=130,boxIn=111,boxOut=114,boxElapsed=3)),
                ('clock',0,dict(t0=10,t3=40,w0=100,w3=102,boxIn=111,boxOut=114))]
        a=scan.timing_evidence(events)
        self.assertEqual(a['previewCaptureTimestamp']['finite'],2)
        self.assertEqual(a['previewCaptureTimestamp']['neighborPairs'],0)
        self.assertEqual(a['previewMediaTimestamp']['nonincreasing'],2)
        self.assertEqual(a['motionEventTimestamp']['nonincreasing'],1)
        self.assertEqual(a['transportClock']['nonnegativeRoundTripBounds'],1)
        self.assertEqual(a['transportClock']['minimumRoundTripBoundMs'],27)
        for key in ('exactRecordedFrameAssociation','hardwareImuSampleTimeVerified','commonCameraExposureClockVerified','exposureTimeVerified'):
            self.assertFalse(a[key])
    def test_actual_index_entrypoint_no_motion_keeps_observation(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);(d/'reconstruction').mkdir();(d/'reconstruction/selection.json').write_text('{}')
            events=[['recorder-start',0,{'eventTime':1}],['preview',0,[10,0,1,10,5,9,9]],['recorder-stop',0,{'eventTime':31}]]
            (d/'timeline.jsonl').write_text(json.dumps({'record':{'events':events}})+'\n')
            out=scan.align(d)
            self.assertEqual(out['status'],'no-inertial-samples')
            self.assertEqual(out['timingEvidence']['previewCaptureTimestamp']['finite'],1)
            self.assertFalse(out['timingEvidence']['exposureTimeVerified'])
if __name__=='__main__':unittest.main()
