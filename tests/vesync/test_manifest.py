"""Tests for the integration manifest."""

import json
from pathlib import Path

from homeassistant.components import vesync


def test_pyvesync_pinned() -> None:
    """The manifest pins the pyvesync release the tests run against."""
    manifest = json.loads(
        (Path(vesync.__file__).parent / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["requirements"] == ["pyvesync==3.5.1"]
