# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Command line: `iphone-mcp [serve [--http]|setup|doctor|selftest|start|stop]`."""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__, i18n, paths
from .i18n import t


def _doctor() -> int:
    from . import updates
    from .connection import Connection, coredevice_devices, usbmux_devices_all
    from .setup_wda import find_teams

    ok = True

    def line(good: bool | None, text: str) -> None:
        nonlocal ok
        mark = "✓" if good else ("•" if good is None else "✗")
        ok = ok and good is not False
        print(f"{mark} {text}")

    line(True, t("doctor.version", version=__version__, platform=sys.platform))
    if latest := updates.newer_version():
        line(None, t("doctor.update", latest=latest, url=updates.HELP_URL))
    line(None, t("doctor.language", name=i18n.LANGUAGES[i18n.language()], codes=", ".join(i18n.LANGUAGES)))
    if paths.IS_MAC:
        xb = shutil.which("xcodebuild")
        ver = (
            subprocess.run(["xcodebuild", "-version"], capture_output=True, text=True).stdout.split("\n")[0]
            if xb
            else ""
        )
        line(bool(ver), ver or t("doctor.no_xcode"))
        teams = find_teams()
        line(
            bool(teams),
            t("doctor.teams", teams=", ".join(teams)) if teams else t("doctor.no_certificate"),
        )
    conn = Connection()
    configured = paths.configured_devices()

    def tags(udid: str | None) -> str:
        marks = []
        if udid and udid == conn.udid:
            marks.append(t("doctor.tag_controlled"))
        if udid in configured:
            marks.append(t("doctor.tag_setup"))
        return f" [{', '.join(marks)}]" if marks else ""

    if paths.IS_MAC:
        devices = asyncio.run(coredevice_devices())
        if not devices:
            line(False, t("doctor.no_iphone"))
        for d in devices:
            reach = d.get("tunnelState") != "unavailable"
            transport = str(d.get("transportType") or "-")
            via = {"wired": t("common.cable"), "localNetwork": t("common.wifi")}.get(transport, transport)
            line(
                reach,
                t(
                    "doctor.device",
                    name=d["name"],
                    model=d.get("model"),
                    ios=d.get("os"),
                    udid=d.get("udid"),
                    state=d.get("tunnelState"),
                    via=via,
                    devmode=d.get("developerMode"),
                    tags=tags(d.get("udid")),
                ),
            )
    else:
        line(None, t("doctor.not_mac"))
    for dev in asyncio.run(usbmux_devices_all()):
        line(True, t("doctor.usbmux", serial=dev.serial, via=dev.connection_type, tags=tags(dev.serial)))
    if conn.udid:
        line(True, t("doctor.controls", udid=conn.udid, source=conn.udid_source))
    if len(configured) > 1 and not os.environ.get("IPHONE_MCP_UDID"):
        line(None, t("doctor.several", count=len(configured)))

    from . import policy

    try:
        active = policy.load()
        line(None, active.summary() if active else t("doctor.no_policy"))
    except policy.PolicyError as e:
        line(False, t("doctor.policy_invalid", error=e))

    cfg = paths.wda_config(conn.udid)
    launcher = conn.launcher
    if launcher == "xcodebuild":
        built = bool(list(paths.WDA_DERIVED.glob("Build/Products/*.xctestrun")))
        names = ", ".join(f"{d['name']} ({u})" if d.get("name") else u for u, d in configured.items()) or cfg.get(
            "udid"
        )
        line(
            built,
            t("doctor.built", team=cfg.get("team"), names=names) if built else t("doctor.not_built"),
        )
    else:
        runner = cfg.get("runner_bundle_id")
        line(
            bool(runner) or None,
            t("doctor.runner", runner=runner) if runner else t("doctor.no_runner"),
        )
    line(True, t("doctor.keep_awake", state=t("common.on") if conn.keep_awake else t("common.off")))
    from . import autounlock

    line(None, t("doctor.auto_unlock", state=t("common.on") if autounlock.enabled(conn.udid) else t("common.off")))

    async def probe() -> tuple[bool, str]:
        try:
            await conn.get()
            return True, t("doctor.reachable", transport=conn.transport)
        except Exception as e:  # noqa: BLE001
            return False, t("doctor.not_running", reason=str(e).split(".")[0])

    reachable, msg = asyncio.run(probe())
    line(True if reachable else None, msg)
    return 0 if ok else 1


def _start() -> int:
    from .connection import Connection

    async def go() -> str:
        conn = Connection()
        conn.owner = "cli"  # started by hand: keep it running when MCP servers exit
        return await conn.start_wda()

    try:
        print(asyncio.run(go()))
        print(t("start.background"))
        return 0
    except Exception as e:  # noqa: BLE001
        print(f"✗ {e}", file=sys.stderr)
        return 1


def _stop() -> int:
    from .connection import Connection

    print(asyncio.run(Connection().stop_wda()))
    return 0


def _auto_unlock(action: str, udid: str | None) -> int:
    import getpass

    from . import autounlock
    from .connection import Connection

    udid = udid or Connection().udid
    name = udid or t("unlock.default_name")
    if action == "status":
        print(t("unlock.status", name=name, state=t("common.on") if autounlock.enabled(udid) else t("common.off")))
        remote = t("unlock.remote_allowed") if autounlock.remote_allowed() else t("unlock.remote_off")
        print(t("unlock.remote", state=remote))
        return 0
    if action == "off":
        print(t("unlock.off_deleted" if autounlock.clear(udid) else "unlock.off", name=name))
        return 0
    if not sys.stdin.isatty():
        print(t("unlock.need_tty"), file=sys.stderr)
        return 2
    print(t("unlock.warning"))
    yes = t("unlock.yes_word")
    if input(t("unlock.confirm", yes=yes, name=name)).strip().lower() not in ("yes", yes.lower()):
        print(t("unlock.nothing_changed"))
        return 1
    first = getpass.getpass(t("unlock.passcode_prompt"))
    if first != getpass.getpass(t("unlock.again_prompt")):
        print(t("unlock.differ"), file=sys.stderr)
        return 1
    try:
        autounlock.store(udid, first)
    except autounlock.AutoUnlockError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    print(t("unlock.on", name=name))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="iphone-mcp",
        description="Control a real iPhone from MCP clients.",
        epilog="Docs: https://github.com/DamienDrash/iphone-mcp · Sponsor: https://github.com/sponsors/DamienDrash",
    )
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    p_serve = sub.add_parser("serve", help="run the MCP server on stdio (default), or over HTTP for remote access")
    p_serve.add_argument(
        "--http",
        action="store_true",
        help="serve Streamable HTTP at /mcp with a bearer token, for agents on other machines (README 'Remote access')",
    )
    p_serve.add_argument("--host", help="address to listen on with --http (default 127.0.0.1; 0.0.0.0 = all networks)")
    p_serve.add_argument("--port", type=int, help="port for --http (default 8765)")
    p_serve.add_argument("--new-token", action="store_true", help="with --http: replace the stored access token")
    p_setup = sub.add_parser("setup", help="build and install WebDriverAgent on your iPhone (macOS)")
    p_setup.add_argument("--udid", help="device UDID if several iPhones are connected")
    p_setup.add_argument("--team", help="Apple team ID used for signing")
    p_setup.add_argument("--bundle-id", help="bundle ID for the WebDriverAgent runner")
    p_setup.add_argument(
        "--prebuilt",
        action="store_true",
        help="no Xcode: download Appium's prebuilt WebDriverAgent for you to sign (default on Linux/Windows)",
    )
    p_setup.add_argument("--ipa", help="no Xcode: install this signed WebDriverAgent .ipa over USB")
    sub.add_parser("doctor", help="check Xcode, signing, iPhone and connection")
    p_selftest = sub.add_parser("selftest", help="exercise the tools on the iPhone with harmless actions")
    p_selftest.add_argument(
        "--extended",
        action="store_true",
        help="also type into the Settings search, open example.com and close the browser again",
    )
    sub.add_parser("start", help="start WebDriverAgent without an MCP client")
    sub.add_parser("stop", help="stop WebDriverAgent")
    p_mirror = sub.add_parser("mirror", help="show the live iPhone screen, control it and pause the agent (iOS 27)")
    p_mirror.add_argument("--udid", help="device UDID if several iPhones are set up")
    p_mirror.add_argument("--port", type=int, default=8770, help="local port (default 8770)")
    p_mirror.add_argument("--view-only", action="store_true", help="only watch and pause the agent, no touch or keys")
    p_mirror.add_argument(
        "--browser",
        dest="show",
        action="store_const",
        const="browser",
        default="window",
        help="open in the browser instead of a floating window",
    )
    p_mirror.add_argument(
        "--no-open", dest="show", action="store_const", const="none", help="print the link, open nothing"
    )
    p_skill = sub.add_parser("skill", help="print the guide for AI agents (SKILL.md), or install it for your client")
    p_skill.add_argument("folder", nargs="?", type=Path, help="your client's folder of skills, e.g. ~/.claude/skills")
    p_unlock = sub.add_parser(
        "auto-unlock",
        help="let iphone-mcp enter the passcode when the iPhone is locked (off by default; read the warning)",
    )
    p_unlock.add_argument("action", choices=["on", "off", "status"])
    p_unlock.add_argument("--udid", help="device UDID if several iPhones are set up")
    args = parser.parse_args(argv)

    if args.command == "setup":
        from .setup_wda import run

        return run(args.udid, args.team, args.bundle_id, prebuilt=args.prebuilt, ipa=args.ipa)
    if args.command == "doctor":
        return _doctor()
    if args.command == "skill":
        from . import skills

        if args.folder:
            print(skills.install(args.folder))
        else:
            sys.stdout.buffer.write(skills.text().encode())
        return 0
    if args.command == "selftest":
        from .selftest import run as selftest

        return selftest(extended=args.extended)
    if args.command == "start":
        return _start()
    if args.command == "stop":
        return _stop()
    if args.command == "mirror":
        from .mirror import run as mirror

        return mirror(args.udid, args.port, args.view_only, args.show)
    if args.command == "auto-unlock":
        return _auto_unlock(args.action, args.udid)
    if args.command == "serve" and args.http:
        from .remote import serve_http

        return serve_http(host=args.host or "127.0.0.1", port=args.port or 8765, new_token=args.new_token)
    if args.command == "serve" and (args.host or args.port or args.new_token):
        parser.error("--host, --port and --new-token need --http")

    from .server import serve

    serve()
    return 0


if __name__ == "__main__":
    sys.exit(main())
