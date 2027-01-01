"""Recover measured areas referenced by active physical claims, without asserting links.

The claim text may discuss a neighbor, an absent item or a different target.
A citation is not evidence for the depicted identity. All input sources and
both time axes must be authorized before counting, ordering or paging.
"""
import json
import sqlite3
from pathlib import Path
from claim_corrections import active_clause
from placement_receipt import visible_prior
from companion_measurement import lookup,target_text
from decision_views import selected_view
from question_evidence import stamp
from localization_quality import prediction


def _rows(conn,entity,at,known):
    active,args=active_clause(conn,known)
    from knowledge_ledger import enc
    pins=list(conn.execute(f"""select a.id from assertion a where a.entity_id=? and a.semantics='named-spatial-pin'
         and a.valid_from<=? and a.recorded_at<=? and {active}""",(entity,at,known,*args)))
    old=visible_prior(conn,pins,known)
    return conn.execute(f"""select a.id as claim,e.id as evidence,e.source_id as native,e.receipt_sha,
            json_extract(e.metadata,'$.question.type') as output
        from assertion a join assertion_evidence d on d.assertion_id=a.id join evidence e on e.id=d.evidence_id
        where a.entity_id=? and a.semantics in ('named-spatial-pin','model-consolidation-hypothesis','entity-relation-hypothesis')
            and a.valid_from<=? and a.recorded_at<=? and e.observed_at<=? and e.recorded_at<=?
            and {active} and a.id not in (select value from json_each(?))
            and e.source_kind='decision_evidence' and (json_extract(e.metadata,'$.question.type')='box'
                 or json_extract(e.metadata,'$.question.attribute')='Recognition and visible support')
        order by e.observed_at desc, a.recorded_at desc, a.id,d.evidence_id""",
        (entity,at,known,at,known,*args,enc(sorted(old))))


def _ray_status(state,view,doc):
    # Evaluate the saved optical binding and the actual submitted rectangle.
    # Never transfer a different frame's geometry, even from the same sensor.
    if not(view.get('decisionRayWitness') or view.get('staticWorldProjection')):
        return 'image-only'
    try:
        from spatial_ray_search import retained_optics,ray_from_calibration
        from decision_views import parent_region
        B,th,reg,cam=retained_optics(state,view['source'],view)
        region=parent_region(doc,view)
        ray=ray_from_calibration(view['source'],region,B,th,reg,cam)
        return 'partial-ray-support' if ray['partialCalibration'] else 'retained-ray'
    except (ValueError,TypeError,KeyError,OSError,ArithmeticError,IndexError,AttributeError):
        return 'image-only'


def _region(state,conn,row,allowed,at,known):
    import sensory_workspace as sw
    import legacy_reference as history
    from knowledge_ledger import digest
    entry=history._evidence(conn,row['evidence'])
    native=row['native']
    if not entry or entry['source_id']!=native:return
    original=history._native(native)
    if not original or digest(original)!=row['receipt_sha']:return
    group,_,_=history._observations(original,entry,True)
    sw._allowed(group,allowed,at,known)
    if not set(group['sources'])<=set(allowed):return
    linked=lookup(state,native,allowed,at,known,expected=row['receipt_sha'],claimed=native)
    if row['output']=='box':
        record=original;box=native
    elif linked and linked['visibilityDecisionId']==native:
        box=linked['boxDecisionId']
        record=history._native(box)
        if not record:return
    else:return
    view=selected_view(record,None);loc=prediction(record)
    if not view or not loc or view['source']not in allowed:return
    # No lookup of pixels or a current calibration. The decision's address is
    # always the submitted ID. Downstream spatial operations recheck optics.
    if stamp(record['observedAt'])>stamp(at)or stamp(record['receivedAt'])>stamp(known):return
    answer=dict(source=view['source'],observedAt=view['observedAt'],decisionEvidenceId=box,
                target=target_text(record) or record['question']['subject'],rayStatus=_ray_status(state,view,record),
                parentPixelBounds=loc['parentPixelBounds'],
                parentSize=sw.sensor_view(view)['parentSize'])
    if 'modelPredictedIoU'in loc:answer['modelPredictedIoU']=loc['modelPredictedIoU']
    if linked:
        answer.update(recognition=linked['recognition'],choiceProbability=linked['choiceProbability'],
                      visibilityDecisionId=linked['visibilityDecisionId'],geometryId=linked['geometryId'])
    answer['citation']=dict(assertionId=row['claim'],evidenceId=entry['id'],
                            via='direct-box'if native==box else 'paired-recognition')
    return answer,group['sources']


def enrich(page,conn,state,entity,allowed,limit):
    """Add an independently paged directory alongside explicit author links."""
    from knowledge_ledger import stamp as seconds
    from claim_artifacts import grants
    permitted=sorted(set(allowed)&set(grants()))
    if not permitted:return page
    at,known,offset=page['asof'],page['knownAt'],page['offset']
    found=[];seen=set();sources=set();rays=0;all_items=[]
    for row in list(_rows(conn,entity,seconds(at),seconds(known))):
        # Do not let an expired, private or unsupported observation hide the
        # measurements on the remaining eligible citations.
        try:
            result=_region(state,conn,row,permitted,at,known)
        except (OSError,ValueError,TypeError,KeyError,IndexError,sqlite3.Error,AttributeError):
            continue
        if result is None:continue
        record,names=result
        address=record['decisionEvidenceId']
        if address in seen:continue
        seen.add(address)
        if not offset:
            all_items.append(record)
            sources.update(names)
        rays+=record['rayStatus']!='image-only'
        if offset<=len(seen)-1<offset+limit:
            sources.update(names);found.append(record)
    from visual_citations import evidence_summary
    try:images=evidence_summary(conn,state,entity,permitted,at,known)
    except sqlite3.OperationalError:
        page['citedImageHistoryStatus']='Decision history temporarily unavailable. The count is unknown.'
        images=None
    if images or seen:
        # Scope of the entire parent presentation, including any other camera
        # in the original joint question, travels with its derived summary.
        sources.update(images['sources']if images else [])
        sources.update(s for link in page['result']for s in link.get('sources',[]))
        first={k:page[k]for k in ('kind','status','asof','knownAt')}
        first['sources']=sorted(sources)
        if images:first['citedImageHistory']=images
        if seen:first.update(citedRegionCount=len(seen),withRetainedBearing=rays)
        page={**first,**page}
    if seen:
        if not offset:
            try:
                from observed_targets import for_reference
                summary=for_reference(state,conn,entity,all_items,permitted)
                if summary:page['targetHistory']=summary
            except (ImportError,OSError,ValueError,TypeError,RuntimeError,KeyError,IndexError,ArithmeticError,AttributeError,sqlite3.Error):
                page['targetHistoryStatus']='Historical grouping unavailable. The original region list remains accessible.'
        page['citedRegions']=dict(total=len(seen),offset=offset,result=found,
            basis='One citation per predicted region. A retained ray supplies direction only. Image-only means no verified ray here. A target can be a neighbor or an unsuccessful search. No object identity or location inferred.')
        if offset+limit<len(seen):
            page['citedRegions']['nextReference']=dict(entityId=entity,offset=offset+limit,limit=limit,asof=at,knownAt=known)
    return page
