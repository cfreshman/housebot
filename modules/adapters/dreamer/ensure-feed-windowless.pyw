"""Run the existing Housebot feed health check without allocating a console."""
import os
import subprocess
import sys
from pathlib import Path

powershell = str(Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe")
script = str(Path(__file__).with_name("ensure-feed.ps1"))
command = [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", script]
result = subprocess.run(command, creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
sys.exit(result.returncode)