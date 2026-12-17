"""Make the Common_tools test-kit (fakes.py) importable from every test.

Looks in $TEST_KIT, then a Common_tools clone beside this repo, then
/opt/tools/test-kit. precheck.sh already puts the kit on PYTHONPATH; this
covers running pytest by hand. Missing kit is left to the test that needs it,
so the Home Assistant suite in tests/vesync/ still runs without one.
"""
import os
import sys
from pathlib import Path

_candidates = [
    os.environ.get("TEST_KIT", ""),
    str(Path(__file__).resolve().parents[2] / "Common_tools" / "test-kit"),
    "/opt/tools/test-kit",
]
for _kit in _candidates:
    if _kit and (Path(_kit) / "fakes.py").is_file():
        if _kit not in sys.path:
            sys.path.insert(0, _kit)
        break