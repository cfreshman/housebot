"""Nonblocking authoritative Radio artwork. The existing JS resolver owns the
persistent track cache on Rain; the status path only reads in-memory results.
"""
import concurrent.futures
import json
import pathlib
import subprocess
import threading
import time
import unicodedata
import urllib.parse

def normalized(value):
    return " ".join(unicodedata.normalize("NFKC",value if isinstance(value,str) else "").split()).casefold()

def valid_art(value):
    if not isinstance(value,str):return None
    try:
        u=urllib.parse.urlsplit(value)
        if u.scheme=="https" and not u.username and not u.password and (u.hostname=="coverartarchive.org" or (u.hostname or "").endswith(".mzstatic.com")):return value
    except ValueError:pass
    return None

def lookup(state):
    here=pathlib.Path(__file__).resolve().parent
    script=here/"artwork"/"RainHost"/"radio-artwork-lookup.mjs"
    if not script.is_file():script=here/"radio-artwork-lookup.mjs"
    cache=pathlib.Path.home()/".cache"/"turtle-hares"/"radio-artwork-cache.json"
    raw=subprocess.check_output(["node",str(script),str(cache)],input=json.dumps(state),text=True,stderr=subprocess.DEVNULL)
    return valid_art(json.loads(raw).get("art"))

class RadioArtwork:
    def __init__(self,resolver=lookup,now=time.monotonic):
        self.resolver=resolver
        self.now=now
        self.lock=threading.Lock()
        self.pending=set()
        self.cache={}
        self.pool=concurrent.futures.ThreadPoolExecutor(max_workers=1,thread_name_prefix="radio-art")
    def _resolve(self,key,metadata):
        try:art=valid_art(self.resolver(metadata))
        except (OSError,ValueError,TypeError,subprocess.SubprocessError):art=None
        with self.lock:
            self.cache[key]=(art,self.now()+900 if art is None else float("inf"))
            self.pending.discard(key)
    def observe(self,state):
        # Only actual track metadata, not a radio stream URL, crosses into lookup.
        fields={k:state.get(k) for k in ("source","state","title","artist","album","stationTitle")}
        key=tuple(normalized(fields.get(k)) for k in ("title","artist","album"))
        title,artist,_=key
        actual=bool(title and title!=normalized(fields.get("stationTitle")) and (artist and artist!="radio" or " - " in title or " – " in title or " — " in title))
        if not actual:return {**state,"art":None}
        start=False
        with self.lock:
            record=self.cache.get(key)
            if record is not None and record[1]>self.now():return {**state,"art":record[0]}
            if state.get("state")=="playing" and key not in self.pending:
                self.pending.add(key);start=True
        if start:self.pool.submit(self._resolve,key,fields)
        return {**state,"art":None}
    def close(self):self.pool.shutdown(wait=True)

artwork=RadioArtwork()
