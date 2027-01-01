"""Construct an input label from the actual selection. No task-specific text parsing."""
import json


def scoped_focus(focus, scope):
    """Prefix one factual input label and keep the chosen request intact."""
    cams=scope['cameraSources']
    mic=scope['microphoneSource']
    if len(cams)+int(bool(mic))!=1:
        raise ValueError('single-source input required')
    if cams:
        source='camera '+json.dumps(cams[0],ensure_ascii=False)
    else:
        source='microphone '+json.dumps(mic,ensure_ascii=False)
    return ('This part contains only the '+source+'. Answer the request for that source only. '
            'Leave requests for other sources to their own parts.\n\n'+focus)

def bind_request(default, by_source, selected, scope):
    """Select an explicit request by sensor ID, never by position or text content."""
    inputs=scope['cameraSources']+([scope['microphoneSource']] if scope['microphoneSource'] else [])
    if len(inputs)!=1 or inputs[0] not in selected:
        raise ValueError('input source does not match selection')
    source=inputs[0]
    focus=by_source.get(source,default)
    return (scoped_focus(focus,scope),
            {'source':source,'selectionIndex':selected.index(source),
             'focus':focus,'basis':'focusBySource' if source in by_source else 'shared'})
