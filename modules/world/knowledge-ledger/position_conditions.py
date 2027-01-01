"""Check the stated assumption against the recognition paired with that box.

This only qualifies a historical estimate. It never edits a pin or treats a
different sighting of a similarly named object as the original measurement.
"""
from pathlib import Path
import sys,sqlite3

_Q=Path(__file__).resolve().parents[1]/'question-loop-stage'
if str(_Q)not in sys.path:sys.path.append(str(_Q))

def check(state,value,scope,at=None,known=None):
    g=value.get('geometry')or{}
    ids=value.get('decisionEvidenceIds')or[]
    if not scope or g.get('type')!='conditional-floor-contact' or len(ids)!=1:return None
    import sensory_workspace as ws
    from companion_measurement import lookup
    pair=lookup(state,ids[0],scope,at,known)
    if not pair or pair['boxDecisionId']!=ids[0]:return None
    views=[v for v in g.get('views',[]) if v.get('decisionEvidenceId')==ids[0]]
    if len(views)!=1 or pair['source']!=views[0]['source'] or pair['observedAt']!=views[0]['observedAt']:return None
    with ws.connection(state) as c:
        request=ws._request(c,pair['senseRequestId'],scope,at,known)
        choice=ws._artifact(c,pair['visibilityDecisionId'],scope,at,known)
        if choice['artifactId']not in request['artifactIds']:return None
    vote=pair['recognition']
    standing=choice['payload']['answer'].get('probabilities',{}).get('standing')
    if type(standing)not in(int,float)or not 0<=standing<=1:return None
    return dict(condition='whole upright target with a visible base on the floor',
        status='model-favors-assumption' if vote=='standing' else 'assumption-unconfirmed',
        pairedRecognition=vote,standingScore=standing,decisionEvidenceId=pair['visibilityDecisionId'],
        source=pair['source'],observedAt=pair['observedAt'],sources=request['sources'],
        meaning='The method assumes floor contact. This score describes a judgment on the same image. The estimated radius does not verify the assumption.')

def annotate(c,state,result,scope,op,at=None,known=None):
    import json
    if not isinstance(scope,list) or not scope or not all(isinstance(x,str)for x in scope):return result
    current=[]
    if op=='resolve':current=[(x,x['value']) for x in result.get('active',[]) if x.get('mapCompatible')]
    elif op=='list':
        for pin in result.get('pins',[]):
            for entry in pin.get('active',[]):
                if not entry.get('mapCompatible') or entry.get('kind')!='conditional-floor-contact':continue
                raw=c.execute("select value_json from assertion where id=? and entity_id=? and semantics='named-spatial-pin'",
                    (entry['revisionId'],pin['id'])).fetchone()
                if raw:current.append((entry,json.loads(raw[0])))
        at=result.get('asof');known=result.get('knownAt')
    if not current:return result
    matched=[];permitted=set()
    for entry,value in current:
        try:
            finding=check(state,value,scope,at,known)
            if not finding:continue
            matched.append((entry,finding))
            permitted.update(finding['sources'])
        except (OSError,ImportError,KeyError,AttributeError,TypeError,ValueError,ArithmeticError,sqlite3.Error,IndexError):continue
    if not matched:return result
    result['judgmentSummary']=dict(sources=sorted(permitted),
        pairedConditions=len(matched),unconfirmed=sum(x['status']=='assumption-unconfirmed' for _,x in matched))
    for entry,detail in matched:entry['conditionCheck']=detail
    return result
