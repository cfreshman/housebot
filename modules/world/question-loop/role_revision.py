"""Return a revision hint to a scheduled reader when the shared role changed.

No changes to model inputs, sensory requests, stored receipts, or conversation
identity. The existing authenticated role reader returns the definition.
"""
from pathlib import Path
import os,json,re,hashlib

def notice(state,operation,actor):
    if not isinstance(actor,dict) or actor.get('kind')!='scheduled':return
    run=actor.get('run')
    if not isinstance(run,str) or not re.fullmatch(r'[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}',run):return
    root=Path(state).resolve().parent
    receipt=json.loads((root/'research/question-loop-stage/wake-outcomes'/(run+'.json')).read_bytes())
    if not actor.get('agent') or receipt.get('agent')!=actor['agent'] or receipt.get('run')!=run:return
    if receipt.get('schema')!=1 or not (receipt.get('inFlight') or {}).get(operation):return
    checked=receipt.get('lastCheckedVersion') or receipt.get('version')
    if not isinstance(checked,str) or not re.fullmatch(r'[0-9a-f]{64}',checked):return
    available=hashlib.sha256((root/'docs/HOUSEBOT-PROMPT.md').read_bytes()).hexdigest()
    if checked==available:return
    return dict(status='updated',availableVersion=available,
        read=dict(tool='get_housebot_prompt',args=dict(knownVersion=checked)))

def with_revision(state,operation,result):
    if not isinstance(result,dict) or operation=='register_sense':return result
    try:
        actor=json.loads(os.environ.get('HOUSEBOT_KNOWLEDGE_ACTOR_CONTEXT','null'))
        current=notice(state,operation,actor)
        if current:return {**result,'housebotDefinition':current}
    except (OSError,ValueError,TypeError,AttributeError):pass
    return result
