"""Compare selected source files or export a reviewed, self-contained candidate."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "tools/release.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(args):
    entries = json.loads((ROOT / "tools/sources.json").read_text())
    roots = {"turtle-hares":args.turtle_hares, "housebot":args.housebot}
    errors = []
    counts = {}
    for e in entries:
        counts[e["mode"]] = counts.get(e["mode"],0)+1
        p = roots[e["origin"]] / e["source"]
        target = ROOT / e["target"]
        if not p.is_file() or digest(p) != e["sha256"]:
            errors.append("Source changed or missing  " + e["source"])
        if not target.is_file() or (e["mode"]=="exact" and digest(target)!=e["sha256"]):
            errors.append("Target changed or missing  " + e["target"])
    print("Reviewed mappings", counts)
    for error in errors:
        print(error)
    return int(bool(errors))


def verify(root):
    files = json.loads((root / MANIFEST).read_text())
    failures = []
    for name, expected in files.items():
        path = root / name
        if not path.is_file() or not path.resolve().is_relative_to(root) or digest(path) != expected:
            failures.append(name)
    if failures:
        raise SystemExit("Release drift in " + ", ".join(failures))
    print("Verified",len(files),"release files")
    return files


def stage(target,home_only):
    files = verify(ROOT)
    if home_only:
        files = {p:h for p,h in files.items() if not p.startswith(("harness/","apps/harness/","tests/","modules/"))
                 or p=="tests/clean-install.mjs"}
    target = target.resolve()
    if target.is_relative_to(ROOT):
        raise SystemExit("Use a fresh directory outside the source tree")
    target.mkdir(parents=True,exist_ok=False)
    for name in files:
        p = target / name
        p.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/name,p)
    (target/MANIFEST).write_bytes((json.dumps(files,indent=2)+"\n").encode())
    verify(target)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    actions = p.add_subparsers(dest="op",required=True)
    q=actions.add_parser("compare")
    q.add_argument("--housebot",type=Path,required=True)
    q.add_argument("--turtle-hares",type=Path,required=True)
    actions.add_parser("verify")
    export=actions.add_parser("stage")
    export.add_argument("destination",type=Path)
    export.add_argument("--home-only",action="store_true",
                        help="Test export without optional agent or app trees")
    args = p.parse_args()
    if args.op=="compare":
        sys.exit(check(args))
    elif args.op=="verify":
        verify(ROOT)
    else:
        stage(args.destination,args.home_only)
