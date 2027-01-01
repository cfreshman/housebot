"""Use the existing browser source table without the capture worker."""
import json
import sys
import sqlite3
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from housebot.adapters.browser import BrowserCapabilities
data = json.load(sys.stdin)
with sqlite3.connect(sys.argv[1]) as db:
    adapter = BrowserCapabilities(db, lambda **kw: None)
    caps = data["caps"]
    if not isinstance(caps, list) or not caps or len({c["key"] for c in caps}) != len(caps):
        raise ValueError("Choose distinct capabilities")
    sources = []
    # Respect the existing ingest batch size while retaining every selected channel.
    for start in range(0, len(caps), 8):
        sources.extend(adapter.register(data["viewerId"], caps[start:start+8])["sources"])
    print(json.dumps(sources))
