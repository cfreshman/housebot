"""Shared observation and forecast semantics for knowledge proposals.

The evidence rows are authoritative. Preserve individual source samples,
the assertion time and the writer's knowledge time as separate quantities.
"""
import json
import math
import time

import knowledge_ledger as k


def timestamp(value):
    t = k.stamp(value)
    if not math.isfinite(t):
        raise ValueError('invalid time')
    return t


def samples(row, *, metadata=None):
    """Return recorded source windows, including disjoint camera observations."""
    if metadata is None:
        metadata = json.loads(row['metadata'] or '{}')
    if metadata.get('kind') in ('audio','sound-change'):
        from evidence_acoustics import inspect as acoustic_view
        measured=acoustic_view(row,metadata)
        if measured:
            return [(measured['source'],timestamp(measured['startAt']),timestamp(measured['endAt']))]
    frame = metadata.get('frame') or metadata
    views = frame.get('views') or []
    question = metadata.get('question')
    index = question.get('imageIndex') if isinstance(question, dict) else None
    if type(index) is int and 0 <= index < len(views):
        views = [views[index]]
    spans = []
    for v in views:
        if isinstance(v, dict) and v.get('observedAt'):
            t = timestamp(v['observedAt'])
            spans.append((v.get('source'), t, t))
    audio = frame.get('audioCoverage') or {}
    if audio.get('actualStartAt') and audio.get('actualEndAt'):
        spans.append((audio.get('source') or 'audio', timestamp(audio['actualStartAt']),
                      timestamp(audio['actualEndAt'])))
    if not spans:
        t = float(row['observed_at'])
        spans.append((frame.get('source'), t, t))
    return spans


def change_window(spec, rows):
    """Attach a reported transition to the delivered interval of one source.
    This annotates a component of the observation. It is not a state expiry.
    """
    if not isinstance(spec,dict) or spec.get('kind') not in ('start','end','change'):
        raise ValueError('choose a start or end or change')
    what=spec.get('description')
    if not isinstance(what,str) or not what.strip():
        raise ValueError('describe what changed')
    ref=spec.get('evidenceId')
    choices=[r for r in rows if ref is None or ref==r['id'] or (
        r['source_kind']=='decision_evidence' and ref==r['source_id'])]
    if len(choices)!=1:
        raise ValueError('select one cited receipt for this change')
    ev=choices[0]
    grouped={}
    for source,a,b in samples(ev):
        if source and (not spec.get('source') or spec['source']==source):
            grouped.setdefault(source,[]).append((a,b))
    windows={}
    for source,spans in grouped.items():
        lo=min(a for a,b in spans)
        hi=max(b for a,b in spans)
        if hi>lo:
            windows[source]=(lo,hi,'sampled-frames' if all(a==b for a,b in spans) else 'audio-window')
    if len(windows)!=1 or len(grouped)!=1:
        raise ValueError('select a single source with a delivered interval for this change')
    source,(first,last,basis)=next(iter(windows.items()))
    from evidence_acoustics import inspect as acoustic_view
    reading=acoustic_view(ev,json.loads(ev['metadata']))
    marker=(reading or {}).get('marker')
    return {'kind':spec['kind'],'description':what.strip(),'source':source,'evidenceId':ev['id'],
            **({'nominalMarker':marker} if marker else {}),
            'windowStartAt':k.iso(first),'windowEndAt':k.iso(last),'basis':basis,
            'precision':'Reported within sampled window. Exact transition time unknown.'}


def cited_endpoint(spec, rows, ended):
    """Bind the writer's rationale to a sample at this time, not the clip alone."""
    if ended is None or not isinstance(spec,dict) or not isinstance(spec.get('description'),str) or not spec['description'].strip():
        raise ValueError('describe the observed ending and supply its time')
    ref=spec.get('evidenceId')
    candidates=set()
    for r in rows:
        if ref is not None and ref!=r['id'] and not (r['source_kind']=='decision_evidence' and ref==r['source_id']):
            continue
        for source,lo,hi in samples(r):
            if source and (not spec.get('source') or source==spec['source']) and lo-.002<=ended<=hi+.002:
                candidates.add((r['id'],source))
    if len(candidates)!=1:
        raise ValueError('select one cited receipt and source covering the end time')
    ident,source=candidates.pop()
    return {'description':spec['description'].strip(),'evidenceId':ident,'source':source}


def end_view(observation,at):
    """The writer may have supplied the last sample time without stating what ended."""
    ended=observation.get('observedEndAt')
    if not ended or timestamp(ended)>at:
        return {}
    if observation.get('endEvidence'):
        return {'observedEndAt':ended,'endEvidence':observation['endEvidence']}
    return {'reportedEndAt':ended,'endEvidenceStatus':'No ending was described separately. Check the cited evidence before using this as a state change.'}


def timing(args, rows):
    spans = [span for row in rows for span in samples(row)]
    earliest = min(lo for _, lo, hi in spans)
    latest = max(hi for _, lo, hi in spans)
    requested = args.get('observedRange')
    start, end = ((timestamp(requested['startAt']), timestamp(requested['endAt']))
                  if requested is not None else (earliest, latest))

    def supported(t):
        # Preserve the ledger's 2 ms tolerance for timestamp rounding.
        return any(lo - .002 <= t <= hi + .002 for _, lo, hi in spans)

    if end < start or not supported(start) or not supported(end):
        raise ValueError('observation endpoint not covered by the cited samples')
    ended = args.get('observedEndAt')
    if ended is not None:
        ended = timestamp(ended)
        if not start - .002 <= ended <= end + .002 or not supported(ended):
            raise ValueError('observed end outside the cited samples')
    basis=cited_endpoint(args['endEvidence'],rows,ended) if 'endEvidence' in args else None
    duration, expiry = args.get('expectedDurationSeconds'), args.get('expectedExpiryAt')
    if duration is not None and expiry is not None:
        raise ValueError('choose expected duration or expiry')
    if duration is not None:
        if type(duration) not in (int, float) or not math.isfinite(duration) or duration <= 0:
            raise ValueError('invalid forecast duration')
        expires = end + duration
    else:
        expires = timestamp(expiry) if expiry is not None else None
    if expires is not None and expires < end:
        raise ValueError('forecast expiry precedes observation')
    expectation=args.get('expectation')
    if expectation is not None:
        if not isinstance(expectation,dict) or set(expectation)!={'prediction','basis'} or not all(
                isinstance(field,str) and field.strip() for field in expectation.values()):
            raise ValueError('expectation requires a prediction and basis')
        expectation={key:value.strip() for key,value in expectation.items()}
    forecast = {
        'kind': ('estimated-expiry' if expires is not None else
                 'conditional' if expectation else
                 'not-applicable-observed-end' if basis else 'unestimated'),
        **({'expectation':expectation} if expectation else {}),
        'estimateMadeAt': k.iso(time.time()) if expires is not None or expectation else None,
        'durationBasis': 'last-observation',
        'expectedExpiryAt': k.iso(expires) if expires is not None else None,
        'expectedExpiryUnix': expires,
        'estimatedDurationSeconds': expires - end if expires is not None else None,
    }
    from open_questions import question_fields
    change=change_window(args['observedChange'],rows) if 'observedChange' in args else None
    if change and (timestamp(change['windowStartAt'])<start-.002 or timestamp(change['windowEndAt'])>end+.002):
        raise ValueError('the change window must lie within the selected observation range')
    return {
        **question_fields(args),
        **({'endEvidence':basis} if basis else {}),
        **({'observedChange':change} if change else {}),
        'observedRange': {'startAt': k.iso(start), 'endAt': k.iso(end),
                          'startUnix': start, 'endUnix': end},
        'observedEndAt': k.iso(ended) if ended is not None else None,
        'forecast': forecast,
        'coverage': 'Bounds of cited observations only. Gaps may exist.',
    }


def time_view(observation, sample_end, at):
    """Interpret forecasts at a given time without changing stored records."""
    forecast = observation.get('forecast') or {}
    expiry = forecast.get('expectedExpiryUnix')
    end_fields=end_view(observation,at)
    if 'observedEndAt' in end_fields:
        state = 'end-observed'
    elif expiry is None and forecast.get('expectation'):
        state = 'conditional'
    elif expiry is None:
        # Older writers labeled omitted forecasts "indefinite". No lifetime
        # was actually supplied. Preserve that original label in the record.
        state = 'unestimated'
    elif at >= expiry:
        state = 'forecast-elapsed'
    else:
        state = 'within-forecast'
    return {
        **({'observedChange':observation['observedChange']} if observation.get('observedChange') else {}),
        'state':state, 'lastObservationAt':k.iso(sample_end),
        **({'expectation':forecast['expectation']} if forecast.get('expectation') else {}),
        'sampleAgeSeconds':round(at-sample_end,3),
        'expectedExpiryAt':forecast.get('expectedExpiryAt'),
        'observedEndAt':None, **end_fields,
    }


def proposal_key(args, observation):
    # Retry identity excludes submission time and author. A changed value or
    # a different set of evidence is a separate proposal, even at the same time.
    fields=['proposal-v2', args['entity'], args.get('relationTarget'),
                     args['predicate'], args['scope'], args.get('value'),
                     observation['observedRange'], observation['observedEndAt'],
                     observation['forecast']['expectedExpiryUnix'],
                     sorted(set(args['evidenceIds']))]
    if observation['forecast'].get('expectation'):
        fields.append(observation['forecast']['expectation'])
    if observation.get('observedChange'):
        fields.append({'observedChange':observation['observedChange']})
    for key in ('openQuestion','resolvesQuestionId','endEvidence'):
        if key in observation:
            fields.append({key:observation[key]})
    # Only explicitly bound proposals have this component. Keep preexisting
    # proposal keys intact. The bridge retains the frozen origin separately.
    if args.get('artifactLinks'):
        fields.append({'artifactLinks':args['artifactLinks']})
    return k.digest(fields)


def record_submission(c, ident, actor, observation):
    # Additive and transactional on the existing proposal connection. No
    # retrospective attribution from an evidence producer to an assertion.
    c.execute("""CREATE TABLE IF NOT EXISTS proposal_submission(
        assertion_id TEXT NOT NULL REFERENCES assertion(id),
        writer_key TEXT NOT NULL, recorded_at REAL NOT NULL,
        actor_json TEXT NOT NULL, timing_json TEXT NOT NULL,
        PRIMARY KEY(assertion_id, writer_key))""")
    c.execute("INSERT OR IGNORE INTO proposal_submission VALUES(?,?,?,?,?)",
              (ident, k.digest(actor), time.time(), k.enc(actor), k.enc(observation)))


def read_submissions(c, claims, known):
    if not claims or not c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='proposal_submission'"
    ).fetchone():
        return
    for claim in claims:
        if claim['semantics'] not in ('model-consolidation-hypothesis', 'entity-relation-hypothesis'):
            continue
        submissions = c.execute("""SELECT actor_json,timing_json,recorded_at
            FROM proposal_submission WHERE assertion_id=? AND recorded_at<=?
            ORDER BY recorded_at,writer_key""", (claim['id'], known)).fetchall()
        if submissions:
            claim['observation'] = json.loads(submissions[0]['timing_json'])
            claim['submissions'] = [
                {'actorContext': json.loads(s['actor_json']), 'recordedAt': k.iso(s['recorded_at'])}
                for s in submissions
            ]
