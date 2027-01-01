"""Find a useful previous measurement for a priority without reacquisition.

This optional recommendation is numeric and read only. It never infers
visibility from an extent, changes a pin or decides which item the agent
must address. It deliberately reuses the authorized citation reader.
"""
from pathlib import Path
import sys,time,sqlite3,json
from contextlib import closing
Q=Path(__file__).resolve().parent
K=Q.parent/'knowledge-ledger-stage'
sys.path[:0]=[str(Q),str(K)]
from knowledge_ledger import ro,iso
from claim_corrections import active_clause
from observed_targets import compare
from cited_regions import _rows,_region
from claim_artifacts import grants


def lead(c,state,priorities,permitted,when):
    allowed=sorted(set(permitted)&grants())
    if not allowed:return None
    now=iso(when)
    # A reported registration can still fail exact retained verification.
    # Check the original receipt and transform, not current camera motion.
    for focus in priorities:
        ident=focus['entityId']
        entity=c.execute("select label from entity where id=? and kind in ('physical-entity','spatial-pin')",(ident,)).fetchone()
        if not entity:continue
        if c.execute("select 1 from assertion where entity_id=? and semantics='named-spatial-pin' and recorded_at<=? and valid_from<=? limit 1",(ident,when,when)).fetchone():continue
        rows={}
        for r in _rows(c,ident,when,when):
            if r['native'] in rows:continue
            try:
                response=_region(state,c,r,allowed,now,now)
                if not response:continue
                v,names=response
                if v.get('rayStatus')!='retained-ray' or v.get('recognition')in('unseen','uncertain','multiple'):continue
                if compare(entity['label'],v)!='target-wording':continue
                rows[v['decisionEvidenceId']]=(v,names)
            except (OSError,ValueError,TypeError,KeyError,IndexError,ArithmeticError,sqlite3.Error,AttributeError):
                continue
        if not rows:continue
        # Prefer positive direct recognition. The secondary criterion is
        # predicted rectangle quality, never a claim of position accuracy.
        chosen,required=max(rows.values(),key=lambda t:(t[0].get('recognition')in ('standing','visible'),
                t[0].get('modelPredictedIoU')or 0,t[0]['observedAt'],t[0]['decisionEvidenceId']))
        return dict(subject=entity['label'],importance=focus.get('importance'),
            observedAt=chosen['observedAt'],source=chosen['source'],sources=sorted(set(required)),
            recognition=chosen.get('recognition','unassessed'),predictedBoxIoU=chosen.get('modelPredictedIoU'),
            citation=chosen['citation']['assertionId'],retainedTarget=chosen['target'],
            check={'tool':'best_position_object','args':dict(entityId=ident,description=chosen['target'],
              decisionEvidenceIds=[chosen['decisionEvidenceId']])},
            meaning='Optional historical check for an unplaced subject. The original claim cites this exposure. Check the target and visibility before accepting any location. No new observation or pin is implied.')
    return None


def main():
    import os
    from sensory_workspace import config
    cfg=config();state=Path(os.environ['HOUSEBOT_STATE'])
    request=json.load(sys.stdin)
    with closing(ro(Path(cfg['knowledgeDb'])))as c:
        c.execute('BEGIN')
        value=lead(c,state,request['priorities'],request['scope'],time.time())
    print(json.dumps(value,allow_nan=False))
if __name__=='__main__':main()
