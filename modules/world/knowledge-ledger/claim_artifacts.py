"""Authored semantic links to immutable observations. No media access or inference."""
import argparse
import json
import os
import pathlib
import re
import sys
import sqlite3
import time

import knowledge_ledger as k
from claim_corrections import active_clause
from proposal_context import timestamp
from world_entities import CANONICAL

ROLES = ('depicts', 'audible-content', 'supports', 'contradicts', 'context', 'possible-emitter')
SEMANTICS = ('model-consolidation-hypothesis', 'entity-relation-hypothesis')


class ArtifactError(ValueError):
    """Public validation messages, without any sensor data or local paths."""


def grants():
    try:
        names = json.loads(os.environ.get('HOUSEBOT_ALLOWED_SOURCES', '[]'))
    except ValueError:
        return set()
    return {s for s in names if isinstance(s, str) and s} if isinstance(names, list) else set()


def _exists(c):
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='assertion_artifact'").fetchone())


def _schema(c):
    # Do not use executescript here. Its implicit commit would split the proposal.
    c.execute("""CREATE TABLE IF NOT EXISTS assertion_artifact (
        link_id TEXT PRIMARY KEY NOT NULL,
        assertion_id TEXT NOT NULL,
        evidence_id TEXT NOT NULL,
        artifact_id TEXT NOT NULL,
        sense_request_id TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('depicts','audible-content','supports',
                                        'contradicts','context','possible-emitter')),
        target_assertion_id TEXT REFERENCES assertion(id),
        writer_key TEXT NOT NULL,
        recorded_at REAL NOT NULL,
        artifact_kind TEXT NOT NULL,
        sources_json TEXT NOT NULL,
        observed_start REAL NOT NULL,
        observed_end REAL NOT NULL,
        artifact_recorded_at REAL NOT NULL,
        CHECK((role='contradicts')=(target_assertion_id IS NOT NULL)),
        CHECK(assertion_id<>target_assertion_id),
        CHECK(observed_start<=observed_end),
        FOREIGN KEY(assertion_id,evidence_id) REFERENCES assertion_evidence(assertion_id,evidence_id),
        FOREIGN KEY(assertion_id,writer_key) REFERENCES proposal_submission(assertion_id,writer_key)
    )""")
    for column in ('assertion_id','artifact_id','sense_request_id','evidence_id','target_assertion_id'):
        c.execute(f'CREATE INDEX IF NOT EXISTS artifact_by_{column} ON assertion_artifact({column},recorded_at)')


def _valid_id(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}',value) is not None


def _spec(row):
    result = {'artifactId':row['artifact_id'], 'evidenceId':row['evidence_id'], 'role':row['role']}
    if row['target_assertion_id']:
        result['targetAssertionId'] = row['target_assertion_id']
    return result


def _target(c, ref):
    now = time.time()
    active, ids = active_clause(c, now)
    row = c.execute(f"""SELECT a.id FROM assertion a JOIN entity n ON n.id=a.entity_id
        WHERE a.id=? AND n.kind IN (?,?,?) AND a.semantics IN (?,?)
        AND a.valid_from<=? AND a.recorded_at<=? AND {active}""",
        (ref,*CANONICAL,*SEMANTICS,now,now,*ids)).fetchone()
    if row is None:
        raise ArtifactError('contradiction requires a prior active named claim')


def _catalog(c, artifact_id, allowed, need_evidence):
    """Fox owns acquisition and derivation. The ledger stores no media."""
    state = pathlib.Path(os.environ.get('HOUSEBOT_STATE',''))
    if not state.is_absolute() or not state.is_dir():
        raise ArtifactError('sensory artifact state unavailable')
    library = str(pathlib.Path(__file__).resolve().parents[1]/'question-loop-stage')
    if library not in sys.path:
        sys.path.insert(0,library)
    try:
        from sensory_workspace import resolve_artifact,ensure_evidence
        at = time.time()
        options = {'allowed_sources':sorted(allowed),'asof':at,'known_at':at}
        manifest = resolve_artifact(state,artifact_id,**options)
        if manifest['schema']!=1 or manifest['artifactId']!=artifact_id or manifest.get('available') is False:
            raise ValueError('invalid artifact identity')
        sources = set(manifest.get('sources') or [manifest.get('source')])
        if not sources or not sources<=allowed:
            raise ValueError('source not authorized')
        kind, request = manifest['kind'], manifest['senseRequestId']
        if not isinstance(kind,str) or not kind or not _valid_id(request):
            raise ValueError('invalid source descriptor')
        interval = manifest.get('interval') or {}
        start = timestamp(interval.get('startAt') or manifest['observedAt'])
        end = timestamp(interval.get('endAt') or manifest['observedAt'])
        recorded = timestamp(manifest['recordedAt'])
        if end<start or end>at or recorded>at:
            raise ValueError('invalid sensory coverage')
        ids = list(dict.fromkeys(manifest.get('evidenceIds') or []))
        selected = None
        if need_evidence or not any(c.execute('SELECT 1 FROM evidence WHERE id=?',(ref,)).fetchone()
                                    for ref in ids):
            # The descriptor is bounded above. Registering its acquisition is
            # a present write, never a request to backdate new evidence.
            selected = ensure_evidence(c,state,artifact_id,allowed_sources=sorted(allowed),asof=at)
            if not _valid_id(selected) or selected not in ids or not c.in_transaction:
                raise ValueError('invalid acquisition binding')
        return {'kind':kind,'request':request,'sources':sources,'start':start,'end':end,
                'recorded':recorded,'ids':ids,'selected':selected,'artifact':artifact_id,
                'sample':manifest.get('sampleSha256')}
    except (ImportError,OSError) as exc:
        raise ArtifactError('sensory artifact catalog unavailable') from exc
    except (ValueError,KeyError,AttributeError,TypeError) as exc:
        raise ArtifactError('artifact unavailable for this source and time') from exc


def _binding(row, origin):
    """A batch can list sibling questions for different selected images."""
    if row['id'] not in origin['ids']:
        return 0
    if row['source_kind']=='sensory-artifact':
        return 3 if row['source_id']==origin['artifact'] else 0
    if origin['kind'] not in ('image','audio'):
        return 1
    meta = json.loads(row['metadata'])
    frame = meta.get('frame') or meta
    if origin['kind']=='audio':
        audio = frame.get('audioCoverage') or {}
        if audio.get('source') not in origin['sources']:
            return 0
        return int(not origin['sample'] or audio.get('sha256')==origin['sample'])
    views = frame.get('views') or [frame]
    question = meta.get('question') or {}
    index = question.get('imageIndex') if isinstance(question,dict) else None
    # An indexed Box may have received a single selected raster even when
    # its original batch index was not zero.
    if index is not None and len(views)>1:
        if type(index) is not int or not 0<=index<len(views):
            return 0
        views = [views[index]]
    for view in views:
        if view.get('source') not in origin['sources']:
            continue
        if origin['sample'] and view.get('sha256')!=origin['sample']:
            continue
        when = view.get('observedAt') or meta.get('targetObservedAt') or row['observed_at']
        if timestamp(when)==origin['end']:
            return 2 if index is not None else 1
    return 0


def _decision_alias(c,key,allowed):
    """Resolve only an exact, registered decision alias to its typed result.

    Do not choose an image, a group member, a nearby mask or an uncited
    sibling. Keep subsequent role, source, time and pairing checks unchanged.
    """
    row=c.execute("""SELECT id,source_id,receipt_sha FROM evidence
        WHERE source_kind='decision_evidence' AND (id=? OR source_id=?)""",(key,key)).fetchall()
    if len(row)!=1:return key
    eid,native,sha=row[0]
    try:
        state=pathlib.Path(os.environ.get('HOUSEBOT_STATE',''))
        if not state.is_absolute():return key
        library=str(pathlib.Path(__file__).resolve().parents[1]/'question-loop-stage')
        if library not in sys.path:sys.path.insert(0,library)
        import sensory_workspace as ws
        now=time.time()
        with ws.connection(state) as con:
            con.execute('BEGIN')
            if con.execute('select 1 from artifacts where id=?',(key,)).fetchone():return key
            item=ws._artifact(con,key,sorted(allowed),now,now)
            group=ws._request(con,item['senseRequestId'],sorted(allowed),now,now)
        if (item['kind']not in ('choice','box','noul','score','temporal_grounding')or
            item['payload'].get('decisionEvidenceId')!=native or eid not in item.get('evidenceIds',[])or
            group['kind']!='ask_decision'or item['artifactId']not in group['artifactIds']):return key
        from legacy_reference import _native
        rec=_native(native)
        if (not rec or k.digest(rec)!=sha or k.digest(['decision_evidence',native,sha])!=eid or
            item['payload'].get('answer')!=rec.get('answer')):return key
        return item['artifactId']
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,ImportError,sqlite3.Error):
        return key


def prepare(c, specs, citations):
    """Normalize link citations before hashing. Never choose by proximity."""
    from knowledge_relations import resolve_evidence
    if not isinstance(specs, list) or not specs:
        raise ArtifactError('supply explicit artifact links or omit the field')
    allowed = grants()
    if not allowed:
        raise ArtifactError('no sensory sources authorized')
    # Normalize the selector before computing the idempotent claim form.
    specs=[{**v,'artifactId':_decision_alias(c,v['artifactId'],allowed)}
           if isinstance(v,dict)and _valid_id(v.get('artifactId'))else v for v in specs]
    canon, origins, catalog = {}, {}, {}
    implicit = {s.get('artifactId') for s in specs if isinstance(s,dict)
                and 'evidenceId' not in s and _valid_id(s.get('artifactId'))}
    for value in specs:
        if not isinstance(value,dict) or set(value)-{'evidenceId','artifactId','role','targetAssertionId'}:
            raise ArtifactError('invalid artifact link fields')
        artifact, ref, role = value.get('artifactId'), value.get('evidenceId'), value.get('role')
        if not _valid_id(artifact) or role not in ROLES:
            raise ArtifactError('supply an exact sensory artifact identifier and valid role')
        if 'evidenceId' in value and not _valid_id(ref):
            raise ArtifactError('supply an exact artifact evidence identifier')
        if artifact not in catalog:
            catalog[artifact] = _catalog(c,artifact,allowed,artifact in implicit)
        origin = catalog[artifact]
        if ref:
            row = resolve_evidence(c,[ref])[0]
        else:
            # Prefer an eligible citation the caller already selected, then
            # a targeted measurement over a general multi-image judgment.
            offered = c.execute('SELECT * FROM evidence WHERE id IN (SELECT value FROM json_each(?))',
                                (k.enc(origin['ids']),)).fetchall()
            def priority(candidate):
                score = _binding(candidate,origin)
                return (score>0,candidate['id'] in citations,score,
                        candidate['id']==origin['selected'],candidate['id'])
            row = max(offered,key=priority,default=None)
        if row is None or not _binding(row,origin):
            raise ArtifactError('artifact is not bound to the cited evidence')
        entry = {'artifactId':artifact, 'evidenceId':row['id'], 'role':role}
        origins[row['id'],artifact] = origin
        if role == 'contradicts':
            target = value.get('targetAssertionId')
            if not _valid_id(target):
                raise ArtifactError('contradiction requires a prior target assertion identifier')
            _target(c,target)
            entry['targetAssertionId'] = target
        elif 'targetAssertionId' in value:
            raise ArtifactError('a target assertion is only valid for a contradiction')
        canon[k.enc(entry)] = entry
    return [canon[s] for s in sorted(canon)], origins


def stored(c, assertion_id):
    if not _exists(c):
        return []
    return c.execute('SELECT * FROM assertion_artifact WHERE assertion_id=? ORDER BY link_id',
                     (assertion_id,)).fetchall()


def matches(c, assertion_id, specs):
    return sorted(k.enc(_spec(row)) for row in stored(c,assertion_id)) == sorted(k.enc(s) for s in specs)


def append(c, assertion_id, specs, origins, actor):
    """After the ordinary assertion, citations and submission, before commit."""
    if not c.in_transaction:
        raise RuntimeError('artifact link requires an open proposal transaction')
    _schema(c)
    writer = k.digest(actor)
    for spec in specs:
        eid, aid = spec['evidenceId'], spec['artifactId']
        origin = origins[eid,aid]
        fields = (origin['request'],origin['kind'],k.enc(sorted(origin['sources'])),origin['start'],origin['end'],
                  origin['recorded'])
        link = k.digest(['assertion-artifact-v1',assertion_id,spec])
        c.execute("""INSERT INTO assertion_artifact(
            link_id,assertion_id,evidence_id,artifact_id,role,target_assertion_id,
            writer_key,recorded_at,sense_request_id,artifact_kind,sources_json,observed_start,observed_end,artifact_recorded_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(link_id) DO NOTHING""",
            (link,assertion_id,eid,aid,spec['role'],spec.get('targetAssertionId'),
             writer,time.time(),*fields))
        saved = c.execute("""SELECT sense_request_id,artifact_kind,sources_json,observed_start,observed_end,
            artifact_recorded_at FROM assertion_artifact WHERE link_id=?""",(link,)).fetchone()
        if saved is None or tuple(saved)!=fields:
            raise ArtifactError('artifact origin changed')
    if not matches(c,assertion_id,specs):
        raise ArtifactError('stored artifact links differ from proposal')


def _rows(c, at, known, args, *, ids=None, history=False):
    """Filter before paging, including source grants and both time axes."""
    allowed = grants()
    if not allowed or not _exists(c):
        return
    current, params = active_clause(c,known)
    target_live, target_args = active_clause(c,known,'other')
    clauses = ['a.valid_from<=?', 'a.recorded_at<=?', 'e.observed_at<=?', 'e.recorded_at<=?',
               'l.observed_end<=?', 'l.artifact_recorded_at<=?', 'l.recorded_at<=?',
               '(l.target_assertion_id IS NULL OR (other.valid_from<=? AND other.recorded_at<=?))',
               '''NOT EXISTS(SELECT 1 FROM json_each(l.sources_json) src
                  WHERE src.value NOT IN (SELECT value FROM json_each(?)))''']
    values = [at,known,at,known,at,known,known,at,known,k.enc(sorted(allowed))]
    if ids is not None:
        clauses.append('l.assertion_id IN (SELECT value FROM json_each(?))')
        values.append(k.enc(sorted(ids)))
    for key,column in (('artifactId','artifact_id'),('senseRequestId','sense_request_id'),('assertionId','assertion_id'),
                       ('targetAssertionId','target_assertion_id'),('role','role')):
        if key in args:
            clauses.append(f'l.{column}=?')
            values.append(args[key])
    if 'evidenceId' in args:
        clauses.append("(e.id=? OR (e.source_kind='decision_evidence' AND e.source_id=?))")
        values.extend([args['evidenceId']]*2)
    target = "CASE WHEN a.semantics='entity-relation-hypothesis' THEN json_extract(a.value_json,'$.targetEntity') END"
    if 'entityId' in args:
        clauses.append(f'(a.entity_id=? OR {target}=?)')
        values.extend([args['entityId']]*2)
    if 'source' in args:
        clauses.append('EXISTS (SELECT 1 FROM json_each(l.sources_json) WHERE value=?)')
        values.append(args['source'])
    if not history:
        clauses.append('('+current+')')
        values.extend(params)
    query = f"""SELECT l.*, a.entity_id, a.predicate, a.scope, {target} AS peer,
        p.actor_json,
        ({current}) AS claim_active, ({target_live}) AS target_active
        FROM assertion_artifact l
        JOIN assertion a ON a.id=l.assertion_id
        JOIN evidence e ON e.id=l.evidence_id
        JOIN proposal_submission p ON p.assertion_id=l.assertion_id AND p.writer_key=l.writer_key
        LEFT JOIN assertion other ON other.id=l.target_assertion_id
        WHERE {' AND '.join(clauses)}
        ORDER BY l.recorded_at DESC,l.link_id"""
    for row in c.execute(query,(*params,*target_args,*values)):
        record = {**_spec(row), 'linkId':row['link_id'], 'assertionId':row['assertion_id'],
                  'entityId':row['entity_id'], 'predicate':row['predicate'], 'scope':row['scope'],
                  'senseRequestId':row['sense_request_id'],'artifactKind':row['artifact_kind'],
                  'sources':json.loads(row['sources_json']),
                  'observedAt':k.iso(row['observed_end']),
                  'coverage':{'startAt':k.iso(row['observed_start']), 'endAt':k.iso(row['observed_end'])},
                  'artifactRecordedAt':k.iso(row['artifact_recorded_at']),
                  'recordedAt':k.iso(row['recorded_at']), 'active':bool(row['claim_active']),
                  'status':'hypothesis'}
        writer = json.loads(row['actor_json'])
        if isinstance(writer,dict):
            record['actorContext'] = {f:writer[f] for f in ('agent','kind','run') if f in writer}
        if row['peer']:
            record['relationTarget'] = row['peer']
        if row['target_assertion_id']:
            record['targetActive'] = bool(row['target_active'])
        yield record


def attach(c, items, at, known, *, history=False):
    """Annotate only items selected by the caller. No implicit entity assignment."""
    if not items or not grants() or not _exists(c):
        return
    owners = {(item.get('id') or item.get('assertionId')):item for item in items}
    for link in _rows(c, at, known, {}, ids=owners, history=history):
        owners[link['assertionId']].setdefault('artifactLinks',[]).append(link)


def page(c, args, asof, limit):
    at = timestamp(asof)
    known = timestamp(args['knownAt']) if args.get('knownAt') else time.time()
    offset = args.get('offset',0)
    if type(offset) is not int or offset<0 or type(limit) is not int or limit<1:
        raise ArtifactError('invalid artifact link page')
    if set(args)-{'kind','entityId','artifactId','senseRequestId','assertionId','evidenceId','targetAssertionId',
                  'role','source','offset','limit','asof','knownAt','includeCorrected'}:
        raise ArtifactError('unsupported artifact link filter')
    if 'role' in args and args['role'] not in ROLES:
        raise ArtifactError('unknown artifact role')
    for field in ('artifactId','senseRequestId','assertionId','evidenceId','targetAssertionId'):
        if field in args and not _valid_id(args[field]):
            raise ArtifactError('invalid artifact link identifier')
    if 'entityId' in args and not isinstance(args['entityId'],str):
        raise ArtifactError('use an exact entity identifier')
    if not grants():
        raise ArtifactError('no sensory sources authorized')
    results = []
    total = 0
    for row in _rows(c,at,known,args,history=args.get('includeCorrected') is True):
        if offset<=total<offset+limit:
            results.append(row)
        total+=1
    more = offset+len(results)<total
    cursor = {**args,'kind':'artifact-links','asof':k.iso(at),'knownAt':k.iso(known),
              'offset':offset+limit,'limit':limit} if more else None
    return {'kind':'artifact-links','status':'ok','asof':k.iso(at),'knownAt':k.iso(known),
            'result':results,'offset':offset,'total':total,'hasMore':more,
            'nextOffset':offset+limit if more else None,'nextPage':cursor,
            'note':'Sources identify recording inputs. Depictions, contents and possible emitters are hypotheses. Evidence links do not verify identity, continuity or physical origin.'}


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--db',required=True,type=pathlib.Path)
    parser.add_argument('--args',required=True)
    cmd = parser.parse_args()
    c = None
    try:
        args = json.loads(cmd.args)
        c = k.ro(cmd.db)
        c.execute('BEGIN')
        print(k.enc(page(c,args,args.get('asof') or time.time(),args.get('limit',8))))
    except Exception as exc:
        msg = {'status':'error','error':type(exc).__name__,'code':'artifact-link-lookup-failed'}
        if isinstance(exc,ArtifactError):
            msg['reason'] = str(exc)
        print(k.enc(msg))
        sys.exit(1)
    finally:
        if c is not None:
            c.close()


if __name__ == '__main__':
    main()
