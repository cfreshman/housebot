"""Which model outputs used exactly the same sound within one page of evidence?"""
import re


def _parts(record):
    """Use delivered packet boundaries and raw WAV digests, never rounded wall times."""
    coverage=record['frame']['audioCoverage']
    packs=record['modelInputPackages']
    segments=record['segments']
    cursor=0;seen=set()
    for i,part in enumerate(segments):
        media=[packs[j] for j in part['packageIndexes']]
        if any(type(j) is not int or j<0 or j>=len(packs) for j in part['packageIndexes']):
            raise ValueError('bad package index')
        samples=[p for p in media if p['mediaType']=='audio/wav']
        if not samples:continue
        wav,=samples
        lo,hi=wav['startSample'],wav['endSampleExclusive']
        if (wav['source']!=coverage['source'] or wav['sampleRate']!=coverage['sampleRate']
            or type(lo) is not int or type(hi) is not int or lo!=cursor or hi<=lo
            or hi-lo!=part['audioSampleCount'] or not re.fullmatch('[0-9a-f]{64}',wav['sha256'])):
            raise ValueError('audio packet did not match its source')
        cursor=hi
        seen.update(j for j in part['packageIndexes'] if packs[j]['mediaType']=='audio/wav')
        images=any(p['mediaType'].startswith(('image/','video/')) for p in media)
        yield i,lo,hi,wav['sha256'],images
    if cursor!=coverage['sampleCount'] or len(seen)!=sum(p['mediaType']=='audio/wav' for p in packs):
        raise ValueError('incomplete audio segment coverage')


def identical_parts(here,there,overlap):
    """Compare the same retained samples delivered as complete audio inputs to individual calls."""
    try:
        left=list(_parts(here))
        right=list(_parts(there))
        common=list(zip(overlap['leftRanges'],overlap['rightRanges'],strict=True))
    except (ValueError,AttributeError,TypeError,KeyError,IndexError,OverflowError):
        return []
    matches=[]
    for i,start,end,sha,visual in left:
        for j,a,b,peer_hash,other_visual in right:
            if sha!=peer_hash or end-start!=b-a:continue
            if not any(x<=start<end<=y and u<=a<b<=v and start-x==a-u for (x,y),(u,v) in common):
                continue
            matches.append(dict(segmentHere=i,segmentThere=j,samples=end-start,
                                withImagesHere=visual,withImagesThere=other_visual))
    return matches
