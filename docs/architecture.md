# Architecture

This page describes how iphone-mcp is built: the parts, how they talk to each other, and where data and
trust change hands. Security reasoning built on it: [security-assurance.md](security-assurance.md).

## Overview

```mermaid
flowchart LR
    subgraph Computer["Computer next to the iPhone (macOS, Linux, Windows)"]
        C["MCP client<br/>(Claude Code, Codex, …)"] -- "stdio" --> S["iphone-mcp server<br/>(server.py)"]
        R["Remote client<br/>(elsewhere)"] -- "HTTPS via Tailscale /<br/>Cloudflare Tunnel" --> G["Gate<br/>(remote.py)"]
        G -- "ASGI" --> S
        S --> P["Admin policy<br/>(policy.py, optional)"]
        S --> W["WDA client<br/>(wda.py)"]
        S --> K["Connection<br/>(connection.py)"]
        K -- "xcodebuild (macOS)<br/>or pymobiledevice3" --> L["Launcher<br/>(setup_wda.py, xctest_launcher.py)"]
    end
    subgraph iPhone
        A["WebDriverAgent<br/>(XCUITest runner, port 8100)"] --> U["iOS UI"]
    end
    W -- "HTTP :8100 over Xcode tunnel,<br/>usbmux or Wi-Fi" --> A
    L -. "installs and starts" .-> A
```

## Components

| Module | Responsibility |
|---|---|
| `cli.py` | Command line: `serve` (default, stdio), `serve --http`, `setup`, `doctor`, `selftest`, `start`, `stop`, `mirror`, `auto-unlock`. |
| `server.py` | The MCP server: defines the tools, validates their arguments (Pydantic schemas with ranges and fixed choices), turns them into WebDriverAgent calls and returns short text or images. Applies the admin policy. |
| `wda.py` | Small async HTTP client for the WebDriverAgent REST API (sessions, gestures, screenshots, UI tree, apps). |
| `connection.py` | Finds the iPhone and a working address for WebDriverAgent, in this order: `IPHONE_MCP_WDA_URL`, Xcode's CoreDevice tunnel (encrypted), usbmux port forwarding over USB; only with `IPHONE_MCP_ALLOW_PLAIN_WIFI=1` also usbmux over Wi-Fi sync and the last known Wi-Fi address, which use unencrypted HTTP. Starts WebDriverAgent when needed, restarts it after a crash, keeps the screen awake, and stops WebDriverAgent when the last server exits. |
| `setup_wda.py` | `iphone-mcp setup`: downloads WebDriverAgent, signs it with the user's Apple developer team and builds it with Xcode, or installs a prebuilt/signed `.ipa`. |
| `forwarder.py` | Local port forward to WebDriverAgent (usbmux route and launcher): 127.0.0.1 at a random port, and only requests whose `Host` is that address pass (against DNS rebinding from web pages). |
| `xctest_launcher.py` | Starts WebDriverAgent without Xcode through pymobiledevice3's XCUITest service (Linux, Windows, or macOS without Xcode). |
| `mirror.py`, `mirror_web/` | `iphone-mcp mirror`: runs pymobiledevice3's screen stream server on a random, password-protected local port and puts its own web server in front of it (127.0.0.1, link with a key, `Host`/`Origin` checks, fixed list of paths) that replaces the look of its page. |
| `mirror_window.py` | The floating window: a process of its own that shows the mirror's page without title bar or background (pywebview). It gets the link and commands on stdin and closes when the mirror ends. |
| `mirror_frames.py` | Measurements of each iPhone model (corners, border, camera cut-out, buttons), from which the page draws the frame. |
| `mirror_state.py` | What the mirror and the MCP servers share through `state.json`: pause, running tool, touch positions; never typed text. `server.py` checks the pause before and after every tool call. |
| `skills/` | The guide for AI agents (`iphone-mcp/SKILL.md`), served as `skill://iphone-mcp/SKILL.md` with the MCP skills extension (`skills/list`, `skills/get`) and printed or installed by `iphone-mcp skill`. |
| `remote.py` | Remote mode: serves the MCP server over Streamable HTTP behind a gate that checks the shared token or OAuth access tokens, limits rates, blocks repeated failed sign-ins and writes the JSON audit log. |
| `oauth.py` | Optional company sign-in: checks JWT access tokens against the identity provider's published keys (OAuth 2.1 resource server). |
| `policy.py` | Optional admin policy file: allowed apps, switched-off tools, read-only mode, allowed URL prefixes. Fail-closed. |
| `paths.py` | Where configuration, state, build output and logs live (never inside the repository); per-device state with file locks. |
| `updates.py` | Update notice of `iphone-mcp doctor`: asks PyPI for the latest version, never from the server. |
| `selftest.py` | `iphone-mcp selftest`: harmless end-to-end check of the tools on a real iPhone. |

## Main flows

**A tool call (local).** The MCP client starts `iphone-mcp` as a child process and talks JSON-RPC over
stdin/stdout. The MCP SDK validates the arguments against the tool's schema. `server.py` checks the admin
policy, asks `connection.py` for a live WebDriverAgent session (starting or reconnecting if needed), sends
the action through `wda.py`, and returns the result.

**Starting WebDriverAgent.** On macOS with Xcode, `connection.py` runs `xcodebuild test-without-building`
with the build from `iphone-mcp setup`. Elsewhere it uses pymobiledevice3: a userspace tunnel (iOS 17.4+,
no root) or lockdown over usbmux, then the XCUITest service. Several iphone-mcp servers (for example several
agent windows) share one WebDriverAgent per iPhone; the state file records which processes use it, and the
last one to exit stops it.

**Remote mode.** `iphone-mcp serve --http` listens on `127.0.0.1:8765`. A tunnel (Tailscale Serve,
Cloudflare Tunnel or a reverse proxy) provides HTTPS from outside. Every request passes the gate first:
health check → failed sign-in block → token or OAuth check → rate limit → audit log → MCP app.

## Data at rest

| File | Content | Protection |
|---|---|---|
| `~/.config/iphone-mcp/http-token` | Shared token for remote mode | mode 0600, created exclusively; can be replaced by `IPHONE_MCP_TOKEN` |
| `~/.config/iphone-mcp/wda.json`, `state.json` | Build result per iPhone; runtime state (process IDs, last Wi-Fi address; while a mirror is open: pause, last tool and touch position) | user's config folder, no secrets |
| `~/.config/iphone-mcp/policy.toml` | Optional admin policy | managed by the admin |
| Log folder (`iphone-mcp doctor` shows it) | WebDriverAgent and build logs; `remote.log` audit log | audit log mode 0600, rotated; tool arguments are never logged |

iphone-mcp has no database, sends no telemetry and stores no screenshots.

## External dependencies

Declared in [pyproject.toml](../pyproject.toml) (versions locked in `uv.lock`), with licences in
[LICENSING.md](LICENSING.md): pymobiledevice3 (device communication), the MCP Python SDK (protocol, HTTP
transport, OAuth metadata), httpx (HTTP client), Pillow (screenshot scaling), Pydantic (argument schemas),
PyJWT (token checks). WebDriverAgent (Appium) is downloaded and built on the user's machine by
`iphone-mcp setup`; it is not part of the package.

## Tests

- `tests/test_tools.py` runs every tool against a simulated WebDriverAgent, so most changes need no iPhone.
- `tests/api_contract.json` pins the public tool interface (names, parameters, annotations).
- `tests/test_remote.py`, `test_oauth.py` and `test_policy.py` cover remote mode, token checks and the policy.
- `tests/test_fuzz.py` (Hypothesis) and `fuzz/fuzz_inputs.py` (Atheris, coverage-guided) fuzz everything that
  reads outside input.
- `iphone-mcp selftest` checks the tools on a real iPhone before releases.
