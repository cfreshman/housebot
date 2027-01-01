"""Independent native localization calls over already acquired, explicitly targeted views."""
import base64
import re
from question_evidence import canonical, check_media, digest, normalized_answer, now, with_supplied_context


MODE = 'indexed-one-still-v1'


def indexed_targets(questions, count, *, mixed=False):
    """Do not infer a target from a name, a camera or the order of questions."""
    from mixed_stills import partition
    boxes,shared = partition(questions,count)
    if boxes and shared and not mixed:
        raise ValueError('multiple stills require only explicitly indexed boxes')
    return bool(boxes)


def fingerprint(v):
    return dict(source=v['source'], observedAt=v['observedAt'],
                parentSha256=v.get('parentSha256') or v['sha256'], imageSha256=v['sha256'],
                pixelBounds=(v.get('region') or {}).get('pixelBounds'))


def assignments(views, questions, *, all_in_shared=False):
    # Distinct crops of one exposure use distinct slots. Two references to the
    # exact same pixels on the same parent can share one native presentation.
    groups = {}
    for index, view in enumerate(views):
        key = canonical(fingerprint(view))
        groups.setdefault(key, []).append(index)
    for indexes in groups.values():
        if all_in_shared:
            indexes = [i for i in indexes if any(q['imageIndex']==i for q in questions.values())]
            if not indexes:
                continue
        ids = [key for key,q in questions.items() if q['imageIndex'] in indexes]
        if not ids:
            raise ValueError('every selected image needs a box question')
        yield indexes, ids


class BoxDispatch:
    """Private envelope intercepted before the HTTP call. The model never sees this envelope."""
    def __init__(self, questions, frame, labels, files, wire, context):
        self.questions = questions
        views = frame['views']
        from mixed_stills import MODE as MIXED, partition, shared_body
        boxes, shared = partition(questions, len(views))
        if not boxes or len(files)!=len(views):
            raise ValueError('invalid box selection')
        self.manifest = dict(mode=MODE, selectionSha256=frame['sha256'],
                             orderedViews=[fingerprint(v) for v in views],
                             questionTargets={k:q.get('imageIndex') for k,q in questions.items()},
                             questionOrder=list(questions),
                             wireQuestionDigests={k:digest(canonical(value).encode()) for k,value in wire.items()})
        self.calls = []
        if shared:
            # Verify everything before making even the first native request.
            prefix = 'data:image/jpeg;base64,'
            for data,v in zip(files,views):
                if (not data.startswith(prefix) or
                        digest(base64.b64decode(data[len(prefix):],validate=True))!=v['sha256']):
                    raise ValueError('crop digest mismatch')
            self.manifest.update(mode=MIXED,sharedQuestionIds=list(shared))
            self.calls.append((list(range(len(views))),shared_body(labels,files,shared,wire,context)))
        for indexes,ids in assignments(views,boxes,all_in_shared=bool(shared)):
            i = indexes[0]
            data = files[i]
            prefix = 'data:image/jpeg;base64,'
            if (not data.startswith(prefix) or any(files[j]!=data for j in indexes)
                    or digest(base64.b64decode(data[len(prefix):],validate=True)) != views[i]['sha256']):
                raise ValueError('crop digest mismatch')
            # Preserve the original zero-based labels and literal question text.
            # Repeated identical inputs still consume one native image slot.
            labels_for_view = [labels[j+1].removesuffix('\n<image>') for j in indexes]
            state = with_supplied_context('\n'.join([labels[0], *labels_for_view, '<image>']),context)
            self.calls.append((indexes, dict(state=state, files=[data],
                              questions={key:wire[key] for key in ids})))

    def run(self, invoke, provider, port):
        answers, actual, usage, provider_models = {}, {}, {}, set()
        for indexes, body in self.calls:
            started = now()
            response = invoke(body, provider, port)
            if response.get("providerModel"):provider_models.add(response["providerModel"])
            received = now()
            ids = list(body['questions'])
            if (not isinstance(response,dict) or not isinstance(response.get('answers'),dict)
                    or set(response['answers']) != set(ids)):
                raise ValueError('incomplete model answer')
            for k in ids:
                # Validate each real native result, including its one-image index,
                # before advancing to another group. Never assign a default score.
                raw = response['answers'][k]
                is_box = self.questions[k]['type']=='box'
                if is_box and (not isinstance(raw,dict) or type(raw.get('image')) is not int or raw['image']!=0):
                    raise ValueError('box response')
                normalized_answer(self.questions[k],raw)
                answers[k] = raw
                actual[k] = dict(presentedIndexes=indexes, questionIds=ids,
                                 nativeStateSha256=digest(body['state'].encode()),
                                 nativeQuestionsSha256=digest(canonical(body['questions']).encode()),
                                 receivedAt=received)
                if is_box:
                    actual[k]['imageSha256']=self.manifest['orderedViews'][indexes[0]]['imageSha256']
                if 'sharedQuestionIds' in self.manifest:
                    actual[k]['startedAt']=started
                    actual[k]['providerReceivedAt']=received
                    if response.get('archiveCallId'):
                        actual[k]['groupArchiveCallId']=response['archiveCallId']
                if response.get('archiveCallId'):
                    actual[k]['archiveCallId'] = response['archiveCallId']
                if response.get('providerInput'):actual[k]['providerInput']=response['providerInput']
            for key in ('input_tokens','output_tokens','total_tokens'):
                n = (response.get('usage') or {}).get(key)
                if type(n) is int:
                    usage[key] = usage.get(key,0) + n
        if len(provider_models)>1:raise ValueError("provider model changed during grouped measurement")
        return dict(answers=answers, calls=actual, usage=usage, **({"providerModel":next(iter(provider_models))} if provider_models else {}))


def bind(record, frame, manifest, call):
    """Only the exact image presented goes in the immutable receipt's frame."""
    if record['question']['type']!='box':
        from mixed_stills import bind_shared
        return bind_shared(record,frame,manifest,call)
    index = record['question']['imageIndex']
    view = dict(frame['views'][index])
    if 'providedState' in frame:
        view['providedState'] = frame['providedState']
    if 'archiveCallId' in call:
        view['archiveCallId'] = call['archiveCallId']
    record['frame'] = view
    record['receivedAt'] = call['receivedAt']
    record['answer'] = original_coordinates(record['answer'],index)
    record['presentation'] = {**manifest, **{k:v for k,v in call.items()
                                           if k not in ('receivedAt','archiveCallId')}}
    validate_binding(record)


def original_coordinates(answer, index):
    if answer['type']!='box' or type(answer.get('imageIndex')) is not int or answer['imageIndex']!=0:
        raise ValueError('box response')
    return {**answer, 'imageIndex':index, 'providerImageIndex':answer['imageIndex']}


def validate_binding(record):
    """The caller first checks the immutable receipt digest."""
    from question_evidence import wire_question
    v, q, a = record['frame'], record['question'], record['answer']
    b = record['presentation']
    from mixed_stills import MODE as MIXED, validate
    if isinstance(b,dict) and b.get('mode')==MIXED:
        return validate(record)
    i = q.get('imageIndex')
    if (not isinstance(b,dict) or b.get('mode')!=MODE or 'views' in v or
            q.get('type')!='box' or q.get('source')!='selected-images' or
            record.get('questionBinding')!='subject-attribute-v1' or
            record.get('wireQuestionSha256')!=digest(canonical(wire_question(q)).encode()) or
            type(i) is not int or a.get('type')!='box' or type(a.get('imageIndex')) is not int or
            a['imageIndex']!=i or type(a.get('providerImageIndex')) is not int or
            a['providerImageIndex']!=0 or v['observedAt']!=record['observedAt']):
        raise ValueError('invalid indexed box binding')
    ordered, targets = b['orderedViews'], b['questionTargets']
    if (not 0 <= i < len(ordered) or ordered[i]!=fingerprint(v)
            or b.get('imageSha256')!=v['sha256'] or targets.get(q['id'])!=i
            or b['wireQuestionDigests'].get(q['id'])!=record['wireQuestionSha256']
            or len(b['questionOrder'])!=len(targets) or set(b['questionOrder'])!=set(targets)
            or any(type(j) is not int for j in targets.values())
            or set(targets.values())!=set(range(len(ordered)))
            or b['presentedIndexes']!=[j for j,m in enumerate(ordered) if m==ordered[i]]
            or b['questionIds']!=[k for k in b['questionOrder'] if targets[k] in b['presentedIndexes']]
            or not all(re.fullmatch('[0-9a-f]{64}',b.get(k,'')) for k in
                       ('selectionSha256','nativeStateSha256','nativeQuestionsSha256'))):
        raise ValueError('invalid indexed box presentation')
    return v
