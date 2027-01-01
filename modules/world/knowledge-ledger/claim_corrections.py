"""Explicit corrections to evidence-backed named claims, independent of observation time."""
import json
import re
import time

import knowledge_ledger as k
from proposal_context import timestamp
from world_entities import CANONICAL


class CorrectionError(ValueError):
    """Public, fixed messages suitable for the proposal adapter."""


_CREATE = """
CREATE TABLE IF NOT EXISTS claim_correction (
    prior_id TEXT PRIMARY KEY NOT NULL REFERENCES assertion(id),
    replacement_id TEXT NOT NULL REFERENCES assertion(id),
    writer_key TEXT NOT NULL,
    origin_json TEXT NOT NULL,
    recorded_at REAL NOT NULL,
    CHECK (prior_id <> replacement_id),
    FOREIGN KEY (replacement_id, writer_key)
        REFERENCES proposal_submission(assertion_id, writer_key)
)
"""


def _exists(c):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='claim_correction'").fetchone()


def _named_claim(c, ident):
    if not isinstance(ident, str) or not re.fullmatch('[0-9a-f]{64}', ident):
        raise CorrectionError('expected an exact assertion identifier')
    row = c.execute("""
        SELECT a.recorded_at, subject.kind, a.semantics, target.kind
        FROM assertion a JOIN entity subject ON subject.id=a.entity_id
        LEFT JOIN entity target ON target.id=json_extract(a.value_json,'$.targetEntity')
        WHERE a.id=? AND a.status='proposed'
          AND a.semantics IN ('model-consolidation-hypothesis','entity-relation-hypothesis')
    """, (ident,)).fetchone()
    if (not row or row[1] not in CANONICAL or
            (row[2] == 'entity-relation-hypothesis' and row[3] not in CANONICAL)):
        raise CorrectionError('corrections require named property or relationship proposals')
    return row[0]


def record_correction(c, prior_id, replacement_id, actor, *, declaration=None):
    """Call after recording the replacement submission in the same BEGIN IMMEDIATE."""
    if not c.in_transaction:
        raise RuntimeError('a proposal transaction is required')
    if not isinstance(actor, dict) or not isinstance(actor.get('agent'), str) or not actor['agent'].strip():
        raise CorrectionError('the correction requires an attributed writer')
    if prior_id == replacement_id:
        raise CorrectionError('a correction must replace a different assertion')
    old_at = _named_claim(c, prior_id)
    new_at = _named_claim(c, replacement_id)
    from claim_withdrawals import withdrawn
    if withdrawn(c,prior_id) or withdrawn(c,replacement_id):
        raise CorrectionError('a withdrawn claim cannot serve as either side of a correction')
    writer = k.digest(actor)
    submission = c.execute("""
        SELECT recorded_at FROM proposal_submission WHERE assertion_id=? AND writer_key=?
    """, (replacement_id, writer)).fetchone()
    if not submission:
        raise CorrectionError('the replacement must have a submission from this writer')

    c.execute(_CREATE)
    old = c.execute('SELECT replacement_id, recorded_at FROM claim_correction WHERE prior_id=?',
                    (prior_id,)).fetchone()
    successor = c.execute('SELECT replacement_id FROM claim_correction WHERE prior_id=?',
                          (replacement_id,)).fetchone()
    if old:
        if old[0] != replacement_id:
            raise CorrectionError('prior assertion was already corrected')
        recorded = old[1]
    else:
        # A new edge always points to a terminal claim. No cycles or stale forks.
        if successor:
            raise CorrectionError('replacement assertion was already corrected')
        recorded = max(time.time(), old_at, new_at, submission[0])
        origin = declaration or {'kind':'direct-proposal'}
        c.execute('INSERT INTO claim_correction(prior_id,replacement_id,writer_key,recorded_at,origin_json) VALUES(?,?,?,?,?)',
                  (prior_id, replacement_id, writer, recorded, k.enc(origin)))
    return {'correctsAssertionId': prior_id, 'replacementAssertionId': replacement_id,
            'recordedAt': k.iso(recorded), 'duplicate': bool(old),
            'replacementCorrectedBy': successor[0] if successor else None}


def active_clause(c, known_at, alias='a'):
    """SQL and bound parameters for the live projection, before ranking or pagination."""
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', alias):
        raise ValueError('invalid assertion alias')
    from claim_withdrawals import exists
    clauses=[]
    if _exists(c):
        clauses.append(f'NOT EXISTS (SELECT 1 FROM claim_correction cc '
                       f'WHERE cc.prior_id={alias}.id AND cc.recorded_at<=?)')
    if exists(c):
        clauses.append(f'NOT EXISTS (SELECT 1 FROM claim_withdrawal cw '
                       f'WHERE cw.assertion_id={alias}.id AND cw.recorded_at<=?)')
    return (' AND '.join(clauses) or '1', (timestamp(known_at),)*len(clauses))


def history_marks(c, asof, known_at):
    """Map visible prior IDs to revision metadata, preserving both cutoffs."""
    from claim_withdrawals import history
    at, known = timestamp(asof), timestamp(known_at)
    marks=history(c,at,known)
    if not _exists(c):
        return marks
    rows = c.execute("""
        SELECT cc.prior_id, CASE WHEN replacement.valid_from<=? THEN cc.replacement_id END,
               cc.recorded_at, p.actor_json, cc.origin_json
        FROM claim_correction cc JOIN assertion original ON original.id=cc.prior_id
        JOIN assertion replacement ON replacement.id=cc.replacement_id
        JOIN proposal_submission p ON p.assertion_id=cc.replacement_id AND p.writer_key=cc.writer_key
        WHERE cc.recorded_at<=? AND original.valid_from<=?
    """, (at, known, at))
    corrected={old: {'correctedByAssertionId': new, 'recordedAt': k.iso(when),
                  'actorContext': json.loads(actor), 'origin': json.loads(origin)}
            for old, new, when, actor, origin in rows}
    return {**corrected,**marks}
