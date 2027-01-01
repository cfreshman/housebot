"""Canonical physical and nonphysical entities in the existing shared entity collection."""
import argparse,json,pathlib,sqlite3,time
import knowledge_ledger as k
KINDS={'physical':'physical-entity','nonphysical':'nonphysical-entity'}
CANONICAL=('physical-entity','nonphysical-entity','spatial-pin')
def key(v):
    if not isinstance(v,str) or not 1<=len(v.strip())<=120:raise ValueError('entity name required')
    return ' '.join(v.casefold().split())
def entity_type(row):return 'nonphysical' if row['kind']=='nonphysical-entity' else 'physical'
def lookup(c,name,kind=None):
    exact=c.execute('SELECT id,label,kind FROM entity WHERE id=?',(name,)).fetchone()
    if exact and exact['kind'] in CANONICAL and (kind is None or entity_type(exact)==kind):return [exact]
    needle=key(name);return [x for x in c.execute("SELECT id,label,kind FROM entity WHERE kind IN ('physical-entity','nonphysical-entity','spatial-pin') ORDER BY label,id") if key(x['label'])==needle and (kind is None or entity_type(x)==kind)]
def resolve_id(c,name,kind=None):
    rows=lookup(c,name,kind)
    if len(rows)>1:raise ValueError('ambiguous entity name; use entity ID from get_knowledge entities')
    return rows[0]['id'] if rows else None
def public(c,row):
    n=c.execute("SELECT COUNT(*) FROM assertion WHERE entity_id=? AND semantics='named-spatial-pin'",(row['id'],)).fetchone()[0]
    return {'entityId':row['id'],'name':row['label'],'entityType':entity_type(row),'hasSpatialPlacement':bool(n)}
def note_registration(c,ident,*,basis='definition',when=None):
    """A name can precede its first fact. This dates only the registry entry."""
    c.execute("""CREATE TABLE IF NOT EXISTS entity_registration(
        entity_id TEXT PRIMARY KEY NOT NULL REFERENCES entity(id),
        recorded_at REAL NOT NULL,
        basis TEXT NOT NULL)""")
    c.execute('INSERT OR IGNORE INTO entity_registration(entity_id,recorded_at,basis) VALUES(?,?,?)',
              (ident, time.time() if when is None else when,basis))


def registered_names(c,at,known):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entity_registration'").fetchone():
        return {}
    return {ident:{'recordedAt':k.iso(when),'basis':basis}
        for ident,when,basis in c.execute("""SELECT entity_id,recorded_at,basis
            FROM entity_registration WHERE recorded_at<=?""",(min(at,known),))}


def define(c,name,kind):
    if kind not in KINDS:raise ValueError('physical or nonphysical entity type required')
    label=' '.join(name.strip().split());key(label);rows=lookup(c,label,kind)
    if len(rows)>1:return {'status':'ambiguous','entities':[public(c,x) for x in rows]}
    if rows:return {'status':'defined','created':False,**public(c,rows[0])}
    ident='entity:'+k.digest([kind,key(label)]);c.execute('INSERT OR IGNORE INTO entity VALUES(?,?,?)',(ident,label,KINDS[kind]));row=c.execute('SELECT id,label,kind FROM entity WHERE id=?',(ident,)).fetchone()
    note_registration(c,ident)
    return {'status':'defined','created':True,**public(c,row),'note':'A named entity is an identity handle, not evidence that it exists or is present. Record observations and relationships with propose_knowledge.'}
def list_entities(c,query=None,kind=None,limit=20):
    if kind is not None and kind not in KINDS:raise ValueError('entityType')
    rows=c.execute("SELECT id,label,kind FROM entity WHERE kind IN ('physical-entity','nonphysical-entity','spatial-pin') ORDER BY label,id").fetchall()
    if kind:rows=[r for r in rows if entity_type(r)==kind]
    if query:
        tokens=key(query).split();rows=[r for r in rows if all(t in key(r['label']) for t in tokens)]
    return [public(c,r) for r in rows[:limit]]
def main():
    # stdout is a JSON pipe to a UTF-8 reader, independent of the host code page.
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    a=argparse.ArgumentParser();a.add_argument('--db',type=pathlib.Path,required=True);a.add_argument('--args',required=True);x=a.parse_args();v=json.loads(x.args)
    if set(v)!={'name','entityType'} or not x.db.is_file():raise ValueError('entity definition arguments')
    c=sqlite3.connect(x.db.resolve().as_uri()+'?mode=rw',uri=True,timeout=5);c.row_factory=sqlite3.Row
    try:
        with c:
            c.execute('BEGIN IMMEDIATE');r=define(c,v['name'],v['entityType'])
        print(k.enc(r))
    finally:c.close()
if __name__=='__main__':main()
