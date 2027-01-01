"""Provenance of a pin submission is distinct from who acquired its evidence."""
import json
import time
import knowledge_ledger as k


def _table(c, name):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone()


def submit(c, result, args, actor):
    """Part of the pin transaction. Anonymous legacy writers stay unassigned."""
    from world_entities import note_registration
    note_registration(c,result['entityId'],basis='placement-submission')
    revision=result['revisionId']
    if not isinstance(actor,dict) or not isinstance(actor.get('agent'),str) or not actor['agent'].strip():
        return None
    c.execute("""CREATE TABLE IF NOT EXISTS placement_submission(
        submission_id TEXT PRIMARY KEY NOT NULL,
        revision_id TEXT NOT NULL REFERENCES assertion(id),
        actor_json TEXT NOT NULL,
        recorded_at REAL NOT NULL,
        revises_id TEXT REFERENCES assertion(id))""")
    c.execute('CREATE INDEX IF NOT EXISTS placement_by_revision ON placement_submission(revision_id,recorded_at)')
    prior=args.get('revises')
    if prior==revision:
        prior=None
    ident=k.digest(['placement-submission',revision,actor,prior])
    c.execute("""INSERT OR IGNORE INTO placement_submission
        (submission_id,revision_id,actor_json,recorded_at,revises_id) VALUES(?,?,?,?,?)""",
        (ident,revision,k.enc(actor),time.time(),prior))
    return ident


def record_revision(c,new,prior):
    """A new revision edge can be filed later than either of its endpoints."""
    cursor=c.execute("INSERT OR IGNORE INTO relation VALUES(?,?,'revises-spatial-pin')",(new,prior))
    if cursor.rowcount!=1:
        return
    c.execute("""CREATE TABLE IF NOT EXISTS placement_revision_time(
        source_id TEXT NOT NULL REFERENCES assertion(id),
        target_id TEXT NOT NULL REFERENCES assertion(id),
        recorded_at REAL NOT NULL,
        PRIMARY KEY(source_id,target_id))""")
    c.execute('INSERT INTO placement_revision_time VALUES(?,?,?)',(new,prior,time.time()))


def visible_prior(c,rows,known):
    ids={a['id'] for a in rows}
    if not ids:
        return set()
    dated=_table(c,'placement_revision_time')
    # The old relation table had no dates. Retain its legacy visibility policy
    # when both claims are visible, without inventing a filing timestamp.
    join='LEFT JOIN placement_revision_time t ON t.source_id=r.source_id AND t.target_id=r.target_id' if dated else ''
    cutoff=' AND (t.recorded_at IS NULL OR t.recorded_at<=?)' if dated else ''
    return {prior for source,prior in c.execute(
        f"""SELECT r.source_id,r.target_id FROM relation r {join}
            WHERE r.kind='revises-spatial-pin' AND r.source_id IN (SELECT value FROM json_each(?)){cutoff}""",
        (k.enc(sorted(ids)),known) if dated else (k.enc(sorted(ids)),)) if prior in ids}


def attach(c,rows,at,known):
    visible={a['id']:a for a in rows if a['semantics']=='named-spatial-pin'}
    if not visible or not _table(c,'placement_submission'):
        return
    for ref,actor,when,prior in c.execute("""SELECT s.revision_id,s.actor_json,s.recorded_at,
            CASE WHEN p.valid_from<=? AND p.recorded_at<=? THEN s.revises_id END
            FROM placement_submission s LEFT JOIN assertion p ON p.id=s.revises_id
            WHERE s.revision_id IN (SELECT value FROM json_each(?)) AND s.recorded_at<=?
            ORDER BY s.recorded_at,s.submission_id""",(at,known,k.enc(list(visible)),known)):
        visible[ref].setdefault('placementSubmissions',[]).append({
            'actorContext':json.loads(actor),'recordedAt':k.iso(when),**({'revises':prior} if prior else {})})


def check(path, result, args, actor, submission):
    """Confirm committed IDs and links from another connection. No new measurements."""
    ref=result['revisionId']
    read={'kind':'assertion','assertionId':ref}
    c=None
    try:
        c=k.ro(path)
        c.execute('BEGIN')
        row=c.execute("""SELECT a.entity_id,a.value_json,a.valid_from,a.recorded_at,n.label
            FROM assertion a JOIN entity n ON n.id=a.entity_id
            WHERE a.id=? AND a.semantics='named-spatial-pin'""",(ref,)).fetchone()
        if not row:
            return {'status':'missing','read':read}
        value=json.loads(row[1])
        links={(r[0],r[1]) for r in c.execute("""SELECT e.source_kind,e.source_id FROM assertion_evidence x
            JOIN evidence e ON e.id=x.evidence_id WHERE x.assertion_id=?""",(ref,))}
        expected={('decision_evidence',ident) for ident in args.get('decisionEvidenceIds',[])}
        if result.get('sensoryArtifactId'):
            if args.get('geometryId')!=result['sensoryArtifactId']:
                return {'status':'mismatch','read':read,'scope':'Original mask reference differs from the supplied geometry'}
            expected.add(('sensory-artifact',args['geometryId']))
        if args.get('geometryReceiptId'):
            expected.add(('spatial-geometry-receipt',args['geometryReceiptId']))
        if args.get('mapEntity'):
            expected.add(('world-map-snapshot',args['mapEntity']))
        ok=(links==expected and row[0]==result['entityId']==result['pinId'] and row[4]==value['name']
            and value['geometry']['centerXYZ']==result['approximateCenterXYZ']
            and value['geometry']['type']==result['geometryType'] and row[0]==args.get('entityId',row[0]))
        if 'radius' in args:
            uncertainty=value['geometry'].get('locationUncertainty')
            ok=ok and isinstance(uncertainty,dict) and uncertainty==result.get('locationUncertainty')
            ok=ok and uncertainty.get('radius')==args['radius'] and uncertainty.get('unit')==args.get('radiusUnit','map')
            if value['geometry'].get('radiusKind')=='location-estimate':
                ok=ok and value['geometry'].get('radius')==uncertainty.get('mapRadius')==result.get('radius')
        prior=args.get('revises')
        if prior and prior!=ref:
            ok=ok and bool(c.execute("SELECT 1 FROM relation WHERE source_id=? AND target_id=? AND kind='revises-spatial-pin'",
                                   (ref,prior)).fetchone())
        if submission:
            ok=ok and bool(c.execute("""SELECT 1 FROM placement_submission
                WHERE submission_id=? AND revision_id=? AND actor_json=? AND revises_id IS ?""",
                (submission,ref,k.enc(actor),prior if prior!=ref else None)).fetchone())
        return {'status':'matched' if ok else 'mismatch','read':read,'observedThrough':k.iso(row[2]),
                'recordedAt':k.iso(row[3]),'citationCount':len(links),'writerRecorded':submission is not None,
                'scope':'Stored revision, entity, coordinates and evidence links. Physical identity, placement accuracy and current visibility remain unverified.'}
    except Exception:
        return {'status':'unavailable','read':read}
    finally:
        if c is not None:
            c.close()
