"""Derive scene type from the media supplied to the model, independent of the requested source."""
TYPES = {
    'visual': ('camera-scene','visual-description','local-VLM-description'),
    'audio': ('audio-scene','audio-description','local-audio-description'),
    'audiovisual': ('audiovisual-scene','audiovisual-description','local-audiovisual-description'),
    'unknown': ('media-scene','media-description','local-media-description'),
}
SCENE_SEMANTICS = frozenset(t[2] for t in TYPES.values())


def modality(record):
    """Use actual packages or the older direct camera receipt."""
    packages=record.get('modelInputPackages')
    if packages is not None:
        if not isinstance(packages,list) or not packages or not all(isinstance(p,dict) for p in packages):
            return 'unknown'
        types={str(p.get('mediaType','')).lower().split('/')[0] for p in packages}
        if not types.issubset({'audio','image','video'}):
            return 'unknown'
        audio='audio' in types
        visual=bool(types & {'video','image'})
        if 'audioIncluded' in record and record['audioIncluded'] is not audio:
            return 'unknown'
        for name in ('viewCount','frameSampleCount'):
            if name in record and (type(record[name]) is not int or record[name]<0 or (record[name]>0)!=visual):
                return 'unknown'
    else:
        frame=record.get('frame') or {}
        if not isinstance(frame,dict):
            return 'unknown'
        audio=record.get('audioIncluded') is True and bool((frame.get('audioCoverage') or {}).get('sampleCount'))
        visual=type(record.get('viewCount')) is int and record['viewCount']>0 and bool(
            frame.get('views') or (frame.get('sha256') and frame.get('width') and frame.get('height')))
        if record.get('audioIncluded') is True and not audio:
            return 'unknown'
    return 'audiovisual' if visual and audio else 'visual' if visual else 'audio' if audio else 'unknown'


def classification(record):
    kind,predicate,semantics=TYPES[modality(record)]
    source=record['source']
    return dict(entity=kind+':'+source,kind=kind,label=source+' scene observations',
                predicate=predicate,semantics=semantics,scope=source)


def store_scene(ledger,connection,result):
    """Append original evidence and classify the new assertion with its actual input type."""
    frame=result['frame']
    fields=classification(result)
    eid=ledger.evidence(connection,'local-scene-description',frame['frameVersion'],result,frame['observedAt'],result)
    aid=ledger.assertion(connection,**fields,value=result,status='proposed',at=frame['observedAt'],eid=eid)
    return eid,aid


def project_scene(assertion):
    """Project older metadata without changing the stored assertion, identity or evidence."""
    if assertion.get('semantics') not in SCENE_SEMANTICS:
        return assertion
    value=assertion.get('value')
    if not isinstance(value,dict) or not isinstance(value.get('source'),str):
        return assertion
    stream=modality(value)
    _,predicate,semantics=TYPES[stream]
    assertion['modality']=stream
    if assertion.get('predicate')!=predicate or assertion.get('semantics')!=semantics:
        assertion['recordedAs']={key:assertion.get(key) for key in ('predicate','semantics')}
        assertion['predicate']=predicate
        assertion['semantics']=semantics
    return assertion


def project_content(item):
    """A search snippet may contain an older serialized copy."""
    a=item.get('assertion') or {}
    if a.get('modality') and a.get('recordedAs'):
        item['content']=' '.join([a['label'],a['predicate'],a['scope'],a['value'].get('description',''),a['status'],a['semantics']])
    return item
