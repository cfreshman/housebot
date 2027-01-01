"""Owner-local Housebot sensor publisher; fixed entry and no console."""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).parent
entry = root / "sensor-publisher-entry.mjs"
with (root / "publisher-supervised.out.log").open("ab", buffering=0) as out, (root / "publisher-supervised.err.log").open("ab", buffering=0) as err:
    result = subprocess.run([r"C:\Program Files\nodejs\node.exe", str(entry), "--approved-housebot-sensor-publisher"], cwd=root, creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL, stdout=out, stderr=err, check=False)
sys.exit(result.returncode if result.returncode else 1)