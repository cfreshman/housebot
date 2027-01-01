"""Extend the existing selected-still dispatcher. No camera, lease or DB ownership."""
import re
from question_evidence import canonical, check_media, digest, wire_question, with_supplied_context

MODE = 'mixed-native-stills-v1'


def partition(questions, n):
    """Return original question objects in input order. Pure box coverage is unchanged."""
    boxes = {k:q for k,q in questions.items() if q['type']=='box'}
    shared = {k:q for k,q in questions.items() if q['type']!='box'}
    if not boxes or n <= 1:
        check_media(questions, images=n)
        return {},questions
    check_media(shared, images=n)
    if not all(q.get('source')=='selected-images' and type(q.get('imageIndex')) is int
               and 0 <= q['imageIndex'] < n for q in boxes.values()):
        raise ValueError('every box needs an explicit selected image index')
    if not shared and {q['imageIndex'] for q in boxes.values()} != set(range(n)):
        raise ValueError('every selected image needs a box question')
    return boxes,shared


def shared_body(labels, files, shared, wire, context):
    """Same ordered inputs, labels and state as an ordinary non-box selection."""
    return dict(state=with_supplied_context('\n'.join(labels),context),
                files=files, questions={k:wire[k] for k in shared})


def view_digest(value):
    return digest(canonical(value).encode())


def validate(record):
    """Validate only after checking the immutable decision ID, as in the existing readers."""
    from indexed_boxes import fingerprint
    q, answer, f = record['question'],record['answer'],record['frame']
    box = q['type']=='box'
    m = record['presentation' if box else 'sharedPresentation']
    if m['mode']!=MODE or q['source']!='selected-images' or q['type']!=answer['type']:
        raise ValueError('invalid mixed selection')
    if (not m.get('startedAt') or m.get('providerReceivedAt')!=record['receivedAt']
            or m.get('groupArchiveCallId')!=f.get('archiveCallId')
            or not all(re.fullmatch('[a-f0-9]{64}',m.get(k,'')) for k in
                       ('selectionSha256','nativeQuestionsSha256','nativeStateSha256'))):
        raise ValueError('invalid mixed native call binding')
    order, targets, views = m['questionOrder'],m['questionTargets'],m['orderedViews']
    shared = m['sharedQuestionIds']
    ids = set(order)
    if (not shared or len(set(shared))!=len(shared) or not set(shared)<ids
            or len(order)!=len(ids) or set(targets)!=ids or set(m['wireQuestionDigests'])!=ids
            or [k for k in order if k in shared]!=shared
            or any(not (type(t) is int and 0 <= t < len(views))
                   for k,t in targets.items() if k not in shared or t is not None)):
        raise ValueError('invalid mixed question groups')
    key=q['id']
    index=q.get('imageIndex')
    if (key not in ids or (key in shared)==box or targets[key]!=index
            or record.get('questionBinding')!='subject-attribute-v1'
            or view_digest(wire_question(q))!=record.get('wireQuestionSha256')
            or record['wireQuestionSha256']!=m['wireQuestionDigests'][key]):
        raise ValueError('invalid mixed question binding')
    if box:
        # The frame of a Box receipt is exactly the one native still. The
        # public index selects that still in the original ordered selection.
        expected = [j for j,v in enumerate(views) if v==views[index] and
                    any(k not in shared and targets[k]==j for k in order)]
        members = [k for k in order if k not in shared and targets[k] in expected]
        if (type(index) is not int or 'views' in f or fingerprint(f)!=views[index] or f['sha256']!=m['imageSha256']
                or type(answer.get('imageIndex')) is not int or answer['imageIndex']!=index
                or type(answer.get('providerImageIndex')) is not int or answer['providerImageIndex']!=0):
            raise ValueError('invalid mixed box image')
        target=f
    else:
        presented=f['views']
        expected=list(range(len(views)))
        members=shared
        if ([fingerprint(v) for v in presented]!=views
                or f['sha256']!=m['selectionSha256'] or view_digest(presented)!=f['sha256']):
            raise ValueError('invalid ordered question images')
        target=f if index is None else presented[index]
    if (expected!=m['presentedIndexes'] or members!=m['questionIds']
            or target['observedAt']!=record['observedAt']):
        raise ValueError('mixed presentation mismatch')
    return target


def bind_shared(record, frame, manifest, call):
    # Keep the complete submitted order for indexed as well as joint judgments.
    # Do not let a box group's archive ID or measurement appear here.
    record['frame']={k:v for k,v in frame.items() if k!='presentationMode'}
    if 'archiveCallId' in call:
        record['frame']['archiveCallId']=call['archiveCallId']
    record['receivedAt']=call['receivedAt']
    record['sharedPresentation']={**manifest,**{k:v for k,v in call.items()
                                               if k not in ('receivedAt','archiveCallId')}}
    validate(record)


def public_groups(frame, calls):
    """Do not describe a batch with distinct presentations as a single joint judgment."""
    groups=[]
    for k,call in calls.items():
        if call['questionIds'][0]!=k:
            continue
        names=('questionIds','presentedIndexes','startedAt','receivedAt','archiveCallId')
        groups.append({**{name:call[name] for name in names if name in call},
                       'scope':'one-still' if 'imageSha256' in call else 'ordered-selection'})
    scope = frame.get('imageInputScope',{})
    frame['imageInputScope'] = {**{k:v for k,v in scope.items() if k not in ('presentedTogether','inputScope')},
                                  'presentations':groups,
                                  'inputScope':'Non-box judgments saw all ordered stills. Each box saw its one targeted still.'}
