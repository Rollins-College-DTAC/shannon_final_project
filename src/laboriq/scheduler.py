"""Daily scheduling on macOS using launchd (no extra software needed).

The scheduled job runs `python -m laboriq daily`. Credentials are NOT stored in the
schedule file; the job reads them from your local .env like any other run.
"""
from __future__ import annotations

import plistlib
import subprocess
import sys
from pathlib import Path

from .config import DATA, ROOT

LABEL = "com.laboriq.daily"
PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def build_plist(python=None, hour=7, minute=30) -> bytes:
    """Return the launchd property-list (XML bytes) for a daily run at hour:minute local time."""
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("hour must be 0-23 and minute 0-59")
    log_dir = DATA / "logs"
    return plistlib.dumps({
        "Label": LABEL,
        "ProgramArguments": [python or sys.executable, "-m", "laboriq", "daily"],
        "WorkingDirectory": str(ROOT),
        "EnvironmentVariables": {"PYTHONPATH": str(ROOT / "src")},
        "StartCalendarInterval": {"Hour": hour, "Minute": minute},
        "StandardOutPath": str(log_dir / "daily.log"),
        "StandardErrorPath": str(log_dir / "daily.log"),
    })


def install(hour=7, minute=30) -> Path:
    """Write the plist and load it. Re-installing replaces the old schedule."""
    (DATA / "logs").mkdir(parents=True, exist_ok=True)
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    uninstall(quiet=True)
    PLIST_PATH.write_bytes(build_plist(hour=hour, minute=minute))
    subprocess.run(["launchctl", "load", str(PLIST_PATH)], check=True)
    return PLIST_PATH


def uninstall(quiet=False) -> bool:
    """Unload and delete the schedule. Returns True if one existed."""
    if not PLIST_PATH.exists():
        if not quiet:
            print("No LABORIQ schedule is installed.")
        return False
    subprocess.run(["launchctl", "unload", str(PLIST_PATH)], check=False, capture_output=True)
    PLIST_PATH.unlink()
    return True
