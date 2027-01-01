"""Trace static local Python imports in a staged installation without importing providers."""
import argparse
import ast
import json
import posixpath
import sys
import tokenize
from collections import defaultdict
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("stage", type=Path)
opts = parser.parse_args()
root = opts.stage.resolve()
repo = Path(__file__).resolve().parents[1]
layout = json.loads((repo / "modules/layout.json").read_bytes())
receipt = json.loads((root / "assembly.json").read_bytes())
names = set(receipt["files"])
by_name = defaultdict(set)
for name in names:
    if name.endswith(".py"):
        by_name[Path(name).stem].add(name)
edges = defaultdict(set)
missing = []
other = defaultdict(set)
unique = []
for key in sorted(names):
    if not key.endswith((".py", ".pyw")):
        continue
    src = root / ("housebot" if key[0] == "H" else "turtle-hares") / key[2:]
    with tokenize.open(src) as f:
        tree = ast.parse(f.read(), str(src))
    directory = posixpath.dirname(key)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            specs = [(x.name, 0) for x in node.names]
        elif isinstance(node, ast.ImportFrom):
            specs = [(node.module, node.level)] if node.module else [(x.name, node.level) for x in node.names if x.name != "*"]
        else:
            continue
        for spec, level in specs:
            path = spec.replace(".", "/")
            head = spec.split(".")[0]
            if level:
                bases = [posixpath.normpath(posixpath.join(directory, *[".."]*(level-1)))]
            else:
                bases = [directory, "H/src", "T", "H"]
                if key.startswith(("T/work/", "T/Housebot/intercom/", "T/messages/")):
                    bases += ["T/Housebot/intercom","T/work"]
            candidates = [f"{base}/{path}{tail}" for base in bases for tail in (".py","/__init__.py")]
            hit = next((p for p in candidates if p in names), None)
            if hit:
                edges[key].add(hit)
            elif head=="housebot" and any(n.startswith(f"{base}/{path}/") for base in bases for n in names):
                continue
            elif level or head=="housebot":
                missing.append({"path":key,"line":node.lineno,"import":"."*level+spec})
            elif head not in sys.stdlib_module_names:
                if len(by_name[spec]) == 1:
                    target = next(iter(by_name[spec]))
                    edges[key].add(target)
                    unique.append({"path":key,"viaSearchPath":target})
                else:
                    other[head].add(key)

observed = {k for k,v in layout.items() if v.get("observed") and k.endswith((".py",".pyw"))}
active = set(observed)
pending = list(active)
while pending:
    for target in edges[pending.pop()] - active:
        active.add(target)
        pending.append(target)
report = {
    "observed":len(observed),
    "reachable":len(active),
    "missing":[x for x in missing if x["path"] in active],
    "allMissing":missing,
    "searchPathCandidates":[x for x in unique if x["path"] in active],
    "environmentImports":{k:sorted(v & active) for k,v in sorted(other.items()) if v & active},
}
(root / "python-validation.json").write_text(json.dumps(report,indent=2), encoding="utf8")
print(json.dumps({k:len(v) if isinstance(v,(dict,list)) else v for k,v in report.items()}))
if report["missing"]:
    raise SystemExit(1)
