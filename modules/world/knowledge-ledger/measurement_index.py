"""Retrieve comparable measurement requests without consulting their answers."""
from collections import Counter
import json
import math
import re
import unicodedata
from clip_segments import applied_focus


def terms(text):
    if not isinstance(text,str):
        return set()
    return set(re.findall(r'[^\W_]+',unicodedata.normalize('NFKC',text).casefold()))


def specification(metadata,source):
    q=metadata.get('question')
    if not isinstance(q,dict):
        return 'description',terms(applied_focus(metadata,source))
    # Compare measurement type, attribute and the full menu of possible
    # responses, never the actual choice, model probability or prediction.
    kind=q.get('type')
    group='judgment' if kind in ('choice','score','noul') else kind
    vocabulary=terms(q.get('attribute'))
    criteria=q.get('criteria')
    if isinstance(criteria,dict):
        for name,criterion in criteria.items():
            vocabulary.update(terms(name))
            vocabulary.update(terms(criterion))
    elif isinstance(criteria,list):
        for criterion in criteria:
            vocabulary.update(terms(criterion))
    if not vocabulary:
        vocabulary=terms(q.get('instructions'))
    return group,vocabulary


class MeasurementIndex:
    """Weighted Jaccard over request words within each source and type."""
    def __init__(self,originals):
        from proposal_context import samples
        self.original=[]
        self.later=[]
        for row in originals:
            metadata=json.loads(row['metadata'])
            for source in sorted({s for s,_,_ in samples(row) if s}):
                kind,words=specification(metadata,source)
                if words and kind:
                    self.original.append((kind,words,{source},row['id']))

    def consider(self,row,meta,common,start,end,*,prepared=None):
        if prepared is None:
            prepared={}
        question=meta.get('question') or {}
        if not isinstance(question,dict):
            question={}
        for source in sorted(common):
            if source not in prepared:
                kind,words=specification(meta,source)
                prepared[source]=(kind,words,question.get('attribute') or applied_focus(meta,source))
            kind,words,attribute=prepared[source]
            if not words or not any(t==kind and source in sources for t,_,sources,_ in self.original):
                continue
            self.later.append((kind,words,{source},row['id'],start,end,attribute,
                               row['source_id'] if row['source_kind']=='decision_evidence' else None))

    def preview(self):
        from entity_read import _short
        from knowledge_ledger import iso
        ranked={}
        for kind,asked,sources,earlier_id in self.original:
            candidates=[c for c in self.later if c[0]==kind and sources&c[2]]
            if not candidates:
                continue
            frequency=Counter(t for c in candidates for t in c[1])
            frequency.update(asked)
            def weight(t):
                # Smoothed IDF retains shared terms even with just one later
                # request. Ubiquitous terms carry less weight than rare ones.
                return 1.0+math.log((2+len(candidates))/(1+frequency[t]))
            for _,words,common,ident,start,end,subject,native in candidates:
                shared={t for t in asked&words if weight(t)>0}
                if not shared and asked!=words:
                    continue
                score=1.0 if asked==words else sum(weight(t) for t in sorted(shared))/sum(weight(t) for t in sorted(asked|words))
                key=(ident,tuple(sorted(common)))
                if key in ranked and ranked[key][0]>=score:
                    continue
                record={'evidenceId':ident,'earlierEvidenceId':earlier_id,
                        'measurement':kind,'questionExcerpt':_short(subject),
                        'matchingSources':sorted(sources&common),
                        'firstInputAt':iso(start),'lastInputAt':iso(end),
                        'sharedTerms':sorted(shared,key=lambda t:(-weight(t),t))[:6]}
                if native:
                    record['decisionEvidenceId']=native
                ranked[key]=(score,start,record)
        if not ranked:
            return {}
        order=sorted(ranked.values(),key=lambda r:(-r[0],r[1],r[2]['evidenceId']))
        return {'similarMeasurements':[entry[2] for entry in order[:2]],
                'measurementNote':'Ranked by words in comparable requests and all offered options, never by observed answer. Check subject, framing and relevance independently.'}
