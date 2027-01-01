"""Exercise the actual browser registration method with a generated device descriptor."""
import json
import sys
import sqlite3
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from housebot.adapters.browser import BrowserCapabilities

data = json.load(sys.stdin)
db = sqlite3.connect(":memory:")
registry = BrowserCapabilities(db, lambda **kw: None)
result = registry.register(data["viewerId"], data["caps"])
assert result == registry.register(data["viewerId"], data["caps"])
assert db.execute("SELECT COUNT(*) FROM source").fetchone()[0] == len(data["caps"])
print(json.dumps(result))
