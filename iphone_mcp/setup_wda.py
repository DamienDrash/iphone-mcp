# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""`iphone-mcp setup`: download, sign and build WebDriverAgent for your iPhone (macOS + Xcode)."""

from __future__ import annotations

import asyncio
import hashlib
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import paths
from .connection import coredevice_devices
from .i18n import t

WDA_REPO = "https://github.com/appium/WebDriverAgent.git"
WDA_REF = os.environ.get("IPHONE_MCP_WDA_REF", "v16.15.3")  # pinned, tested release
# What the pinned release must be, so a moved tag or a swapped download is noticed (appium/WebDriverAgent).
KNOWN_COMMITS = {"v16.15.3": "02cb92f0e93c8b021443bcbb8eeb80932c113220"}
PREBUILT_SHA256 = {"v16.15.3": "2176793538d902f6b1e61291e9997f68d306541f222ea715d256a7c6ce9d4fc5"}
SHA256_ENV = "IPHONE_MCP_WDA_SHA256"  # expected SHA-256 of the prebuilt download for another IPHONE_MCP_WDA_REF
COMMIT_ENV = "IPHONE_MCP_WDA_COMMIT"  # expected commit of the source for another IPHONE_MCP_WDA_REF


def expected_commit() -> str:
    commit = (os.environ.get(COMMIT_ENV) or KNOWN_COMMITS.get(WDA_REF, "")).strip().lower()
    if not commit:
        raise SetupError(
            f"No known commit for WebDriverAgent {WDA_REF}. Check the release on GitHub and set {COMMIT_ENV} "
            "to the full commit hash of that tag."
        )
    return commit


class SetupError(RuntimeError):
    pass


def several_iphones_hint(udid: str) -> str:
    """After setup: how to run one server per iPhone once more than one iPhone is set up."""
    devices = paths.configured_devices()
    if len(devices) < 2:
        return ""
    listing = "\n".join(
        f"  {d.get('name') or 'iPhone'}: {u}{t('setup.default_marker') if u == udid else ''}"
        for u, d in devices.items()
    )
    return (
        t("setup.several_iphones", listing=listing) + "\n"
        "  claude mcp add iphone-a -e IPHONE_MCP_UDID=<udid-a> -- uvx iphone-mcp"
    )


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def find_teams() -> list[str]:
    """Team IDs (certificate OU) of all 'Apple Development' signing certificates in the keychain."""
    out = _run(["security", "find-certificate", "-a", "-c", "Apple Development", "-p"]).stdout
    teams: list[str] = []
    for pem in re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", out, re.S):
        subject = _run(["openssl", "x509", "-noout", "-subject"], input=pem).stdout
        m = re.search(r"OU\s*=\s*([A-Z0-9]{10})", subject)
        if m and m.group(1) not in teams:
            teams.append(m.group(1))
    return teams


def pick_device(udid: str | None) -> dict:
    devices = asyncio.run(coredevice_devices())
    if udid:
        devices = [d for d in devices if d["udid"] == udid]
    reachable = [d for d in devices if d.get("tunnelState") != "unavailable"]
    if not reachable:
        known = "\n".join(f"  {d['name']} ({d['udid']}): {d.get('tunnelState')}" for d in devices) or "  " + t(
            "common.none"
        )
        raise SetupError(t("setup.err.no_reachable", known=known))
    if len(reachable) > 1:
        listing = "\n".join(f"  {d['name']}: {d['udid']}" for d in reachable)
        raise SetupError(t("setup.err.several_iphones", listing=listing))
    return reachable[0]


def _head() -> str:
    return _run(["git", "-C", str(paths.WDA_SRC), "rev-parse", "HEAD"]).stdout.strip().lower()


def ensure_source() -> None:
    expected = expected_commit()
    if (paths.WDA_SRC / "WebDriverAgent.xcodeproj").exists():
        if _head() == expected:
            return
        shutil.rmtree(paths.WDA_SRC)
    print(t("setup.downloading_source", ref=WDA_REF))
    paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
    r = _run(["git", "clone", "--depth", "1", "--branch", WDA_REF, WDA_REPO, str(paths.WDA_SRC)])
    if r.returncode:
        raise SetupError(f"git clone failed:\n{r.stderr}")
    if (commit := _head()) != expected:
        shutil.rmtree(paths.WDA_SRC, ignore_errors=True)
        raise SetupError(
            f"WebDriverAgent {WDA_REF} is commit {commit or '?'}, expected {expected}. "
            "The tag was moved or the download was changed; nothing was built."
        )


def build(udid: str, team: str, bundle_id: str) -> None:
    paths.LOG_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        "xcodebuild",
        "build-for-testing",
        "-project",
        str(paths.WDA_SRC / "WebDriverAgent.xcodeproj"),
        "-scheme",
        "WebDriverAgentRunner",
        "-destination",
        f"id={udid}",
        "-derivedDataPath",
        str(paths.WDA_DERIVED),
        "-allowProvisioningUpdates",
        f"DEVELOPMENT_TEAM={team}",
        "CODE_SIGN_STYLE=Automatic",
        f"PRODUCT_BUNDLE_IDENTIFIER={bundle_id}",
    ]
    print(t("setup.building"))
    with open(paths.BUILD_LOG, "w") as log:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        assert proc.stdout
        for line in proc.stdout:
            log.write(line)
            if " error:" in line or line.startswith("** ") or "requires a provisioning profile" in line:
                print("   " + line.rstrip())
        proc.wait()
    if proc.returncode or not list(paths.WDA_DERIVED.glob("Build/Products/*.xctestrun")):
        tail = "".join(paths.BUILD_LOG.read_text().splitlines(keepends=True)[-25:])
        raise SetupError(t("setup.err.build_failed", log=paths.BUILD_LOG, tail=tail))


# ---------------------------------------------------------------- without Xcode (Linux / Windows)
PREBUILT_URL = "https://github.com/appium/WebDriverAgent/releases/download/{ref}/WebDriverAgentRunner-Runner.zip"
UNSIGNED_IPA = paths.DATA_DIR / "WebDriverAgentRunner-unsigned.ipa"


def download_prebuilt() -> Path:
    """Appium's unsigned real-device build of WebDriverAgent, repackaged as an .ipa."""
    url = PREBUILT_URL.format(ref=WDA_REF)
    print(t("setup.downloading_prebuilt", ref=WDA_REF))
    paths.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "runner.zip"
        try:
            urllib.request.urlretrieve(url, zpath)
        except OSError as e:
            raise SetupError(t("setup.err.download_failed", url=url, error=e)) from None
        verify_sha256(zpath)
        # The zip holds "WebDriverAgentRunner-Runner.app/…"; an .ipa needs "Payload/<name>.app/…"
        with zipfile.ZipFile(zpath) as src, zipfile.ZipFile(UNSIGNED_IPA, "w", zipfile.ZIP_DEFLATED) as ipa:
            for item in src.infolist():
                if item.is_dir() or ".dSYM/" in item.filename:
                    continue
                target = zipfile.ZipInfo("Payload/" + item.filename.removeprefix("Payload/"), item.date_time)
                target.external_attr = item.external_attr  # keep the executable bit
                ipa.writestr(target, src.read(item), zipfile.ZIP_DEFLATED)
    return UNSIGNED_IPA


def verify_sha256(file: Path) -> None:
    """The prebuilt download must match the known checksum of the pinned release (or IPHONE_MCP_WDA_SHA256)."""
    expected = (os.environ.get(SHA256_ENV) or PREBUILT_SHA256.get(WDA_REF, "")).strip().lower()
    actual = hashlib.sha256(file.read_bytes()).hexdigest()
    if not expected:
        raise SetupError(
            f"No known checksum for WebDriverAgent {WDA_REF}. Check the release on GitHub and set "
            f"{SHA256_ENV} to the SHA-256 of WebDriverAgentRunner-Runner.zip (this download: {actual})."
        )
    if actual != expected:
        raise SetupError(f"Checksum mismatch for WebDriverAgent {WDA_REF}: got {actual}, expected {expected}.")


def ipa_bundle_id(ipa: Path) -> str:
    with zipfile.ZipFile(ipa) as z:
        plists = [n for n in z.namelist() if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", n)]
        if not plists:
            raise SetupError(t("setup.err.not_ipa", ipa=ipa))
        return plistlib.loads(z.read(plists[0]))["CFBundleIdentifier"]


def install_ipa(ipa: Path, udid: str | None) -> tuple[str, str]:
    """Install a signed WebDriverAgent .ipa over USB (any OS). Returns (udid, runner bundle id)."""
    import asyncio

    from pymobiledevice3.lockdown import create_using_usbmux
    from pymobiledevice3.services.installation_proxy import InstallationProxyService

    bundle = ipa_bundle_id(ipa)

    async def go() -> str:
        lockdown = await create_using_usbmux(udid)
        print(t("setup.installing", bundle=bundle, device=lockdown.display_name, ios=lockdown.product_version))
        await InstallationProxyService(lockdown).install_from_local(ipa)
        return str(lockdown.udid)

    try:
        return asyncio.run(go()), bundle
    except Exception as e:  # noqa: BLE001
        raise SetupError(t("setup.err.install_failed", error=repr(e))) from None


def run_without_xcode(udid: str | None, ipa: str | None) -> int:
    try:
        if not ipa:
            out = download_prebuilt()
            print(t("setup.unsigned_saved", path=out))
            print(t("setup.signing_help", ipa=out))
            return 0
        device, bundle = install_ipa(Path(ipa).expanduser(), udid or os.environ.get("IPHONE_MCP_UDID"))
        paths.save_device_setup(device, runner_bundle_id=bundle, launcher="pymobiledevice3", wda_ref=WDA_REF)
    except SetupError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    print(t("setup.installed", bundle=bundle))
    if hint := several_iphones_hint(device):
        print(hint)
    print(t("setup.sponsor"))
    return 0


# ---------------------------------------------------------------- with Xcode (macOS)
def run(
    udid: str | None = None,
    team: str | None = None,
    bundle_id: str | None = None,
    prebuilt: bool = False,
    ipa: str | None = None,
) -> int:
    if ipa or prebuilt or not paths.IS_MAC:
        return run_without_xcode(udid, ipa)
    try:
        if not shutil.which("xcodebuild"):
            raise SetupError(t("setup.err.no_xcode"))

        dev = pick_device(udid or os.environ.get("IPHONE_MCP_UDID"))
        if dev.get("developerMode") not in (None, "enabled"):
            print(t("setup.devmode_off"))

        team = team or os.environ.get("IPHONE_MCP_TEAM_ID")
        if not team:
            teams = find_teams()
            if not teams:
                raise SetupError(t("setup.err.no_certificate"))
            if len(teams) > 1:
                raise SetupError(t("setup.err.several_teams", teams=", ".join(teams)))
            team = teams[0]

        previous = paths.wda_config(dev["udid"])
        bundle_id = (
            bundle_id
            or os.environ.get("IPHONE_MCP_BUNDLE_ID")
            or (previous.get("bundle_id") if previous.get("team") == team else None)
            or f"com.iphonemcp.{team.lower()}.wda"
        )

        print(t("setup.device", name=dev["name"], udid=dev["udid"], ios=dev.get("os") or "?"))
        print(t("setup.team", team=team))
        print(t("setup.bundle_id", bundle=bundle_id))
        ensure_source()
        build(dev["udid"], team, bundle_id)
        paths.save_device_setup(
            dev["udid"],
            name=dev.get("name"),
            team=team,
            bundle_id=bundle_id,
            derived_data=str(paths.WDA_DERIVED),
            wda_ref=WDA_REF,
            runner_bundle_id=f"{bundle_id}.xctrunner",
            launcher="xcodebuild",
        )
    except SetupError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1

    print(t("setup.done"))
    if hint := several_iphones_hint(dev["udid"]):
        print(hint)
    print(t("setup.sponsor"))
    return 0
