"""Read existing camera health receipts as time-scoped observations, without network access."""
from pathlib import Path
import json,re,time
from datetime import datetime,timezone
def stamp(value):
    dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    if dt.tzinfo is None:raise ValueError('unverified time')
    return dt.timestamp()
def utc(t):return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='microseconds')
def incidents(state,src,start,end,known):
    if not re.fullmatch('[A-Za-z0-9_-]{1,80}',src):return None
    state=Path(state)
    log=state/('camera-recovery-'+src+'.jsonl')
    current=state/('camera-recovery-'+src+'.json')
    if not log.is_file():return None
    events={};unread=0
    with log.open('rb')as stream:
        for line in stream:
            if b'incident-'not in line:continue
            try:
                row=json.loads(line)
                if row.get('source')!=src or row.get('stage')not in ('incident-start','incident-end'):continue
                at=stamp(row['at']);a=stamp(row['startedAt']);detected=stamp(row['detectedAt'])
                if max(at,detected)>known or a>=end:continue
                id=(row['startedAt'],row['detectedAt'])
                if row['stage']=='incident-end':
                    if stamp(row['verifiedAt'])>known:continue
                    b=stamp(row['restoredAt'])
                    if b<a:raise ValueError('invalid recovery')
                else:b=None
                events[id]=dict(start=a,end=b,detected=detected,kind='planned' if row.get('classification')=='planned'else 'unexpected'if row.get('classification')=='unexpected'else 'unclassified')
            except (ValueError,KeyError,AttributeError,TypeError):unread+=1
    try:
        status=json.loads(current.read_bytes())
        if status.get('source')!=src or stamp(status['updatedAt'])>known:status={}
    except (OSError,ValueError,TypeError,KeyError):status={}
    active=(status.get('incident')or{}).get('active')or{}
    stamp_now=(status.get('updatedAt') if active else None)
    out=[];unknown=0
    for id,r in sorted(events.items()):
        t=r['start'];u=r['end'];witness='completed'
        if u is None:
            # A lone start does not prove a permanent outage. Only extend it
            # to a confirmed active observation with the same incident identity.
            if stamp_now and id==(active.get('startedAt'),active.get('detectedAt')):
                u=stamp(stamp_now);witness='active-at-last-check'
            else:
                u=r['detected'];witness='end-unknown'
                if t<end:unknown+=1
        if u<=start or t>=end:continue
        left=max(start,t);right=min(end,u)
        if right<=left:continue
        item=dict(lastFrameEstimate=utc(t),detectedAt=utc(r['detected']),classification=r['kind'],
                  overlaps=[utc(left),utc(right)],status=witness)
        if witness=='completed':
            item.update(freshAgainBy=utc(u))
        else:item.update(lastStaleEvidenceAt=utc(u))
        out.append(item)
    return dict(reports=out,unresolvedPriorEnds=unknown,unreadableRows=unread,
        meaning='Source-local delivery interruptions from existing watchdog receipts. Boundaries estimate last and next fresh frames. No watchdog report does not guarantee complete visual coverage.')
