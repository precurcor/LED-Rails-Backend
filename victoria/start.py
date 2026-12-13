"""Interactive local launcher. A typed API key is held for this process only."""

from pathlib import Path
from getpass import getpass
import os, sys
import server

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    if "--live" in sys.argv:
        sys.argv.remove("--live")
        if not os.getenv("VIC_GTFS_KEY"):
            os.environ["VIC_GTFS_KEY"] = getpass(
                "Transport Victoria KeyID (hidden, Enter for timetable only): "
            ).strip()
    if "--build" in sys.argv:
        import subprocess

        raise SystemExit(
            subprocess.call(
                [sys.executable, "-m", "platformio", "run", "-d", str(ROOT / "firmware")]
            )
        )
    if "--refresh" in sys.argv:
        import refresh, prepare

        refresh.refresh([])
        prepare.main()
    else:
        sys.argv.append("--open")
        server.main()
