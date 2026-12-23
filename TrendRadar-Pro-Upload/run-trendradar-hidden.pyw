"""Run the scheduled collector without creating a console window on Windows."""
import os
from pathlib import Path
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parent
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    command = [
        str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
        "-ExecutionPolicy", "Bypass", "-File", str(root / "run-trendradar.ps1"),
        *sys.argv[1:],
    ]
    try:
        return subprocess.run(
            command,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).returncode
    except OSError as error:
        with (root / "logs" / "launcher.log").open("a", encoding="utf-8") as log:
            log.write(f"Could not start PowerShell: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
