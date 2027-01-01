"""Short verbatim windows from a matched description. No new observations."""
import re
from collections import Counter
from unicodedata import normalize


def _fold(text):
    return normalize('NFKC', text).casefold()


def terms(text):
    return set(re.findall(r'[^\W_]+', _fold(text)))


def excerpt(text, query, budget=360):
    if not query or not isinstance(text,str):
        return None
    if len(text) <= budget:
        return text
    target = terms(query)
    tokens = []
    for m in re.finditer(r'[^\W_]+',text):
        for word in terms(m.group()) & target:
            tokens.append((m.start(),m.end(),word))
    # Rare compatibility decompositions can cross the source token boundary.
    # In that case keep the scoped original instead of fabricating a text span.
    if not target:
        m = re.search(re.escape(query),text,flags=re.I)
        if not m:
            return text
        tokens = [(m.start(),m.end(),query)]
        target = {query}
    counts = Counter()
    left = 0
    best = None
    for right,(_,end,k) in enumerate(tokens):
        counts[k] += 1
        while len(counts) == len(target):
            start,_,prior = tokens[left]
            span = (end-start,left,right)
            if best is None or span < best:
                best = span
            counts[prior] -= 1
            if not counts[prior]:
                del counts[prior]
            left += 1
    if best is None:
        return text
    width,first,last = best
    ranges = []
    if width <= budget:
        ranges.append((tokens[first][0],tokens[last][1]))
    else:
        # Widely separated terms get separate attributed slices. Ellipsis
        # marks missing intervening text, never adjacency in the original.
        used=set()
        for a,b,k in tokens[first:last+1]:
            if k not in used:
                used.add(k)
                ranges.append((a,b))
    pieces=[]
    for a,b in ranges:
        size = max(96,budget//len(ranges),b-a+64)
        start = max(0,min(len(text)-size,a-(size-b+a)//2))
        end = min(len(text),start+size)
        # Keep words intact, including any adjacent negative.
        while start and not text[start-1].isspace():
            start-=1
        while end<len(text) and not text[end].isspace():
            end+=1
        if pieces and start<=pieces[-1][1]:
            pieces[-1]=(pieces[-1][0],max(pieces[-1][1],end))
        else:
            pieces.append((start,end))
    return ('[…] ' if pieces[0][0] else '')+' […] '.join(text[a:b] for a,b in pieces)+(' […]' if pieces[-1][1]<len(text) else '')


def focus(meta,scope,query):
    if not query or scope.get('segmentScopeStatus')=='unavailable':
        return {}
    indices=scope.get('matchedSegmentIndices')
    if indices is not None:
        # Never splice a matching cue from another camera or clip.
        terms_wanted=terms(query)
        for i in indices:
            body=meta['segments'][i].get('description')
            if isinstance(body,str) and (terms_wanted<=terms(body) if terms_wanted else query.casefold() in body.casefold()):
                return {'searchExcerpt':excerpt(body,query),'searchSegmentIndex':i}
        return {}
    text=meta.get('description')
    if isinstance(text,str) and len(text)>360:
        return {'searchExcerpt':excerpt(text,query)}
    return {}
