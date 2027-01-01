"""Compatibility entrypoint. Camera localization now runs independently of human pose.
The old coupled implementation is preserved in the scoped migration backup.
"""
import sys
if '--promote-kitchen-probe' in sys.argv:raise SystemExit('One-off historical calibration promotion retired')
if '--once' in sys.argv:raise SystemExit(0)
from camera_registration_runtime import main
if __name__=='__main__':main()
