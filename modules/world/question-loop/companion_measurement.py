"""Follow a cited recognition question to the box measured with it, or vice versa.

Only use original, authorized, group-bound measurements. This enrichment is
read-time context. It changes neither the writer's citations nor a location.
"""
from pathlib import Path
import sqlite3
from observed_relations import _same_presentation
from decision_views import selected_view
from spatial_ray_search import decision_record
from localization_quality import prediction
from question_evidence import stamp

_ERRORS=(OSError,KeyError,TypeError,ValueError,AttributeError,sqlite3.Error,IndexError)


def target_text(record):
    label=record['question']['subject']
    if label=='The object described by targetDescription in the supplied context':
        context=record['frame'].get('providedState')
        value=context.get('targetDescription') if isinstance(context,dict) else None
        if isinstance(value,str) and value.strip():return value
        return None
    return label

def _lookup(state, ident, allowed, at, known, expected=None, claimed=None, include_sources=False):
    import sensory_workspace as sw
    cfg=sw.config()
    paths=[cfg.get('evidenceDb')]+[b.get('evidenceDb')for b in (cfg.get('backends')or{}).values()]
    dbs=[p for p in paths if p]
    if not dbs:return None
    with sw.connection(state)as c:
        original=sw._artifact(c,ident,allowed,at,known)
        if original['kind']not in ('choice','box'):return None
        chosen=original['payload']['decisionEvidenceId']
        group=sw._request(c,original['senseRequestId'],allowed,at,known)
        if (group['kind']!='ask_decision' or original['artifactId']not in group['artifactIds']
                or not set(group['sources'])<=set(allowed)):
            return None
        # The whole request is proof of joint acquisition, not which question
        # a particular choice belongs to. Check the target image and subject.
        rec=decision_record(chosen,dbs)
        if expected is not None:
            # decision_record has already verified the native receipt ID.
            # Both callers supply the ledger's receipt_sha, which binds
            # the complete record as canonical UTF-8 (including receivedAt).
            from knowledge_ledger import digest as ledger_digest
            if expected!=ledger_digest(rec):return None
        if claimed and claimed!=chosen:return None
        found={'choice':[],'box':[]}
        for key in group['artifactIds']:
            item=sw._artifact(c,key,allowed,at,known)
            kind=item['kind']
            if kind not in found:continue
            native=item['payload']['decisionEvidenceId']
            doc=rec if native==chosen else decision_record(native,dbs)
            q=doc['question']
            attr='Recognition and visible support' if kind=='choice' else 'Visible extent'
            if (item['senseRequestId']!=group['senseRequestId']or q.get('type')!=kind
                or doc['answer'].get('type')!=kind or doc.get('model')!=rec.get('model')
                or q.get('attribute')!=attr or q.get('subject')!=rec['question'].get('subject')
                or not target_text(rec) or target_text(rec)!=target_text(doc)
                or not _same_presentation(rec,doc)):continue
            if (at and stamp(doc['observedAt'])>stamp(at))or(known and stamp(doc['receivedAt'])>stamp(known)):
                return None
            found[kind].append((native,item,doc))
        if any(len(v)!=1 for v in found.values()):return None
        ci,choice,candidate=found['choice'][0]
        bi,box,extent=found['box'][0]
        if chosen not in (ci,bi):return None
        # A multi-image choice carries the full set of input sources. Match
        # its own explicitly selected view, never the group's first camera.
        target=selected_view(candidate,None)
        if not (target and box['source']==target['source'] and box['source']in choice['sources']
                and choice.get('source') in (None,box['source'])
                and box['observedAt']==choice['observedAt']==target['observedAt']
                and box.get('geometryId') and box['source']in allowed):return None
        loc=prediction(extent)
        if not loc or loc['parentPixelBounds']!=box['bounds']:return None
        ans=candidate['answer'];label=ans['value'];score=ans['probabilities'][label]
        if label not in candidate['question']['criteria']or type(score)not in(float,int)or not 0<=score<=1:return None
        return dict(senseRequestId=group['senseRequestId'],visibilityDecisionId=ci,boxDecisionId=bi,
            **({'inputSources':sorted(set(group['sources'])|set(box['sources'])|set(choice['sources']))} if include_sources else {}),
            geometryId=box['geometryId'],source=box['source'],observedAt=box['observedAt'],
            target=target_text(extent),recognition=label,choiceProbability=round(score,5),
            parentPixelBounds=box['bounds'],parentSize=box['parentSize'],modelPredictedIoU=loc.get('modelPredictedIoU'),
            basis='Two model estimates on one image in one request. A box is returned even if unseen. This does not add a citation, establish presence, link an identity or place an object.')


def lookup(state, ident, allowed, at=None, known=None, **kwargs):
    try:
        return _lookup(state,ident,allowed,at,known,**kwargs)
    except _ERRORS:
        return None


def extend_links(page, conn, state, allowed):
    """Only enrich visible, active rows of this page. No search by words or recency."""
    cache={}
    for link in page.get('result',[]):
        if not link.get('active') or not set(link.get('sources',[]))<=set(allowed):continue
        key=link.get('evidenceId')
        if key not in cache:
            cache[key]=None
            entry=conn.execute("""SELECT source_id,receipt_sha FROM evidence WHERE id=?
                AND source_kind='decision_evidence' AND json_extract(metadata,'$.question.attribute')
                IN ('Recognition and visible support','Visible extent')""",(key,)).fetchone()
            if entry:
                native,expected=entry
                cache[key]=lookup(state,native,allowed,page.get('asof'),page.get('knownAt'),expected=expected,claimed=native)
        if cache[key]:
            value=cache[key]
            if (link.get('senseRequestId')==value['senseRequestId'] and value['source']in link['sources']
                  and link.get('observedAt')==value['observedAt']):
                link['pairedMeasurement']=value
    return page
