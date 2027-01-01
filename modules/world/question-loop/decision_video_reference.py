"""Bind one explicit original video on the existing typed video route.
No fresh selection, no still approximation, no conversion of a sound reference.
"""
def video_binding(state,ref,allowed):
    from sensory_adapters import _scope
    import sensory_workspace as workspace
    if set(ref)!={'artifactId','format'}or ref['format']!='original':return None
    item=workspace.read_item(state,ref['artifactId'],allowed_sources=_scope(allowed))
    if item['kind']!='video':return None
    if not isinstance(allowed,(list,tuple,set))or item['source']not in allowed:
        raise ValueError('source outside authorized scope')
    from media_reference import bind
    plans=bind(state,[ref],allowed_sources=lambda:sorted(set(allowed).intersection(_scope(allowed))))
    if not plans or len(plans)!=1:raise ValueError('requested image not available for this artifact')
    replay=plans[0]
    replay.check()
    frame=replay.frame
    if (frame['sources']!=[item['source']] or frame['audioCoverage'] or
        frame['referenceInputs']['artifactIds']!=[item['artifactId']] or
        len(frame['views'])!=item['frameCount'] or frame['referenceInputs'].get('retainMedia')is not False):
        raise ValueError('reference byte mismatch')
    return replay
