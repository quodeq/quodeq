"""The pinned Apple Team ID: release DMGs signed by the Quodeq team are the
only ones the engine installs, and an empty pin keeps self-update dormant.

Unlike test_selfupdate, these tests leave ``team_id`` unset so the module
constant is what gets checked. Reuses test_selfupdate's engine helpers.
"""
from __future__ import annotations

import plistlib
from pathlib import Path
from unittest.mock import patch

from quodeq.update import selfupdate

from tests.update.test_selfupdate import (
    DMG_URL,
    _FakeCommands,
    _fake_download,
    _make_bundle,
    _reset_state,  # noqa: F401 -- pytest autouse fixture, reused here
)

QUODEQ_TEAM_ID = "GYQ5CD396B"


def _installed_version(app: Path) -> str:
    return plistlib.loads((app / "Contents" / "Info.plist").read_bytes())["CFBundleShortVersionString"]


def _run_with_default_pin(tmp_path: Path, signed_by: str) -> Path:
    """Run the engine against a DMG whose app reports *signed_by*, using the pin."""
    install_app = _make_bundle(tmp_path / "Applications", version="1.10.1")
    fake = _FakeCommands(mount_root=tmp_path / "mnt-root", team_id=signed_by)
    with (
        patch("quodeq.update.selfupdate._mountpoint_for_tests", tmp_path / "mnt-root"),
        patch("quodeq.update.selfupdate.subprocess.run", side_effect=fake),
        patch("quodeq.update.selfupdate.subprocess.Popen"),
        patch("quodeq.update.selfupdate._download_file", _fake_download(tmp_path)),
        patch("quodeq.update.selfupdate._request_app_exit", lambda: None),
    ):
        assert selfupdate.start(DMG_URL, "1.11.0", install_app=install_app) is True
        selfupdate._join_for_tests()
    return install_app


def test_pin_is_the_quodeq_developer_id_team() -> None:
    assert selfupdate.EXPECTED_TEAM_ID == QUODEQ_TEAM_ID


def test_describe_uses_the_pin_when_no_team_is_passed(tmp_path: Path) -> None:
    app = _make_bundle(tmp_path)
    result = selfupdate.describe(
        DMG_URL, frozen=True, platform="darwin",
        executable=str(app / "Contents" / "MacOS" / "Quodeq"),
    )
    assert (result["supported"], result["reason"]) == (True, None)


def test_app_signed_by_the_quodeq_team_is_installed(tmp_path: Path) -> None:
    install_app = _run_with_default_pin(tmp_path, signed_by=QUODEQ_TEAM_ID)
    assert selfupdate.describe(DMG_URL)["phase"] == "relaunching"
    assert _installed_version(install_app) == "1.11.0"


def test_app_signed_by_another_team_is_refused(tmp_path: Path) -> None:
    install_app = _run_with_default_pin(tmp_path, signed_by="ABCDE12345")
    status = selfupdate.describe(DMG_URL)
    assert status["phase"] == "error"
    assert status["error"] == "The downloaded update is signed by an unexpected developer"
    assert _installed_version(install_app) == "1.10.1"


def test_empty_pin_keeps_self_update_dormant(tmp_path: Path) -> None:
    app = _make_bundle(tmp_path)
    with patch("quodeq.update.selfupdate.EXPECTED_TEAM_ID", ""):
        result = selfupdate.describe(
            DMG_URL, frozen=True, platform="darwin",
            executable=str(app / "Contents" / "MacOS" / "Quodeq"),
        )
        started = selfupdate.start(DMG_URL, "1.11.0", install_app=app)
    assert (result["supported"], result["reason"]) == (False, "no_team_id")
    assert started is False
    assert selfupdate.describe(DMG_URL)["phase"] == "idle"
