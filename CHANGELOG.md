# Changelog

## Unreleased

### Changed

- Website: a new landing page. A rendered phone comes apart and goes back together as you scroll, the real
  recording of the live mirror plays on its display, and the page can be handed to an "agent" that scrolls it and
  stops at any touch. Without motion (or JavaScript) it is a still document with the same text. The documentation
  pages got the matching header, footer, colours and typeface (Recursive, SIL OFL 1.1).

## 1.6.0 – 2026-12-29 · live mirror, guide for AI agents

Watch the agent on a floating iPhone, pause it and take over; tools and parameters are unchanged, existing agents and
prompts keep working.

### Added

- `iphone-mcp mirror` shows your iPhone live as a floating device on the desktop, in the frame of
  your model and without a window around it (iOS 27; `--browser` for a browser
  tab), over cable or Wi-Fi. You see which tool the agent uses and where it taps, can pause it with one click, and can take over with mouse and keyboard; `--view-only` only watches.
  While paused, every tool refuses. Sound, clipboard, screenshots and recording are in its tool bar. The iPhone
  does not lock itself while the mirror is open. It does not use Apple's iPhone Mirroring and also works in the EU
  (#63, #65).
- A guide for AI agents (`SKILL.md`): which tool fits which job, when to ask the user, what to do when something fails,
  how the live mirror and its pause button work, and use cases. Clients that support skills over MCP find it by
  themselves; `iphone-mcp skill ~/.claude/skills` installs it for others (#63, #64).

### Changed

- Needs pymobiledevice3 11.83.0 or newer, and on macOS pywebview for the floating window. On Linux and Windows the
  window is optional: `iphone-mcp[window]` (#63).

### Fixed

- Starting WebDriverAgent with Xcode no longer leaves a new folder with test results in Xcode's DerivedData each time
  (one reached 484 MB). They now go to one folder per iPhone in iphone-mcp's own data directory, which is emptied
  at the next start and when the agent stops. Folders from earlier versions stay: with no agent running, you can
  delete `~/Library/Developer/Xcode/DerivedData/WebDriverAgent-*` (#62).

## 1.5.0 – 2026-12-27 · update notice

`iphone-mcp doctor` now tells you about new versions; tools and parameters are unchanged, existing agents and prompts
keep working.

### Added

- `iphone-mcp doctor` tells you when a newer version is available. It reads the public package page on PyPI and sends
  nothing about you or your iPhone; `IPHONE_MCP_UPDATE_CHECK=0` turns it off. The server never checks (#60).
- README: how to update, with `iphone-mcp@latest` (#60).

## 1.4.0 – 2026-12-26 · app names in 47 languages, extended selftest

More app names and an optional longer selftest; tools and parameters are unchanged, existing agents and prompts
keep working.

### Added

- Launch or close Calculator, Books, Podcasts, Translate, Freeform, Voice Memos, FaceTime, Home, Stocks
  and Find My by their English or German names without querying the installed apps (#15, #55). Thanks to @UKIbash.
- Launch or close 30 Apple apps by the name they have in any of the 47 languages Apple ships, for example
  "Réglages", "Ajustes" or "設定". The names come from Apple's own files (`scripts/app_names.py`); an installed app
  with exactly that name goes first (#58).
- `iphone-mcp selftest --extended` also checks typing and opening URLs: it types into the Settings search, clears it,
  opens example.com and closes the browser (#17).

### Fixed

- `iphone-mcp selftest` scrolls to "General" when hints from Apple at the top of Settings push it off the screen;
  before, four checks failed although the tools worked.

### Dependencies

- The lock file moves to mcp 2.4.1 and pymobiledevice3 11.83.0 (#50, #54, #57). The version ranges in
  `pyproject.toml` are unchanged.
- CodeQL actions 4.39.7, from now on updated together in one Dependabot pull request (#56).

## 1.3.1 – 2026-12-03 · signed SBOM, cost comparison

A maintenance release: nothing changes in the tools, existing agents and prompts keep working.

### Documentation

- [docs/COMPARISON.md](docs/COMPARISON.md) compares iphone-mcp with device clouds (BrowserStack, TestMu AI,
  AWS Device Farm, Firebase Test Lab, Kobiton, Sauce Labs) and open-source tools, with prices and sources;
  the README shows a short version.

### Fixed

- The SBOM now has a `serialNumber` (derived from name and version, so the build stays reproducible). Without
  it, signing the SBOM failed in the 1.3.0 release, which was then finished by hand; its packages and
  provenance are signed as usual, only its SBOM is not.

### Dependencies

- The lock file moves to pymobiledevice3 11.67.1 and httpx 0.29.0 (#42); the release workflow uses
  cosign-installer 4.1.4 (#41). The version ranges in `pyproject.toml` are unchanged.

## 1.3.0 – 2026-12-01 · batch, more gestures, 12 languages

Six new tools – among them several steps in one call, drag and drop and system alerts – an optional
auto-unlock for test devices, a command line in 12 languages, and fixes for iOS 27. All changes are additive:
existing agents and prompts keep working.

**Before you upgrade:**

- Nothing is required. Auto-unlock stays off until you turn it on with `iphone-mcp auto-unlock on`.
- `iphone_set_clipboard` switches the screen to WebDriverAgent for about a second and back (iOS 27 only lets
  the app in front write the clipboard).
- The command line now follows your system language; `IPHONE_MCP_LANG=en` keeps it in English.

### Added

- **`iphone_batch`:** up to 50 steps in one call, each a normal tool call with the same argument checks and
  admin policy (a tool switched off by `deny_tools` cannot run in a batch either). Per step: a pause after it
  and `optional` for dialogs that may not appear. The batch stops at the first failed step, when the iPhone
  gets locked, or after 300 s, reports every step, and can end with a UI tree or screenshot. The remote audit
  log lists the tool of every step.
- **`iphone_drag`:** touch and hold, then drag and drop – move home-screen icons, reorder rows, drag text.
- **`iphone_tap_text`** can double-tap and long-press (`gesture`, `hold_seconds`), e.g. for context menus.
- **`iphone_alert`:** read, accept or dismiss an alert or permission dialog, or tap a named button.
- **`iphone_set_clipboard`:** put text on the clipboard for pasting, checked afterwards. iOS 27 only lets the
  automation agent write the clipboard while it is in front, so the screen switches to it for about a second
  and back. Reading the clipboard is deliberately not offered.
- **`iphone_list_devices`** and **`iphone_select_device`:** list reachable iPhones and switch the server to
  another set-up iPhone. Switching is refused when `IPHONE_MCP_UDID` pins the server to one iPhone.

- **SBOM:** each GitHub release attaches a CycloneDX 1.6 software bill of materials of the runtime
  dependencies (`iphone-mcp-<version>.cdx.json`), signed and bound to the wheel and sdist with a GitHub
  attestation. CI builds it on every change (`scripts/sbom.sh`). How to verify: [SECURITY.md](SECURITY.md).

- **Auto-unlock (optional, off by default):** `iphone-mcp auto-unlock on|off|status` lets iphone-mcp enter
  the passcode when `iphone_lock(action='unlock')` finds the iPhone locked. Turned on only in an interactive
  terminal after a risk warning; the passcode is kept in the OS credential store via the optional
  `keyring` package (`pip install 'iphone-mcp[auto-unlock]'`), never in a file or tool result. One attempt:
  a wrong code switches it off. **Experimental:** entering the code on the lock-screen keypad is not yet
  verified on a device. Off over `serve --http` unless `IPHONE_MCP_AUTO_UNLOCK_REMOTE=1`; the admin
  policy can forbid it with `auto_unlock = false`.

- **Command line in 12 languages:** setup, doctor, selftest, auto-unlock and the remote banner speak English,
  Chinese, Hindi, Spanish, Arabic, French, Bengali, Portuguese, Russian, Indonesian, Bulgarian and German –
  from the system language or `IPHONE_MCP_LANG`. MCP tool texts stay English for the model. Translations made
  with AI help; corrections welcome.

### Security

- The usbmux route to WebDriverAgent (cable, and Wi-Fi sync with `IPHONE_MCP_ALLOW_PLAIN_WIFI=1`) now goes
  through iphone-mcp's own local forward, which only answers requests addressed to `127.0.0.1:<port>`. Until
  now it used pymobiledevice3's forwarder, which passed on any request, so a web page could in principle reach
  WebDriverAgent through DNS rebinding while it ran. The launcher already had this check; both now share
  `iphone_mcp/forwarder.py`.

### Fixed

- **iOS 27:** `iphone_tap_text` scrolls an element that reaches into the bottom tenth of the screen into view
  before tapping. Its center was under the home indicator or the new bottom search bar, where iOS swallowed
  the tap (the Settings list in `iphone-mcp selftest` failed there). An element that stays under the home
  indicator is not tapped.
- `iphone_lock(action='unlock')` on an iPhone with a passcode returned WebDriverAgent's timeout error instead
  of asking the user to unlock it.

- The 1.2.0 source distribution contained the test suite's `.hypothesis/` example database (test inputs
  only, no secrets), which also made it differ from a local rebuild; the wheel was not affected. Releases
  now build before running the tests, and the folder is ignored.

## 1.2.0 – 2026-12-01 · security review, enterprise options

Optional features for teams and companies, and the fixes from a full [security
review](docs/security-review-2026-12.md). Details on the enterprise options in
[docs/enterprise.md](docs/enterprise.md).

**Before you upgrade:**

- If you reach the iPhone over Wi-Fi **without** an Xcode or pymobiledevice3 tunnel (usbmux Wi-Fi sync or the
  last known IP), set `IPHONE_MCP_ALLOW_PLAIN_WIFI=1` – that traffic is unencrypted and now off by default.
  Cable and the encrypted tunnels work as before.
- Remote mode behind Tailscale Serve or Cloudflare Tunnel: set `IPHONE_MCP_TRUSTED_PROXY=tailscale` or
  `cloudflare` if you want the real client address used for rate limits and the audit log.
- Remote mode's `remote.log` is now JSON lines.
- `iphone-mcp setup` with a custom `IPHONE_MCP_WDA_REF` needs `IPHONE_MCP_WDA_COMMIT` (source build) or
  `IPHONE_MCP_WDA_SHA256` (`--prebuilt`).

### Added

- **Admin policy** (optional): a `policy.toml` / `policy.json` file (`IPHONE_MCP_POLICY` or
  `~/.config/iphone-mcp/policy.toml`) limits the agent to allowed apps (`allowed_apps`), switches tools off
  (`deny_tools`), allows only looking (`read_only`) or limits `iphone_open_url` to URL prefixes
  (`allowed_urls`). Enforced by the server; an invalid file stops it (fail closed). `iphone-mcp doctor` shows
  the active policy.
- **Company sign-in for remote mode** (optional): with `IPHONE_MCP_OAUTH_ISSUER`, `…_AUDIENCE` and
  `IPHONE_MCP_PUBLIC_URL`, `serve --http` accepts OAuth 2.1 / OpenID Connect access tokens (Entra ID, Okta,
  Google, …) instead of the shared token, publishes the MCP protected-resource metadata, and logs who called
  each tool.
- **Remote mode hardening:** rate limit per client (`IPHONE_MCP_RATE_LIMIT`, default 300/min); an address is
  blocked for a minute after 10 failed sign-ins; `GET /healthz` for uptime checks.
- Documentation: [GOVERNANCE.md](GOVERNANCE.md) (response times, decisions, becoming a maintainer – also for
  companies), [licensing FAQ](docs/LICENSING.md), managed iPhones (MDM), data flow and threat model.
- Every file carries an SPDX licence header; the repository is REUSE-compliant and CI checks it.
- OpenSSF Scorecard runs weekly and on every push to `main`.
- Releases attach the packages, `SHA256SUMS` and a signed SLSA build provenance (`*.intoto.jsonl`, Sigstore);
  verify with `gh attestation verify <file> --repo DamienDrash/iphone-mcp`.
- Property-based fuzz tests (Hypothesis) for everything that reads outside input; CI audits the workflows with
  zizmor.
- Test coverage raised from 56 % to 94 % of statements (setup, launching WebDriverAgent, the connection,
  the CLI and selftest are now tested against simulated devices); CI fails below 90 % of statements and
  branches.
- Coverage-guided fuzzing with [Atheris](https://github.com/google/atheris) (`fuzz/fuzz_inputs.py`) runs in
  CI on every change.
- Documentation: [architecture](docs/architecture.md), [security requirements and assurance
  case](docs/security-assurance.md), public [roadmap](docs/roadmap.md), how vulnerability reports are handled
  and how to verify releases ([SECURITY.md](SECURITY.md)), coding style ([CONTRIBUTING.md](CONTRIBUTING.md))
  and role responsibilities ([GOVERNANCE.md](GOVERNANCE.md)).
- GOVERNANCE.md names a deputy maintainer (@FuerstDataSolution) with write access and
  describes how the project continues if the lead maintainer is unavailable.
- Document the iOS automation banner and how to end a lingering WebDriverAgent session (thanks, Daytonrad –
  #20).

### Changed

- **Unencrypted Wi-Fi routes are now opt-in.** Reaching WebDriverAgent through usbmux over Wi-Fi sync or the
  iPhone's last known Wi-Fi IP sends plain HTTP across the network; both are off unless
  `IPHONE_MCP_ALLOW_PLAIN_WIFI=1`. The encrypted Xcode and pymobiledevice3 tunnels (cable and Wi-Fi) work as
  before. If only a plain route is available, the error message says how to allow it.
- `iphone-mcp setup` verifies WebDriverAgent: the cloned source must be the pinned commit, and the prebuilt
  download must match the pinned SHA-256. For another `IPHONE_MCP_WDA_REF`, `setup --prebuilt` needs
  `IPHONE_MCP_WDA_SHA256`, and a source build needs `IPHONE_MCP_WDA_COMMIT`; an existing checkout is
  rebuilt only if it is still the expected commit.
- **Remote mode behind a tunnel:** the Tailscale/Cloudflare client headers are only trusted when you name
  the tunnel with `IPHONE_MCP_TRUSTED_PROXY=tailscale|cloudflare` and the request comes from this computer.
  Before, any client could set them to dodge the rate limit and sign-in lockout.
- With `allowed_apps` set, `iphone_swipe(system=…)` (Control Center, notifications) is refused.
- `allowed_urls` entries without a path end at the host: `https://staging.example.com` no longer also allows
  `https://staging.example.com.evil.net`.
- Release workflow: build and tests run in a job without publishing rights, from the lock file, and only for
  tags on `main`; only the publish job can talk to PyPI.

- The remote audit log `remote.log` is now JSON lines (one object per event) and rotated by size
  (`IPHONE_MCP_AUDIT_MAX_MB`, `IPHONE_MCP_AUDIT_BACKUPS`). Tools that parse the old text lines need updating.
- `pyjwt[crypto]` is now a direct dependency (it was already installed through `mcp`), at least 2.15.
- Locked `av` 18.1.1 (18.1.0 was yanked for memory corruption).

### Fixed

- Remote mode: a request body with extremely deeply nested JSON no longer ends the request with an unhandled
  `RecursionError` while the audit log reads the tool names (found while adding fuzzing).
- Fixes from the [security review](docs/security-review-2026-12.md):
  - Remote mode: if the audit log cannot be written, tool calls are refused (503) instead of running
    unlogged; bodies over the limit are logged as rejected; a batch of many tool calls is logged as one line;
    unknown tool names are logged as `?`; the rate limiter no longer grows without bound under a flood of
    addresses; WebSocket requests are refused; OAuth clients are rate-limited per `iss|sub`.
  - The local WebDriverAgent forwarder answers only requests whose `Host` is this computer (stops DNS
    rebinding from a web page) and listens on a random port.
  - `iphone_stop_agent` only stops a saved process ID if it is still `xcodebuild` (PIDs get reused).
  - The OAuth issuer, public URL and key-set URL must be HTTPS (plain HTTP only to this computer).

## 1.1.1 – 2026-11-26 · project housekeeping

No change to the tools or the server; project and contributor housekeeping.

- **Contributors:** Code of Conduct (Contributor Covenant 2.1), issue forms for bug reports, feature requests
  and compatibility reports (Windows, iOS 17/18, Wi-Fi without a Mac), a pull request template, and a
  CONTRIBUTING section on where to start and how pull requests flow.
- **Security:** SECURITY.md lists the supported versions and what to include in a private report.
  All GitHub Actions are pinned to full commit SHAs (Dependabot keeps them current); CI runs with read-only
  permissions, without persisted git credentials, and with a 20-minute job timeout.
- **README:** downloads badge, where Claude Desktop keeps its MCP config, and a fuller *Contributing* section.
- `docs/metrics/`: dated baseline of downloads, stars and dependents.

## 1.1.0 – 2026-11-24 · remote access and several iPhones

- **Remote access:** `iphone-mcp serve --http` serves the MCP server over Streamable HTTP at `/mcp`, so an agent
  on another machine can control the iPhone through the computer next to it (README "Remote access"). Every
  request needs `Authorization: Bearer <token>` (`IPHONE_MCP_TOKEN`, or a generated token stored with mode 0600;
  `--new-token` replaces it). Listens on 127.0.0.1:8765 unless `--host`/`--port` say otherwise. Tool calls and
  rejected requests are logged to `remote.log` (time, tool, client; no arguments). Tested on a real
  iPhone 15 Pro Max (iOS 26.6.2) with a second client on the same Mac.
- **Several iPhones at the same time**, one MCP server per iPhone (`IPHONE_MCP_UDID`, README *Several iPhones*).
  Runtime state (WebDriverAgent process, owner, last Wi-Fi IP, connected servers) is now kept per UDID in
  `state.json`, so a server only waits for, reuses or stops the WebDriverAgent of its own iPhone. Before, a
  second server for another iPhone replaced the first one's WebDriverAgent after 60 s.
- `iphone-mcp setup --udid …` keeps an entry per iPhone in `wda.json`; the last set-up iPhone stays the default
  for servers without `IPHONE_MCP_UDID`, as before.
- `iphone-mcp doctor` lists every connected iPhone with its UDID and marks which ones are set up and which one
  this configuration controls.
- `iphone_status` names the iPhone it controls (UDID and where it came from). No tool or parameter changed.
- The runtime log is now one per iPhone: `wda-<udid>.log`.
- Existing single-iPhone `state.json` and `wda.json` from 1.0 keep working and are migrated on the next write.
- Two physical iPhones at once could not be tested yet (only one was available); covered by unit tests.

## 1.0.0 – 2026-11-23 · first stable release

The tool interface is now stable: from here on tools and parameters are only removed or renamed in a new
major version (README "Versioning").

Additions from the Glama tool review, taken into 1.0 on purpose (the only interface change after the 0.9 freeze).
Every new parameter is optional, so existing calls work unchanged.

- `iphone_type` can **replace or clear** the focused field (`replace=true`; with empty text it only clears).
- `iphone_swipe` opens **notifications or Control Center** (`system=…`) without coordinates. Tested on a real
  iPhone 15 Pro Max (iOS 26), like replacing text and rotating.
- `iphone_pinch` can **rotate** with two fingers (`rotation` in degrees); `scale` now defaults to 1.
- Tool descriptions say where device settings are changed (Settings app, Control Center) and how to close a
  system panel.

## 0.9.0 – 2026-11-19 · release candidate for 1.0

The tool interface is now frozen: until 1.0 only fixes and documentation change.

- Starting WebDriverAgent **without Xcode over USB** (pymobiledevice3, root-free tunnel) verified on a real
  iPhone: `iphone-mcp selftest` 18/18.
- Fixed: searching for text could fail with "stale element reference" while the screen was changing; the search
  now retries.
- `iphone-mcp selftest` stops with a clear message when the iPhone locks itself during the run.

## 0.3.0 – 2026-11-19

- **Self-healing:** if WebDriverAgent crashed or the connection dropped, the next tool call restarts it and retries
  once (`IPHONE_MCP_AUTO_RECOVER`, on by default).
- **Cleanup:** WebDriverAgent is stopped when the last iphone-mcp server exits (`IPHONE_MCP_STOP_ON_EXIT`, on by
  default); one started with `iphone-mcp start` keeps running.
- **New command `iphone-mcp selftest`:** drives the real iPhone through a harmless, language-independent sequence.
- Interface snapshot test, type checking with mypy in CI, and tests against a simulated WebDriverAgent.
- Dependencies are capped at the major versions iphone-mcp is tested with; `pydantic` is declared explicitly.
- Fixed: on Windows, checking whether a process runs could terminate it.
- README: *Reliability*, *Versioning* and *Tested on* sections; Linux (Ubuntu VM) verified driving the iPhone over Wi-Fi.

## 0.2.0 – 2026-11-19

- **New tools:** `iphone_wait_for` (wait until a text appears or disappears) and `iphone_pinch` (two-finger zoom).
- **Changed:** `iphone_double_tap` and `iphone_long_press` are now part of `iphone_tap` (`gesture="double"` / `"long"`).
- Every tool has a detailed description (purpose, when to use it, behaviour), described and range-checked
  parameters, and MCP tool annotations (read-only, destructive, idempotent).
- Several agent windows can share one iPhone: iphone-mcp joins the running WebDriverAgent session instead of
  replacing it, and no longer stops an `xcodebuild` that another iphone-mcp process started.
- Tapping or waiting by text no longer fails when an element disappears while it is being read.
- Dependabot and CodeQL code scanning for the repository.

## 0.1.2 – 2026-11-19

- GitHub Sponsors: Sponsor button on the repository, funding link on PyPI, a support section in the README
  and a short note after `iphone-mcp setup`.

## 0.1.1 – 2026-11-19

- Package metadata lists the supported Python versions (3.11–3.13); CI now tests all three.

## 0.1.0 – 2026-11-19

First public release.

- 18 MCP tools: screenshots scaled to tap coordinates, UI tree, tap / double-tap / long-press / tap-by-text,
  swipe / scroll, typing, hardware buttons, lock / unlock, app list / launch / close, URLs and deep links.
- Connection over USB or Wi-Fi, with automatic fallback: Xcode tunnel → usbmux → last known Wi-Fi IP.
- Keep-awake: the screen does not auto-lock while an agent is connected (invisible off-screen touch, no settings changed).
- `iphone-mcp setup` builds and signs WebDriverAgent with your own Apple ID (macOS + Xcode).
- Linux and Windows: launch WebDriverAgent without Xcode through pymobiledevice3's no-root tunnel;
  `setup --prebuilt` / `setup --ipa` for installing a signed WebDriverAgent.
- `iphone-mcp doctor` checks the whole chain.
