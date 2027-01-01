"""Recover a separate, same-request measurement behind a single citation.

This projection is computed from immutable sensory receipts. It is not a
citation, a corrected assertion, a new observation or a placement.
"""
import os
import pathlib
import sqlite3
import sys

import knowledge_ledger as ledger


def lookup(c, assertion_id, allowed, asof, known_at):
    if not assertion_id or not allowed:
        return
    state = pathlib.Path(os.environ.get('HOUSEBOT_STATE', ''))
    if not state.is_absolute() or not (state/'sensory-workspace'/'references.sqlite').is_file():
        return
    at, known = ledger.stamp(asof), ledger.stamp(known_at)
    rows = c.execute("""
      SELECT d.id, d.source_id, d.receipt_sha, json_extract(d.metadata,'$.question.type') AS kind,
             json_extract(d.metadata,'$.question.attribute') AS attribute
        FROM assertion_evidence ae JOIN evidence d ON d.id=ae.evidence_id
        JOIN assertion a ON a.id=ae.assertion_id
       WHERE a.id=? AND d.source_kind='decision_evidence'
         AND a.valid_from<=? AND a.recorded_at<=?
         AND d.observed_at<=? AND d.recorded_at<=?
       ORDER BY d.id
    """, (assertion_id,at,known,at,known)).fetchall()
    cited = {r[1] for r in rows}
    result, sources = [], set()
    for key, native, expected, kind, attribute in rows:
        if not expected or (kind,attribute) not in (
            ('choice','Recognition and visible support'), ('box','Visible extent')):
            continue
        library = str(pathlib.Path(__file__).resolve().parents[1]/'question-loop-stage')
        if library not in sys.path:
            sys.path.append(library)
        from companion_measurement import lookup as paired
        match = paired(state,native,sorted(allowed),ledger.iso(at),ledger.iso(known),
                       expected=expected,claimed=native,include_sources=True)
        if not match or not match.get('inputSources') or not set(match['inputSources'])<=set(allowed):
            continue
        vc, box = match['visibilityDecisionId'],match['boxDecisionId']
        if native!=(vc if kind=='choice' else box) or vc==box:
            continue
        other = box if kind=='choice' else vc
        if other in cited:
            continue
        sources.update(match['inputSources'])
        result.append(dict(citedEvidenceId=key,citedType=kind,
            companionType='box' if kind=='choice' else 'choice',uncitedDecisionId=other,
            bothDecisionIds=[vc,box],senseRequestId=match['senseRequestId'],
            source=match['source'],observedAt=match['observedAt'],
            recognition=match['recognition'],choiceProbability=match['choiceProbability'],
            modelPredictedIoU=match['modelPredictedIoU'],geometryId=match['geometryId']))
    if result:
        return dict(assertionId=assertion_id,sources=sorted(sources),result=result,
          meaning='Only the cited measurement was linked by this assertion for each pair. Its uncited partner shares the exact request, target and image. A forced box and its predicted overlap cannot establish presence. If a finding uses both, cite bothDecisionIds in evidenceIds. No citations changed.')


def attach(c, result, allowed, asof, known_at):
    """Enrichment cannot invalidate an already committed write or original read."""
    try:
        items = lookup(c,result.get('assertionId'),allowed,asof,known_at)
        if items:
            result['companionMeasurements'] = items
    except (OSError,ImportError,sqlite3.Error,ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError):
        pass
    return result
