# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp setup` with Xcode and without, with every external command mocked."""

import hashlib
import io
import json
import plistlib
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from iphone_mcp import paths, setup_wda
from iphone_mcp.i18n import t

UDID = "00008130-000A0A0A0A0A0A0A"
OTHER = "00008130-000B0B0B0B0B0B0B"
TEAM = "ABCDE12345"


def completed(stdout="", returncode=0, stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


def devices(monkeypatch, found):
    async def coredevice_devices():
        return list(found)

    monkeypatch.setattr(setup_wda, "coredevice_devices", coredevice_devices)


# ---------------------------------------------------------------- helpers
def test_run_helper_captures_text_output(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(cmd=cmd, **kw)
        return completed("out")

    monkeypatch.setattr(setup_wda.subprocess, "run", fake_run)
    assert setup_wda._run(["git", "status"], input="x").stdout == "out"
    assert seen == {"cmd": ["git", "status"], "capture_output": True, "text": True, "input": "x"}


def test_find_teams_reads_unique_team_ids_from_certificates(monkeypatch):
    pem = "-----BEGIN CERTIFICATE-----\n{}\n-----END CERTIFICATE-----"
    subjects = {
        "one": "subject=UID=X, CN=Apple Development: A, OU=ABCDE12345, O=A",
        "two": "subject=UID=Y, CN=Apple Development: B, OU = FGHIJ67890, O=B",
        "dup": "subject=CN=Apple Development: A, OU=ABCDE12345",
        "none": "subject=CN=Something else",
    }
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd[0])
        if cmd[0] == "security":
            return completed("\n".join(pem.format(k) for k in subjects))
        key = kw["input"].split("\n")[1]
        return completed(subjects[key])

    monkeypatch.setattr(setup_wda, "_run", fake_run)
    assert setup_wda.find_teams() == ["ABCDE12345", "FGHIJ67890"]
    assert calls == ["security"] + ["openssl"] * 4


def test_several_iphones_hint(isolated_paths):
    paths.save_device_setup(UDID, name="Phone A")
    assert setup_wda.several_iphones_hint(UDID) == ""
    paths.save_device_setup(OTHER)
    hint = setup_wda.several_iphones_hint(OTHER)
    assert f"Phone A: {UDID}\n" in hint
    assert f"iPhone: {OTHER}  (default, just set up)" in hint
    assert "IPHONE_MCP_UDID" in hint


# ---------------------------------------------------------------- pick_device
def test_pick_device_without_reachable_iphone(monkeypatch):
    devices(monkeypatch, [{"udid": UDID, "name": "A", "tunnelState": "unavailable"}])
    with pytest.raises(setup_wda.SetupError, match="No reachable iPhone") as e:
        setup_wda.pick_device(None)
    assert f"A ({UDID}): unavailable" in str(e.value)
    devices(monkeypatch, [])
    with pytest.raises(setup_wda.SetupError, match="  none"):
        setup_wda.pick_device(None)


def test_pick_device_needs_udid_with_several_iphones(monkeypatch):
    found = [
        {"udid": UDID, "name": "A", "tunnelState": "connected"},
        {"udid": OTHER, "name": "B", "tunnelState": "disconnected"},
    ]
    devices(monkeypatch, found)
    with pytest.raises(setup_wda.SetupError, match="pick one with --udid") as e:
        setup_wda.pick_device(None)
    assert f"B: {OTHER}" in str(e.value)
    assert setup_wda.pick_device(OTHER)["name"] == "B"


# ---------------------------------------------------------------- source and build
PINNED = setup_wda.KNOWN_COMMITS[setup_wda.WDA_REF]


def test_ensure_source_keeps_matching_checkout(isolated_paths, monkeypatch):
    (paths.WDA_SRC / "WebDriverAgent.xcodeproj").mkdir(parents=True)
    calls = []
    monkeypatch.setattr(setup_wda, "_run", lambda cmd, **kw: calls.append(cmd) or completed(PINNED + "\n"))
    setup_wda.ensure_source()
    assert len(calls) == 1 and calls[0][3:] == ["rev-parse", "HEAD"]
    assert paths.WDA_SRC.exists()


def test_ensure_source_needs_a_commit_for_other_releases(isolated_paths, monkeypatch):
    monkeypatch.setattr(setup_wda, "WDA_REF", "v99.0.0")
    calls = []
    monkeypatch.setattr(setup_wda, "_run", lambda cmd, **kw: calls.append(cmd) or completed("abc\n"))
    with pytest.raises(setup_wda.SetupError, match="IPHONE_MCP_WDA_COMMIT"):
        setup_wda.ensure_source()
    assert calls == []  # nothing is downloaded without a commit to check against
    monkeypatch.setenv("IPHONE_MCP_WDA_COMMIT", "ABC")
    setup_wda.ensure_source()  # clone, then rev-parse matches "abc"
    assert calls[0][1] == "clone"


def test_ensure_source_replaces_other_version(isolated_paths, monkeypatch, capsys):
    (paths.WDA_SRC / "WebDriverAgent.xcodeproj").mkdir(parents=True)
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        if "rev-parse" in cmd:
            return completed(("0" * 40 if len(calls) == 1 else PINNED) + "\n")  # old checkout, then the clone
        return completed()

    monkeypatch.setattr(setup_wda, "_run", fake_run)
    setup_wda.ensure_source()
    assert not paths.WDA_SRC.exists()  # old checkout removed before cloning
    assert calls[1] == [
        "git",
        "clone",
        "--depth",
        "1",
        "--branch",
        setup_wda.WDA_REF,
        setup_wda.WDA_REPO,
        str(paths.WDA_SRC),
    ]
    assert f"Downloading WebDriverAgent {setup_wda.WDA_REF}" in capsys.readouterr().out


def test_ensure_source_rejects_a_moved_tag(isolated_paths, monkeypatch):
    def fake_run(cmd, **kw):
        if "clone" in cmd:
            (paths.WDA_SRC / "WebDriverAgent.xcodeproj").mkdir(parents=True)
            return completed()
        return completed("0" * 40 + "\n")  # rev-parse: not the pinned commit

    monkeypatch.setattr(setup_wda, "_run", fake_run)
    with pytest.raises(setup_wda.SetupError, match="expected 02cb92f0"):
        setup_wda.ensure_source()
    assert not paths.WDA_SRC.exists()  # nothing unverified is left to build


def test_ensure_source_reports_clone_failure(isolated_paths, monkeypatch):
    monkeypatch.setattr(setup_wda, "_run", lambda cmd, **kw: completed(returncode=128, stderr="network down"))
    with pytest.raises(setup_wda.SetupError, match="git clone failed:\nnetwork down"):
        setup_wda.ensure_source()


class FakeBuild:
    lines: list[str] = []
    returncode = 0
    cmd: list[str] = []
    make_xctestrun = True

    def __init__(self, cmd, **kw):
        FakeBuild.cmd = cmd
        self.stdout = iter(FakeBuild.lines)

    def wait(self):
        if FakeBuild.make_xctestrun:
            products = paths.WDA_DERIVED / "Build" / "Products"
            products.mkdir(parents=True, exist_ok=True)
            (products / "WDA.xctestrun").write_text("", encoding="utf-8")
        return FakeBuild.returncode


def test_build_logs_output_and_shows_errors(isolated_paths, monkeypatch, capsys):
    FakeBuild.lines = ["compiling\n", "x.m:1: error: boom\n", "** TEST BUILD SUCCEEDED **\n"]
    FakeBuild.returncode, FakeBuild.make_xctestrun = 0, True
    monkeypatch.setattr(setup_wda.subprocess, "Popen", FakeBuild)
    setup_wda.build(UDID, TEAM, "com.example.wda")
    assert f"DEVELOPMENT_TEAM={TEAM}" in FakeBuild.cmd and f"id={UDID}" in FakeBuild.cmd
    assert "PRODUCT_BUNDLE_IDENTIFIER=com.example.wda" in FakeBuild.cmd
    assert paths.BUILD_LOG.read_text(encoding="utf-8") == "".join(FakeBuild.lines)
    out = capsys.readouterr().out
    assert "   x.m:1: error: boom" in out and "** TEST BUILD SUCCEEDED **" in out and "compiling" not in out


def test_build_failure_shows_log_tail(isolated_paths, monkeypatch):
    FakeBuild.lines = [f"line {i}\n" for i in range(40)]
    FakeBuild.returncode, FakeBuild.make_xctestrun = 65, False
    monkeypatch.setattr(setup_wda.subprocess, "Popen", FakeBuild)
    with pytest.raises(setup_wda.SetupError, match="Build failed") as e:
        setup_wda.build(UDID, TEAM, "com.example.wda")
    assert "line 39" in str(e.value) and "line 14\n" not in str(e.value)


# ---------------------------------------------------------------- without Xcode
def runner_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("WebDriverAgentRunner-Runner.app/", "")
        z.writestr("WebDriverAgentRunner-Runner.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "x"}))
        z.writestr("WebDriverAgentRunner-Runner.app.dSYM/Contents/Info.plist", "debug")
        z.writestr("Payload/Other.app/binary", "bin")
    return buf.getvalue()


def serve_download(monkeypatch, data: bytes, urls: list | None = None) -> None:
    def urlretrieve(url, target):
        if urls is not None:
            urls.append(url)
        Path(target).write_bytes(data)

    monkeypatch.setattr(setup_wda.urllib.request, "urlretrieve", urlretrieve)


def test_download_prebuilt_repackages_as_ipa(isolated_paths, monkeypatch):
    urls: list[str] = []
    data = runner_zip()
    monkeypatch.setitem(setup_wda.PREBUILT_SHA256, setup_wda.WDA_REF, hashlib.sha256(data).hexdigest())
    serve_download(monkeypatch, data, urls)
    ipa = setup_wda.download_prebuilt()
    assert ipa == setup_wda.UNSIGNED_IPA
    assert urls == [setup_wda.PREBUILT_URL.format(ref=setup_wda.WDA_REF)]
    with zipfile.ZipFile(ipa) as z:
        assert sorted(z.namelist()) == [
            "Payload/Other.app/binary",
            "Payload/WebDriverAgentRunner-Runner.app/Info.plist",
        ]
    assert setup_wda.ipa_bundle_id(ipa) == "x"


def test_download_prebuilt_rejects_a_changed_file(isolated_paths, monkeypatch):
    serve_download(monkeypatch, runner_zip())  # does not match the pinned release's checksum
    with pytest.raises(setup_wda.SetupError, match="Checksum mismatch"):
        setup_wda.download_prebuilt()
    assert not setup_wda.UNSIGNED_IPA.exists()


def test_download_prebuilt_needs_a_checksum_for_other_releases(isolated_paths, monkeypatch):
    data = runner_zip()
    monkeypatch.setattr(setup_wda, "WDA_REF", "v99.0.0")
    serve_download(monkeypatch, data)
    with pytest.raises(setup_wda.SetupError, match="IPHONE_MCP_WDA_SHA256"):
        setup_wda.download_prebuilt()
    monkeypatch.setenv("IPHONE_MCP_WDA_SHA256", hashlib.sha256(data).hexdigest().upper())
    assert setup_wda.download_prebuilt() == setup_wda.UNSIGNED_IPA


def test_download_prebuilt_reports_network_errors(isolated_paths, monkeypatch):
    def urlretrieve(url, target):
        raise OSError("no route to host")

    monkeypatch.setattr(setup_wda.urllib.request, "urlretrieve", urlretrieve)
    with pytest.raises(setup_wda.SetupError, match="Download failed .*no route to host"):
        setup_wda.download_prebuilt()


def make_ipa(path, bundle="com.example.wda.xctrunner"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Payload/Runner.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": bundle}))
    return path


def fake_install(monkeypatch, fail=None):
    installed = []

    async def create_using_usbmux(udid):
        if fail:
            raise fail
        return SimpleNamespace(udid=udid or UDID, display_name="Test Phone", product_version="18.2")

    class Proxy:
        def __init__(self, lockdown):
            self.lockdown = lockdown

        async def install_from_local(self, ipa):
            installed.append((self.lockdown.udid, ipa))

    monkeypatch.setattr("pymobiledevice3.lockdown.create_using_usbmux", create_using_usbmux)
    monkeypatch.setattr("pymobiledevice3.services.installation_proxy.InstallationProxyService", Proxy)
    return installed


def test_install_ipa_over_usb(tmp_path, monkeypatch, capsys):
    ipa = make_ipa(tmp_path / "signed.ipa")
    installed = fake_install(monkeypatch)
    assert setup_wda.install_ipa(ipa, None) == (UDID, "com.example.wda.xctrunner")
    assert installed == [(UDID, ipa)]
    assert "Installing com.example.wda.xctrunner on Test Phone (iOS 18.2)" in capsys.readouterr().out


def test_install_ipa_explains_failures(tmp_path, monkeypatch):
    fake_install(monkeypatch, fail=ConnectionError("no device"))
    with pytest.raises(setup_wda.SetupError, match="Installing failed: ConnectionError"):
        setup_wda.install_ipa(make_ipa(tmp_path / "signed.ipa"), UDID)


def test_setup_prebuilt_prints_signing_help(isolated_paths, monkeypatch, capsys):
    monkeypatch.setattr(setup_wda, "download_prebuilt", lambda: setup_wda.UNSIGNED_IPA)
    assert setup_wda.run(prebuilt=True) == 0
    out = capsys.readouterr().out
    assert f"Unsigned WebDriverAgent saved to {setup_wda.UNSIGNED_IPA}" in out
    assert f"-o signed.ipa {setup_wda.UNSIGNED_IPA}" in out and "iphone-mcp setup --ipa signed.ipa" in out


def test_setup_with_ipa_records_runner(isolated_paths, monkeypatch, capsys):
    paths.save_device_setup(OTHER, name="Phone B")
    ipa = make_ipa(isolated_paths / "signed.ipa")
    fake_install(monkeypatch)
    monkeypatch.setenv("IPHONE_MCP_UDID", UDID)
    assert setup_wda.run(ipa=str(ipa)) == 0
    cfg = paths.wda_config(UDID)
    assert cfg["runner_bundle_id"] == "com.example.wda.xctrunner" and cfg["launcher"] == "pymobiledevice3"
    assert paths.load(paths.WDA_FILE)["udid"] == UDID
    out = capsys.readouterr().out
    assert "✓ Installed. iphone-mcp will start com.example.wda.xctrunner without Xcode." in out
    assert "iPhones set up so far" in out and t("setup.sponsor") in out


def test_setup_with_bad_ipa_fails(isolated_paths, tmp_path, capsys):
    bad = tmp_path / "bad.ipa"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("readme.txt", "no app")
    assert setup_wda.run(ipa=str(bad)) == 1
    assert "does not look like an iOS app" in capsys.readouterr().err
    assert not paths.WDA_FILE.exists()


# ---------------------------------------------------------------- with Xcode
@pytest.fixture
def mac(isolated_paths, monkeypatch):
    """macOS with Xcode, one reachable iPhone and one signing team; records source and build steps."""
    steps = []
    monkeypatch.setattr(paths, "IS_MAC", True)
    monkeypatch.setattr(setup_wda.shutil, "which", lambda name: "/usr/bin/" + name)
    devices(monkeypatch, [{"udid": UDID, "name": "Test Phone", "os": "18.2", "tunnelState": "connected"}])
    monkeypatch.setattr(setup_wda, "find_teams", lambda: [TEAM])
    monkeypatch.setattr(setup_wda, "ensure_source", lambda: steps.append("source"))
    monkeypatch.setattr(setup_wda, "build", lambda *a: steps.append(("build", *a)))
    return steps


def test_setup_with_xcode_builds_and_records(mac, capsys):
    assert setup_wda.run() == 0
    bundle = f"com.iphonemcp.{TEAM.lower()}.wda"
    assert mac == ["source", ("build", UDID, TEAM, bundle)]
    cfg = paths.wda_config(UDID)
    assert cfg["team"] == TEAM and cfg["bundle_id"] == bundle and cfg["runner_bundle_id"] == bundle + ".xctrunner"
    assert cfg["launcher"] == "xcodebuild" and cfg["derived_data"] == str(paths.WDA_DERIVED)
    out = capsys.readouterr().out
    assert f"→ iPhone:    Test Phone ({UDID}), iOS 18.2" in out and "✓ Done." in out
    assert "Developer Mode looks disabled" not in out


def test_setup_with_xcode_reuses_bundle_id_of_same_team(mac, monkeypatch, capsys):
    paths.save_device_setup(UDID, team=TEAM, bundle_id="com.mine.wda")
    devices(monkeypatch, [{"udid": UDID, "name": "P", "tunnelState": "connected", "developerMode": "disabled"}])
    assert setup_wda.run() == 0
    assert mac[-1] == ("build", UDID, TEAM, "com.mine.wda")
    assert "Developer Mode looks disabled" in capsys.readouterr().out


def test_setup_with_xcode_uses_explicit_team(mac, monkeypatch):
    monkeypatch.setattr(setup_wda, "find_teams", lambda: pytest.fail("teams must not be looked up"))
    assert setup_wda.run(team="ZZZZZ99999", bundle_id="com.x.wda") == 0
    assert mac[-1] == ("build", UDID, "ZZZZZ99999", "com.x.wda")


@pytest.mark.parametrize(
    ("teams", "message"),
    [([], "No 'Apple Development' certificate found"), ([TEAM, "FGHIJ67890"], "Several teams found")],
)
def test_setup_with_xcode_needs_exactly_one_team(mac, monkeypatch, capsys, teams, message):
    monkeypatch.setattr(setup_wda, "find_teams", lambda: teams)
    assert setup_wda.run() == 1
    assert message in capsys.readouterr().err
    assert mac == [] and not paths.WDA_FILE.exists()


def test_setup_without_xcode_installed(mac, monkeypatch, capsys):
    monkeypatch.setattr(setup_wda.shutil, "which", lambda name: None)
    assert setup_wda.run() == 1
    assert "Xcode not found" in capsys.readouterr().err


def test_setup_with_xcode_prints_several_iphones_hint(mac, capsys):
    (paths.WDA_FILE.parent).mkdir(parents=True, exist_ok=True)
    paths.WDA_FILE.write_text(json.dumps({"udid": OTHER, "name": "Old"}), encoding="utf-8")
    assert setup_wda.run() == 0
    out = capsys.readouterr().out
    assert f"Old: {OTHER}" in out and f"{UDID}  (default, just set up)" in out
