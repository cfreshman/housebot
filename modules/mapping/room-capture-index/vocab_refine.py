"""Published COLMAP vocabulary-tree image retrieval as a refinement of a
fragmented candidate. Reuse features/matches, preserve all prior artifacts."""
import json,sqlite3,sys,hashlib
from pathlib import Path
from sfm_candidate import stage,counts,put,read
from align_candidate import poses
H=Path(__file__).resolve().parents[2]
VOCAB=H/'state'/'reconstruction'/'colmap'/'vocab_tree_faiss_flickr100K_words256K.bin'
def run(folder):
    base=folder/'reconstruction'/'sfm';original=read(base/'status.json')
    assert original['phase']=='candidate-done'
    root=folder/'reconstruction'/'sfm-vocab';root.mkdir(exist_ok=True)
    db=root/'database.db'
    if db.exists():raise RuntimeError('Candidate already exists')
    assert hashlib.sha256(VOCAB.read_bytes()).hexdigest()=='96ca8ec8ea60b1f73465aaf2c401fd3b3ca75cdba2d3c50d6a2f6f760f275ddc'
    with sqlite3.connect('file:'+base.joinpath('database.db').as_posix()+'?mode=ro',uri=True) as src,sqlite3.connect(db) as dst:src.backup(dst)
    before=counts(db);sparse=root/'sparse';sparse.mkdir()
    try:
        stage(root,'vocabulary-matching',['vocab_tree_matcher','--database_path',db,'--VocabTreeMatching.vocab_tree_path',VOCAB,'--VocabTreeMatching.num_images','25','--FeatureMatching.use_gpu','1','--FeatureMatching.max_num_matches','4096','--FeatureMatching.guided_matching','1','--FeatureMatching.num_threads','2'])
        after=counts(db)
        put(root/'match-quality.json',dict(before=before,after=after,newVerifiedPairs=after-before))
        stage(root,'mapping',['mapper','--database_path',db,'--image_path',base/'images','--output_path',sparse,'--Mapper.num_threads','2','--Mapper.min_model_size','12','--Mapper.multiple_models','1','--Mapper.ba_refine_focal_length','1','--Mapper.ba_refine_extra_params','1','--Mapper.ba_use_gpu','0'])
        models=[]
        for m in sparse.iterdir():
            if not (m/'images.bin').is_file():continue
            exp=root/'exports'/m.name;exp.mkdir(parents=True,exist_ok=True)
            stage(root,'export-'+m.name,['model_converter','--input_path',m,'--output_path',exp,'--output_type','TXT'])
            points=sum(bool(l.strip()) and not l.startswith('#') for l in (exp/'points3D.txt').read_text().splitlines())
            models.append(dict(model=m.name,registeredImages=len(poses(exp/'images.txt')),points=points))
        put(root/'status.json',dict(phase='candidate-done',models=models,matchQuality=read(root/'match-quality.json'),mapModified=False))
    except Exception as e:put(root/'status.json',dict(phase='incomplete',error=str(e),mapModified=False));raise
if __name__=='__main__':run(Path(sys.argv[1]))
