# Media and initial mapping

Use [SETUP.md](../SETUP.md) for the installer interview, supported environments, dedicated Python environment and owner pairing. For a home already running Station and its acquisition workers, use [the existing providers](PROVIDERS.md) and [the migration procedure](CUTOVER.md). Do not register a second producer for a live source.

## Enable on a new home

Install the pinned [Python requirements](../services/scan/requirements.txt) in an external virtual environment. Select its absolute interpreter as `MEDIA_PYTHON`. These examples use a POSIX shell and paths already approved for this installation.

```sh
node tools/doctor.mjs --media-python "$MEDIA_PYTHON"
node tools/bootstrap.mjs --data "$HOME_DATA" --origin "$HOME_ORIGIN" --port 8080 --media-python "$MEDIA_PYTHON"
node tools/service.mjs --data "$HOME_DATA" --owner-qr
```

For an existing enrollment-only pilot, preserve its keys, issuer, grants and other settings. Merge this section into the private `home.json` with the actual interpreter path, then restart that service at the agreed time. Skip bootstrap.

```json
{
  "media": {
    "python": "/opt/housebot-media/bin/python",
    "threads": 1
  }
}
```

The original browser recorder, scan store, indexer and CPU pipeline run in the same home. Original uploads and processed scans stay under the external data directory. Monitor space there and treat the entire directory as private. Browser camera and microphone access requires the user's permission on a secure origin. Use loopback only on the same machine.

1. Pair the owner's phone. Open **Room → Open room capture** and choose **Start capture**. Use overlapping views and keep the app in front. Finish uploading and review registration, sparse model and reprojection error. A household can skip the scan and return later.
2. Pair a fixed screen through **Pair device** in either app. Name it, leave the optional hint blank if desired, and finish on that screen. A screen can provide microphone input alone.
3. Choose an input on the endpoint and start it. **More → Input health** shows actual arrivals. The fixed-camera fit uses the selected model and image evidence. A hint never establishes a location. Missing, expired or rejected evidence leaves the current position unknown. The map has no verified physical scale or floor until established separately.
4. Stop input and check that its current image and position clear. Keep old identity, map IDs, source timing and evidence intact on upgrades.

## Reproducing the isolated checks

Set `MEDIA_PYTHON` and `TEST_JPEG`. Run `node tests/sample-ingress.mjs` to exercise encrypted ingress, duplicate receipts, metadata validation, PCM and stopping. An optional `SCAN_SAMPLE` points at a disposable completed scan for a held-out view. For a browser replay, configure the [browser test environment](VERIFICATION.md), `SCAN_Y4M`, `CAMERA_Y4M` and a fresh external `PROOF_DIR`, then run `node tests/portable-media.mjs`. Keep test video, photos, camera frames, databases and reconstructions outside the source checkout.

An isolated browser replay used 32 of 33 ordered color views from [Open3D SampleFountainRGBDImages](https://open3d.org/html/python_api/open3d.data.SampleFountainRGBDImages.html) and reserved zero-based frame 15 for a separate camera. Chromium used a file-backed camera and generated microphone input. Windows received 17 packets, registered 30 indexed frames and reconstructed 4,634 points with 0.916 px reprojection error. A second CPU replay under Ubuntu on WSL produced 4,633 points. After integrating the updated native pose adapter the separate Windows ingress check accepted 138 of 166 held-out correspondences with a 0.862 px median error. These numbers describe that public scene only.

The test exercised original media processing and placement code. It did not qualify a physical phone, sustained capture, unattended recovery, a metric survey, multi-scan fusion or a real intercom session. Existing home services and independent household qualification have separate lifecycles.
