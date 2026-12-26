# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Write iphone_mcp/app_names.json: the names of Apple's apps in every language Apple ships.

Run on a Mac with an iOS simulator runtime installed (no simulator is booted): uv run python scripts/app_names.py
The names are read from the apps' own InfoPlist files, never translated by hand. macOS fills in for the apps the
simulator lacks (Phone, Stocks, Find My, ...). A name that means different apps in different languages is left
out, so that the iPhone's own app list decides.
"""

from __future__ import annotations

import json
import plistlib
from collections import defaultdict
from pathlib import Path

from iphone_mcp.server import APPLE_APP_NAMES, KNOWN_APPS, app_key

SIM = "Library/Developer/CoreSimulator/Profiles/Runtimes/iOS*.simruntime/Contents/Resources/RuntimeRoot/Applications"
MAC = Path("/System/Applications")
# bundle ID on the iPhone: (app in the simulator, app in macOS)
APPS = {
    "com.apple.AppStore": ("AppStore", "App Store"),
    "com.apple.DocumentsApp": ("Files", None),
    "com.apple.Health": ("Health", None),
    "com.apple.Home": (None, "Home"),
    "com.apple.Maps": ("Maps", "Maps"),
    "com.apple.MobileAddressBook": ("Contacts", "Contacts"),
    "com.apple.MobileSMS": ("MobileSMS", "Messages"),
    "com.apple.Music": ("Music", "Music"),
    "com.apple.Passbook": ("Passbook", None),
    "com.apple.Preferences": ("Preferences", None),
    "com.apple.Translate": ("SequoiaTranslator", None),
    "com.apple.VoiceMemos": (None, "VoiceMemos"),
    "com.apple.calculator": ("Calculator", "Calculator"),
    "com.apple.camera": ("Camera", None),
    "com.apple.facetime": ("FaceTime", "FaceTime"),
    "com.apple.findmy": (None, "FindMy"),
    "com.apple.freeform": ("Freeform", "Freeform"),
    "com.apple.iBooks": ("Books", "Books"),
    "com.apple.mobilecal": ("MobileCal", "Calendar"),
    "com.apple.mobilemail": ("MobileMail", "Mail"),
    "com.apple.mobilenotes": ("MobileNotes", "Notes"),
    "com.apple.mobilephone": (None, "Phone"),
    "com.apple.mobilesafari": ("MobileSafari", None),
    "com.apple.mobileslideshow": ("Photos", "Photos"),
    "com.apple.mobiletimer": ("MobileTimer", "Clock"),
    "com.apple.podcasts": ("Podcasts", "Podcasts"),
    "com.apple.reminders": ("Reminders", "Reminders"),
    "com.apple.shortcuts": ("Shortcuts", "Shortcuts"),
    "com.apple.stocks": (None, "Stocks"),
    "com.apple.weather": (None, "Weather"),
}


def localized(resources: Path) -> dict[str, str]:
    """Language -> display name, from InfoPlist.loctable and <language>.lproj/InfoPlist.strings."""
    tables = {}
    table = resources / "InfoPlist.loctable"
    if table.exists():
        tables.update({k: v for k, v in plistlib.loads(table.read_bytes()).items() if isinstance(v, dict)})
    for f in resources.glob("*.lproj/InfoPlist.strings"):
        tables.setdefault(f.parent.stem, {}).update(plistlib.loads(f.read_bytes()))
    names = {lang: t.get("CFBundleDisplayName") or t.get("CFBundleName") for lang, t in tables.items()}
    return {lang: n for lang, n in names.items() if n}


def main() -> None:
    simulators = sorted(
        [
            *Path("/Library/Developer/CoreSimulator/Volumes").glob(f"iOS*/{SIM}"),
            *Path("/private/var/run/com.apple.security.cryptexd/mnt").glob(f"*/{SIM}"),
        ]
    )
    if not simulators:
        raise SystemExit("No iOS simulator runtime found; install one in Xcode → Settings → Components.")
    owners: dict[str, set[str]] = defaultdict(set)
    languages: dict[str, set[str]] = {}
    for bundle_id, (sim_app, mac_app) in APPS.items():
        folders = [r / f"{sim_app}.app" for r in simulators if sim_app]
        if mac_app:
            folders.append(MAC / f"{mac_app}.app/Contents/Resources")
        found = [localized(f) for f in folders if f.is_dir()]
        languages[bundle_id] = {lang for names in found for lang in names}
        for names in found:
            for name in names.values():
                owners[app_key(name)].add(bundle_id)
    result: dict[str, list[str]] = {b: [] for b in APPS}
    for name, bundle_ids in sorted(owners.items()):
        if name in KNOWN_APPS:
            if {KNOWN_APPS[name]} != bundle_ids:
                print(f"kept as {KNOWN_APPS[name]}: {name!r} {sorted(bundle_ids)}")
        elif len(bundle_ids) > 1:
            print(f"left out, ambiguous: {name!r} {sorted(bundle_ids)}")
        else:
            result[next(iter(bundle_ids))].append(name)
    for b, langs in languages.items():
        print(f"{b}: {len({x.split('_')[0] for x in langs})} languages, {len(result[b])} additional names")
    print(
        f"{len({x.split('_')[0] for s in languages.values() for x in s})} languages, {sum(map(len, result.values()))} names"
    )
    text = json.dumps({b: n for b, n in result.items() if n}, ensure_ascii=False, indent=1)
    APPLE_APP_NAMES.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
