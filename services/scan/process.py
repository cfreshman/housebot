"""Existing capture → original indexer → official CPU COLMAP → existing held-out localizer."""
import hashlib
import json
import os
import sys
from pathlib import Path

import pycolmap as colmap
from scan_index import run_session
from prepare import prepare, counts, put, read, sha


def process(folder, threads):
    out = folder / 'reconstruction'
    out.mkdir(exist_ok=True)
    def report(phase, **more):
        put(out / 'process.json', dict(phase=phase, **more))

    report('indexing')
    run_session(folder)
    proof = read(out/'selection.json')['summary']
    assert proof['complete'] and proof['sourceBytes'] == read(folder/'session.json')['bytes']
    if proof['views'] < 2:
        report('insufficient-views', views=proof['views'])
        return
    sfm, frames, loops = prepare(folder)
    db = sfm/'database.db'
    if db.exists():
        raise RuntimeError('An existing reconstruction must be preserved')
    sparse = sfm/'sparse'
    sparse.mkdir(exist_ok=True)
    report('features', views=len(frames))
    # Same SIMPLE_RADIAL single-camera, SIFT and sequential pipeline as sfm_candidate.
    extraction = colmap.FeatureExtractionOptions()
    extraction.num_threads = threads
    extraction.use_gpu = False
    extraction.max_image_size = 2400
    extraction.sift.max_num_features = 8192
    reader = colmap.ImageReaderOptions()
    reader.camera_model = 'SIMPLE_RADIAL'
    colmap.extract_features(db, sfm/'images', camera_mode=colmap.CameraMode.SINGLE,
                            reader_options=reader, extraction_options=extraction, device=colmap.Device.cpu)
    report('matching', views=len(frames))
    matching = colmap.FeatureMatchingOptions()
    matching.use_gpu = False
    matching.num_threads = threads
    matching.guided_matching = True
    sequence = colmap.SequentialPairingOptions()
    sequence.num_threads = threads
    sequence.overlap = 16
    sequence.quadratic_overlap = True
    sequence.loop_detection = False
    colmap.match_sequential(db, matching_options=matching, pairing_options=sequence, device=colmap.Device.cpu)
    previous = counts(db)
    if loops:
        pairing = colmap.ImportedPairingOptions()
        pairing.match_list_path = sfm/'imu-pairs.txt'
        colmap.match_image_pairs(db, matching_options=matching, pairing_options=pairing, device=colmap.Device.cpu)
    pairs = counts(db)
    put(sfm/'match-quality.json',dict(geometricallyVerifiedPairsBefore=previous,geometricallyVerifiedPairsAfter=pairs,
                                   imuCandidatePairs=loops,newVerifiedPairs=pairs-previous))
    report('mapping', views=len(frames), pairs=pairs)
    options = colmap.IncrementalPipelineOptions()
    options.num_threads = threads
    options.min_model_size = 12
    options.multiple_models = True
    options.ba_refine_focal_length = True
    options.ba_refine_extra_params = True
    options.ba_use_gpu = False
    models = colmap.incremental_mapping(db,sfm/'images',sparse,options=options)
    summaries = []
    for key,model in models.items():
        if not model.num_points3D() or not model.num_reg_images():
            continue
        dest = sfm/'exports'/str(key)
        dest.mkdir(exist_ok=True,parents=True)
        model.write_text(dest)
        summary = dict(id=str(key), registered=model.num_reg_images(), points=model.num_points3D(),
                       errorPx=model.compute_mean_reprojection_error(), frameId=sha(dest/'images.txt'),
                       pointsHash=sha(dest/'points3D.txt'))
        summaries.append(summary)
    if not summaries:
        report('no-reconstruction',views=len(frames),pairs=pairs)
        return
    # Keep every model. Show the largest reconstruction first, without promoting a metric frame.
    result=max(summaries,key=lambda m:m['registered'])
    model=models[int(result['id'])]
    with (out/'points.ndjson').open('w',encoding='utf8') as f:
        for p in model.points3D.values():
            f.write(json.dumps([*p.xyz.tolist(),*p.color.tolist()],allow_nan=False)+'\n')
    report('candidate',model=result,models=summaries,views=len(frames),pairs=pairs,metricVerified=False,
           coordinateFrame='COLMAP sparse · unscaled',mapModified=False,source=sha(folder/'session.json'))


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Run with normal Python validation enabled')
    folder=Path(sys.argv[1]).resolve()
    try:
        process(folder,int(sys.argv[2]))
    except Exception as e:
        out=folder/'reconstruction'
        out.mkdir(exist_ok=True)
        put(out/'process.json',dict(phase='failed',reason=type(e).__name__))
        raise
