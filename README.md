<!-- mcp-name: io.github.DamienDrash/iphone-mcp -->
<div align="center">

<img src="https://raw.githubusercontent.com/DamienDrash/iphone-mcp/main/assets/banner.svg" alt="iphone-mcp – let AI agents see and control your real iPhone" width="100%">

<br>

[![CI](https://github.com/DamienDrash/iphone-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/DamienDrash/iphone-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/iphone-mcp?label=PyPI&color=7c5cff&cacheSeconds=3600)](https://pypi.org/project/iphone-mcp/)
[![Python](https://img.shields.io/pypi/pyversions/iphone-mcp?color=22d3ee&cacheSeconds=3600)](https://pypi.org/project/iphone-mcp/)
[![Downloads](https://img.shields.io/pypi/dm/iphone-mcp?label=downloads&color=22d3ee)](https://pypistats.org/packages/iphone-mcp)
[![MCP](https://img.shields.io/badge/MCP-server-7c5cff)](https://modelcontextprotocol.io)
[![DamienDrash/iphone-mcp MCP server](https://glama.ai/mcp/servers/DamienDrash/iphone-mcp/badges/score.svg)](https://glama.ai/mcp/servers/DamienDrash/iphone-mcp)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/damiendrash/iphone-mcp)
[![MCP Badge](https://lobehub.com/badge/mcp/damiendrash-iphone-mcp)](https://lobehub.com/mcp/damiendrash-iphone-mcp)
[![Mentioned in Awesome MCP Servers](https://awesome.re/mentioned-badge.svg)](https://github.com/TensorBlock/awesome-mcp-servers/blob/main/docs/operating-system--command-line.md)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/DamienDrash/iphone-mcp/badge)](https://scorecard.dev/viewer/?uri=github.com/DamienDrash/iphone-mcp)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/17345/badge)](https://www.bestpractices.dev/projects/17345)
[![REUSE compliant](https://img.shields.io/badge/REUSE-compliant-22d3ee)](docs/LICENSING.md)
[![Platforms](https://img.shields.io/badge/platforms-macOS%20%7C%20Linux%20%7C%20Windows-0b1020)](#-linux--windows)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
[![Sponsor](https://img.shields.io/badge/sponsor-%E2%9D%A4-db61a2?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/DamienDrash)

**An [MCP](https://modelcontextprotocol.io) server that gives Claude Code, OpenAI Codex and any other MCP client<br>eyes and hands on a real, physical iPhone – over a cable or Wi-Fi.**

[Quick start](#-quick-start) · [Tools](#-tools) · [Guide for agents](#-guide-for-agents-skillmd) · [Live mirror](#-live-mirror) · [Wi-Fi](#-wi-fi) · [Linux & Windows](#-linux--windows) · [Reliability](#-reliability) · [Safety](#-safety) · [Teams & companies](#-teams--companies) · [Troubleshooting](#-troubleshooting) · [Comparison](docs/COMPARISON.md) · [Sponsor ❤](#-support-the-project)

</div>

> [!TIP]
> **iphone-mcp is free and stays free – no subscription, no account, no cloud.** Real iPhones for automation
> in a device cloud cost from $199 a month per parallel session or $0.17 per device-minute
> ([comparison](docs/COMPARISON.md)), and screenshots of your app go to the vendor. If iphone-mcp saves you
> one of those, consider [sponsoring the project](https://github.com/sponsors/DamienDrash).

---

<div align="center">
<img src="https://raw.githubusercontent.com/DamienDrash/iphone-mcp/main/assets/demo.gif" alt="Recorded on a real iPhone 15 Pro Max: the agent opens the Calculator, reads the keys with iphone_ui_tree and taps 128 × 42 = 5376" width="760">
<br><sub>Recorded on a real iPhone 15 Pro Max over Wi-Fi – every frame is a screenshot taken through iphone-mcp.</sub>
</div>

## ✨ Highlights

<table>
<tr>
<td width="50%" valign="top">

### 👀 Sees the screen
Screenshots come **scaled to iOS points**, so every pixel the model sees is a coordinate it can tap. The **UI tree** turns the screen into compact text with labels and positions. It is faster, cheaper and more precise than pixels.

</td>
<td width="50%" valign="top">

### 👆 Acts like a person
Tap, double-tap, long-press, **tap by text**, swipe, scroll, **drag and drop**, **pinch-zoom**, type, paste, press Home and the volume buttons, answer **alerts and permission dialogs**, and **wait for text** to appear instead of guessing delays. It launches apps by name (`"Settings"`, `"Einstellungen"`, `"Réglages"`, `"設定"`: Apple's apps in all 47 languages Apple ships), opens URLs and deep links, and runs **up to 50 steps in one call** with `iphone_batch`.

</td>
</tr>
<tr>
<td valign="top">

### 📶 Cable or Wi-Fi
It picks the best route on its own: the Xcode tunnel (encrypted, cable and Wi-Fi), then usbmux over the cable. If the cable drops out, it **reconnects over Wi-Fi** through the tunnel.

</td>
<td valign="top">

### 🔆 Stays awake
While an agent is connected, the screen **doesn't auto-lock**. It sends an invisible touch just outside the display, and no settings are changed. This works even in Low Power Mode, where Auto-Lock is fixed at 30 s.

</td>
</tr>
<tr>
<td valign="top">

### 🔐 Your device, your signature
No jailbreak, no third-party cloud. WebDriverAgent is built and signed with **your own Apple ID** (a free one works), and all traffic stays between your computer and your phone.

</td>
<td valign="top">

### 🐧 Not only macOS
On Linux and Windows, WebDriverAgent starts **without Xcode** through pymobiledevice3's **root-free** tunnel. `iphone-mcp doctor` checks the whole chain – in [12 languages](#-command-line), from English and 中文 to हिन्दी and Български.

</td>
</tr>
<tr>
<td valign="top" colspan="2">

### 🪞 Watch live and take over
`iphone-mcp mirror` shows your **iPhone live as a floating device on your desktop**, in the frame of your model. You see what the agent does and where it taps, **pause it with one click**, and carry on yourself with mouse and keyboard. From version 1.6.0, needs iOS 27; works in the EU too ([more](#-live-mirror)).

<p align="center"><img src="https://raw.githubusercontent.com/DamienDrash/iphone-mcp/main/assets/mirror.gif" alt="The live mirror of an iPhone 15 Pro Max: the edge glows green and dots show the taps while the agent calculates 128 × 42 = 5376, then it is paused and glows orange" width="300"></p>

</td>
</tr>
</table>

## 💸 Why iphone-mcp

| | iphone-mcp | BrowserStack App Automate | TestMu AI (LambdaTest) | AWS Device Farm | Firebase Test Lab |
|---|---|---|---|---|---|
| Price | **free** | $199/month billed yearly, $249 monthly | $199/month billed yearly | $0.17/device-minute or $250/month per slot | $5/device-hour |
| Which iPhone | **your own, with your apps and data** | shared cloud device | shared cloud device | shared cloud device | Google's devices |
| Account | **none** | yes | yes | AWS | Google |
| Device traffic | **only between your computer and your phone** | vendor cloud | vendor cloud | AWS | Google |
| MCP server for agents | **yes** | yes (paid plan) | yes | no | no |

Prices per parallel session or per use, as the vendors published them on 3 December 2026. The cloud farms
offer hundreds of device models and large parallel test runs, which iphone-mcp does not. The full comparison
with Kobiton, Sauce Labs, Maestro and the open-source tools mobile-mcp, appium-mcp and Appium, every claim
with its source: **[docs/COMPARISON.md](docs/COMPARISON.md)**.

## 🚀 Quick start

**You need:** [uv](https://docs.astral.sh/uv/), an iPhone with an Apple ID, and a Mac with Xcode (for Linux / Windows see [below](#-linux--windows)).

**1 · Prepare the iPhone (once)**

- Connect it by cable, unlock it and tap **Trust**.
- Settings → Privacy & Security → **Developer Mode** → on (the phone restarts).
- Settings → Developer → **Enable UI Automation** → on.

**2 · Build WebDriverAgent (once, and again after Xcode updates)**

```bash
uvx iphone-mcp doctor     # checks Xcode, signing, iPhone
uvx iphone-mcp setup      # builds & installs WebDriverAgent, signed with your Apple ID
```

**3 · Add it to your agent**

<details open>
<summary><b>Claude Code</b></summary>

```bash
claude mcp add iphone -s user -- uvx iphone-mcp
```
</details>

<details>
<summary><b>OpenAI Codex</b></summary>

`~/.codex/config.toml`
```toml
[mcp_servers.iphone]
command = "uvx"
args = ["iphone-mcp"]
tool_timeout_sec = 180   # starting the agent can take a minute
```
</details>

<details>
<summary><b>Claude Desktop, Cursor, VS Code & other MCP clients</b></summary>

Claude Desktop: Settings → Developer → *Edit Config* (`claude_desktop_config.json`), then restart Claude Desktop. Other clients use the same block in their MCP settings.

```json
{
  "mcpServers": {
    "iphone": { "command": "uvx", "args": ["iphone-mcp"] }
  }
}
```
</details>

<details>
<summary><b>From a git checkout</b></summary>

```bash
git clone https://github.com/DamienDrash/iphone-mcp.git && cd iphone-mcp
uv run iphone-mcp setup
claude mcp add iphone -s user -- uv --directory "$PWD" run iphone-mcp
```
</details>

**4 · Ask**, for example:

> *“Start the iPhone agent, open Settings and tell me which Wi-Fi I'm on.”*
>
> *“Open the App Store, search for ‘Duolingo’ and show me the rating – don't install anything.”*
>
> *“Test the sign-up flow of my TestFlight build and screenshot every step.”*

## 🧠 How it works

```mermaid
flowchart LR
    A["Claude Code · Codex<br/>any MCP client"] -- stdio --> B["iphone-mcp"]
    B -- "HTTP :8100<br/>Xcode tunnel · usbmux" --> C["WebDriverAgent<br/>on the iPhone"]
    B -. "launch: xcodebuild (macOS)<br/>or pymobiledevice3 (any OS)" .-> C
    C -- XCUITest --> D["iOS UI"]
```

[WebDriverAgent](https://github.com/appium/WebDriverAgent) is the XCUITest-based agent that Appium also uses. It runs as a test runner on the iPhone and exposes the UI over HTTP. iphone-mcp:

- builds or installs it,
- starts it with `xcodebuild` or with pymobiledevice3's XCUITest service,
- keeps one connection alive across cable and Wi-Fi,
- turns it all into a handful of tools a model can use well.

Components, data flows and trust boundaries: [docs/architecture.md](docs/architecture.md).

## 🧰 Tools

| Tool | What it does |
|---|---|
| `iphone_start_agent` · `iphone_stop_agent` | Start / stop WebDriverAgent (cable or Wi-Fi) |
| `iphone_status` | Connection, screen size, lock state, keep-awake, foreground app |
| `iphone_screenshot` | Screenshot scaled to iOS points – image pixels = tap coordinates |
| `iphone_ui_tree` | Visible elements with text and center point |
| `iphone_wait_for` | Wait until a text appears (or disappears) – no guessing of delays |
| `iphone_tap` | Tap, double-tap or long-press at coordinates |
| `iphone_tap_text` | Tap, double-tap or long-press the element showing a given text |
| `iphone_drag` | Touch and hold, then drag and drop (move icons, reorder rows) |
| `iphone_swipe` · `iphone_scroll` | Swipe / scroll in any direction; open notifications or Control Center |
| `iphone_pinch` | Two-finger pinch to zoom in or out, and rotate |
| `iphone_type` | Type into the focused field, replace or clear its content, optionally press Return |
| `iphone_press_button` | Home, volume up, volume down |
| `iphone_lock` | Lock, or wake/unlock (without passcode) |
| `iphone_keep_awake` | Turn the no-auto-lock behaviour on or off |
| `iphone_list_apps` · `iphone_launch_app` · `iphone_close_app` | List, launch (name or bundle ID), terminate apps |
| `iphone_open_url` | Open a URL or deep link |
| `iphone_alert` | Read, accept or dismiss an alert or permission dialog |
| `iphone_set_clipboard` | Put text on the clipboard for pasting (reading it is deliberately not offered) |
| `iphone_list_devices` · `iphone_select_device` | List reachable iPhones; switch this server to another one |
| `iphone_batch` | Up to 50 steps in one call, each checked like a single call; stops on errors or a locked phone, optional final screenshot |

## 🎓 Guide for agents (SKILL.md)

iphone-mcp brings a guide that teaches an AI agent how to work with an iPhone: which tool fits which job, when to ask
you first, what to do when something fails, how the [live mirror](#-live-mirror) and its pause button work, and typical
use cases. It comes with version 1.6.0.

- **Automatic:** every client gets a short version when it connects. Clients that support
  [skills over MCP](https://modelcontextprotocol.io/extensions/skills/overview) also find the full guide by themselves.
- **For clients with a folder of skills**, such as Claude Code, install it once:

  ```bash
  uvx iphone-mcp skill ~/.claude/skills
  ```

`uvx iphone-mcp skill` prints it, and you can [read it here](iphone_mcp/skills/iphone-mcp/SKILL.md).

## 🪞 Live mirror

```bash
iphone-mcp mirror               # the iPhone floats on your desktop
iphone-mcp mirror --browser     # in a browser tab instead
iphone-mcp mirror --view-only   # watch only: no touch, no keys
```

The mirror comes with version 1.6.0. There is no window around it, only the iPhone in the shape of your model, a capsule above it that says what the
agent does, and a tool bar that goes away when you do not use it. Drag the frame or the capsule to move it.

<p align="center"><img src="https://raw.githubusercontent.com/DamienDrash/iphone-mcp/main/assets/mirror.png" alt="Left: the agent is working, green edge, a dot marks its tap on the 4. Right: the agent is paused, orange edge and the button Resume agent" width="560"></p>

- **Watch the agent:** the edge of the iPhone glows green while it works and orange while it is paused. The
  capsule names the tool it is using, and a dot shows where it taps.
- **Pause agent:** from that moment every iphone-mcp tool refuses, screenshots included, until you press
  **Resume agent**. A gesture that is already running finishes. Closing the mirror (its window or Ctrl+C) ends the pause, too;
  closing only the browser tab does not. The pause binds iphone-mcp's tools; an agent that can also run commands on
  your computer could get around it, so keep your client's approvals on.
- **Take over:** click, drag and type as on the phone; the side buttons, sound, clipboard, screenshots and
  recording are there as well. The agent does not have to be running.
- **Stays awake:** the iPhone does not lock itself while the mirror is open. Close the mirror and it locks as usual.
- **Recordings** are made of the mirrored picture, with sound if you switched it on, so keep the mirror visible.
- **Cable or Wi-Fi:** after pairing over the cable once, it also works without it on the same network.

**You need** iOS 27 or later, Developer Mode, a trusted computer and a system that can decode HEVC video.
The floating window comes with iphone-mcp on macOS; on Linux and Windows install `iphone-mcp[window]`, otherwise
the browser opens. Linux also needs GTK's web view, on Ubuntu and Debian:
`sudo apt install python3-gi gir1.2-webkit2-4.1 gstreamer1.0-libav`, then
`pipx install --system-site-packages "iphone-mcp[window]"`.
Nothing is installed on the iPhone and WebDriverAgent is not needed.

**It is not Apple's iPhone Mirroring.** Apple does not offer that app in the EU. This mirror does not use, patch or
unlock it: the picture comes from the developer service behind Xcode's Device Hub, through
[pymobiledevice3](https://github.com/doronz88/pymobiledevice3), which also provides the viewer. That is why it works
in the EU. iOS decides when the screen is shared: during a phone call, or while an app uses the camera or
microphone, the mirror cannot start and says so.

**Who can see it:** the mirror listens only on your own computer (127.0.0.1), and only the link printed in the
terminal opens it. Treat that link like a password. An [admin policy](#-teams--companies) limits agents, not the
person at the mirror.

## 📶 Wi-Fi

1. Connect the iPhone by cable once. In Xcode open **Window → Devices and Simulators**, select the iPhone and tick **Connect via network**.
2. Put the iPhone and your Mac on the **same Wi-Fi**. The iPhone must be on Wi-Fi, not only on mobile data.
3. Unplug. `uvx iphone-mcp doctor` should now say `connected via Wi-Fi`.

iphone-mcp uses the tunnel that Xcode itself keeps to the phone. That tunnel is encrypted and works the same over cable and Wi-Fi, so a flaky cable is not a problem once Wi-Fi is set up.

Two older routes talk to WebDriverAgent **unencrypted** across the network – usbmux over Wi-Fi sync and the iPhone's last known Wi-Fi IP. They are off unless you set `IPHONE_MCP_ALLOW_PLAIN_WIFI=1`; use that only on a network you trust.

## 🔆 Screen lock

| Situation | What happens |
|---|---|
| Agent connected | **Keep-awake** stops the screen from auto-locking. Turn it off with `iphone_keep_awake(false)` or `IPHONE_MCP_KEEP_AWAKE=0`. |
| Phone already locked | The tools say so. The agent can wake the screen; **you** enter the passcode or use Face ID. Only if you turn on [auto-unlock](#auto-unlock-optional-off-by-default) for a test device does iphone-mcp enter the passcode itself. |
| Starting the agent | Needs an unlocked iPhone (Xcode's rule). The agent is told to ask you, and the start continues by itself once you unlock. |

## 🌍 Remote access (support)

Help someone with their iPhone from elsewhere – your agent drives the phone, they keep it in their hand.
A computer next to the iPhone is still needed (it launches WebDriverAgent, over cable or the same Wi-Fi);
it runs iphone-mcp as an **HTTP server with an access token**, and your agent connects to that.

```
your agent ──HTTPS──▶ Tailscale / Cloudflare Tunnel ──▶ iphone-mcp serve --http (127.0.0.1:8765) ──▶ WebDriverAgent ──▶ iPhone
```

**Before you start:** the person holding the iPhone must agree to it and should watch the screen. If the phone
is locked with a passcode, they have to unlock it – the agent can't, by design.

1. On the computer next to the iPhone (check with `iphone-mcp doctor` first):

   ```bash
   iphone-mcp serve --http
   ```

   It listens on `127.0.0.1:8765` only and prints an access token the first time (stored with mode 0600 in
   `~/.config/iphone-mcp/http-token`; replace it with `--new-token`, or set your own with `IPHONE_MCP_TOKEN`).
   Every request without this token is rejected.

2. Make it reachable – pick one:
   - **[Tailscale](https://tailscale.com)** (simplest): install it on both computers, same tailnet, then
     `tailscale serve --bg 8765` on the computer next to the iPhone, and start the server with
     `IPHONE_MCP_TRUSTED_PROXY=tailscale iphone-mcp serve --http`. The address is
     `https://<machine>.<tailnet>.ts.net/mcp` and only devices in your tailnet can reach it.
   - **[Cloudflare Tunnel](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/)**:
     `cloudflared tunnel --url http://127.0.0.1:8765` gives a public `https://…trycloudflare.com` address
     (a named tunnel with Cloudflare Access is better for repeated use); start the server with
     `IPHONE_MCP_TRUSTED_PROXY=cloudflare`. Here the token is the only lock.

3. On your side, add it as a remote MCP server:

   ```bash
   claude mcp add --transport http iphone https://<host>/mcp --header "Authorization: Bearer <token>"
   ```

   Other clients: URL `https://<host>/mcp`, transport *Streamable HTTP*, header `Authorization: Bearer <token>`.

4. When you're done, stop the server with Ctrl+C. WebDriverAgent stops with it unless another iphone-mcp still uses it.

**Never expose WebDriverAgent's port 8100 directly** (no port forwarding, no tunnel to it): it has no
authentication, so anyone reaching it controls the phone. Only `iphone-mcp serve --http` should be reachable,
and only through a tunnel or private network. `--host 0.0.0.0` makes it listen on every network the computer
is in; use it only inside a network you trust.

Every tool call is logged as one JSON line with time, tool name and client address to `remote.log` in the log
folder (no arguments, so no typed text and no screenshots), as are rejected requests; the file is rotated by
size. If the log cannot be written, tool calls are refused; requests over 4 MB are refused too. After 10 failed sign-ins in a minute an address is blocked for the rest of that minute, and `GET /healthz`
answers without a token for uptime checks. For teams, remote mode can use company sign-in (OAuth) instead of
the shared token – see [Teams & companies](#-teams--companies).

## 🐧 Linux & Windows

Everything except *building* WebDriverAgent works without a Mac. iphone-mcp starts WebDriverAgent through [pymobiledevice3](https://github.com/doronz88/pymobiledevice3)'s XCUITest service and its **root-free userspace tunnel** (iOS 17.4+), over USB or Wi-Fi.

```bash
uvx iphone-mcp setup --prebuilt          # downloads Appium's prebuilt, unsigned WebDriverAgent (.ipa)
# sign it with your Apple ID – Sideloadly (Windows, free Apple ID) or zsign (Linux, paid account)
uvx iphone-mcp setup --ipa signed.ipa    # installs it over USB and remembers its bundle ID
uvx iphone-mcp start                     # or let your agent call iphone_start_agent
```

| | macOS | Linux | Windows |
|---|:-:|:-:|:-:|
| Build & sign WebDriverAgent | ✅ `setup` | ➖ sign the prebuilt `.ipa` | ➖ sign the prebuilt `.ipa` |
| Install WebDriverAgent | ✅ | ✅ `setup --ipa` | ✅ `setup --ipa` |
| Start WebDriverAgent | ✅ Xcode or pymobiledevice3 | ✅ pymobiledevice3 | ✅ pymobiledevice3 |
| Control over USB | ✅ | ✅ needs `usbmuxd` | ✅ needs Apple Devices / iTunes |
| Control over Wi-Fi | ✅ | ✅ `IPHONE_MCP_MODE=wifi` after one USB pairing | ✅ `IPHONE_MCP_MODE=wifi` after one USB pairing |

You can also leave WebDriverAgent running from a Mac and drive it from anywhere on the network:

```bash
IPHONE_MCP_WDA_URL=http://<iphone-ip>:8100 uvx iphone-mcp
```

### Tested on

| Setup | Status |
|---|---|
| macOS 27 + Xcode 27 · iPhone 15 Pro Max, iOS 26.6 · cable and Wi-Fi | ✅ full test incl. `iphone-mcp selftest` |
| macOS 27 + Xcode 27 · iPhone 15 Pro Max, iOS 27.3 | ✅ `selftest --extended` |
| [Live mirror](#-live-mirror) on macOS 27 · iPhone 15 Pro Max, iOS 27.3 · cable and Wi-Fi | ✅ |
| Live mirror on Linux (Ubuntu VM) | ⚠️ window and video decoding tested, but not yet with an iPhone |
| Live mirror on Windows, and with other iPhone models | ⚠️ not tested yet – CI covers Windows without a device |
| Starting WebDriverAgent without Xcode (pymobiledevice3, root-free tunnel) · over USB and over Wi-Fi sync | ✅ `selftest` passed over USB |
| Linux (Ubuntu 26.04 VM) driving the iPhone over Wi-Fi with `IPHONE_MCP_WDA_URL` · `setup --prebuilt` on Linux | ✅ |
| RemotePairing Wi-Fi without a Mac (`IPHONE_MCP_MODE=wifi`) | ⚠️ not tested yet |
| Real Linux / Windows hosts launching WebDriverAgent · iOS 17 and 18 | ⚠️ not tested yet – CI covers Linux and Windows without a device |

**Help wanted:** if you run iphone-mcp on iOS 17/18, Windows or Linux, please
[open an issue](https://github.com/DamienDrash/iphone-mcp/issues/new) with the output of `iphone-mcp doctor` and
`iphone-mcp selftest`, even if everything works.

## 📱 Several iPhones

One iphone-mcp server controls one iPhone. To drive several iPhones at the same time, run one server per
iPhone and tell each which one it is with `IPHONE_MCP_UDID`:

```bash
iphone-mcp doctor                  # lists every connected iPhone with its UDID
iphone-mcp setup --udid <udid-a>   # once per iPhone
iphone-mcp setup --udid <udid-b>
claude mcp add iphone-a -e IPHONE_MCP_UDID=<udid-a> -- uvx iphone-mcp
claude mcp add iphone-b -e IPHONE_MCP_UDID=<udid-b> -- uvx iphone-mcp
```

- Each iPhone has its own WebDriverAgent, its own runtime state and its own log (`wda-<udid>.log`). A server
  only ever waits for, reuses or stops the WebDriverAgent of its own iPhone, so starting `iphone-b` leaves
  `iphone-a` alone. Ending the last server of one iPhone stops only that iPhone's agent.
- `setup` keeps an entry per iPhone. With Xcode, all iPhones share one signed build (same team and bundle ID);
  running `setup` for a new iPhone adds it to the signing profile. Run `setup` for every iPhone before you
  start the servers, since it rebuilds that shared build.
- A server without `IPHONE_MCP_UDID` controls the iPhone you ran `setup` for last, as before.
- `iphone_status` names the iPhone (name, model and UDID) a server controls.
- Within one server, `iphone_list_devices` lists every reachable iPhone and `iphone_select_device` switches to
  another set-up one – handy when one agent works with several phones one after the other.
- Separate config directories per iPhone (`IPHONE_MCP_CONFIG_DIR`) are no longer needed.

Tested so far with one physical iPhone per server; two physical iPhones at once have not been tested yet.
Reports are welcome.

## ⌨️ Command line

| Command | |
|---|---|
| `iphone-mcp` | Run the MCP server on stdio (what your client starts) |
| `iphone-mcp serve --http [--host 127.0.0.1] [--port 8765] [--new-token]` | Run it over HTTP with an access token for [remote access](#-remote-access-support) |
| `iphone-mcp doctor` | Check Xcode / signing / iPhone / connection, and whether a newer version is available |
| `iphone-mcp setup [--udid …] [--team …]` | Build & install WebDriverAgent with Xcode |
| `iphone-mcp setup --prebuilt` · `--ipa FILE` | Without Xcode: download the prebuilt app / install a signed one |
| `iphone-mcp selftest [--extended]` | Try the tools on the iPhone with harmless actions (Settings, scrolling, back); `--extended` also types into the Settings search, opens example.com and closes the browser |
| `iphone-mcp start` · `stop` | Start / stop WebDriverAgent without an MCP client |
| `iphone-mcp mirror [--browser] [--view-only] [--port 8770] [--udid …] [--no-open]` | Show the live iPhone screen, control it and pause the agent ([Live mirror](#-live-mirror), iOS 27) |
| `iphone-mcp auto-unlock on` · `off` · `status` | Optional automatic unlock for test devices ([read the warning](#auto-unlock-optional-off-by-default)) |

The command line speaks **12 languages**: English, 中文, हिन्दी, Español, العربية, Français, বাংলা,
Português, Русский, Bahasa Indonesia, Български and Deutsch – the ten most spoken languages plus Bulgarian and
German. It follows your system language; `IPHONE_MCP_LANG=bg` (or `zh`, `hi`, `es`, `ar`, `fr`, `bn`, `pt`,
`ru`, `id`, `de`, `en`) picks one. The MCP tools stay in English on purpose: the model reads them and works
best with one stable language, and it answers you in yours anyway. The translations were made with AI help;
corrections from native speakers are very welcome (`iphone_mcp/locales/<lang>.json`).

## 🔄 Updating

`uvx iphone-mcp` may keep using a version it has downloaded before. To get the latest release:

| Installed with | Update |
|---|---|
| `uvx` | Use `iphone-mcp@latest` instead of `iphone-mcp` in your client's configuration, then restart the client. uv then looks for a new release at every start (needs internet). In Claude Code: `claude mcp remove iphone -s user`, then `claude mcp add iphone -s user -- uvx iphone-mcp@latest` |
| `pip` | `pip install --upgrade iphone-mcp`, then restart the client |

Prefer to update when you decide? Pin a version, for example `iphone-mcp@1.6.0`.

`uvx iphone-mcp@latest --version` shows the latest version. `iphone-mcp doctor` tells you when a newer one is
available. For that it reads the public package page on PyPI; nothing about you or your iPhone is sent, and
`IPHONE_MCP_UPDATE_CHECK=0` turns it off. The running server never checks. What changed is in the
[changelog](CHANGELOG.md).

## ⚙️ Configuration

| Environment variable | Meaning |
|---|---|
| `IPHONE_MCP_UDID` | The iPhone this server controls; one server per iPhone (see [Several iPhones](#-several-iphones)). Also stops `iphone_select_device` from switching |
| `IPHONE_MCP_LANG` | Language of the command line: `en`, `zh`, `hi`, `es`, `ar`, `fr`, `bn`, `pt`, `ru`, `id`, `bg`, `de` (default: system language) |
| `IPHONE_MCP_UPDATE_CHECK` | `1` (default) lets `doctor` ask PyPI for the latest version; `0` turns it off. The server never asks |
| `IPHONE_MCP_AUTO_UNLOCK_REMOTE` | `0` (default). `1` lets auto-unlock work over `serve --http` too |
| `IPHONE_MCP_MODE` | `auto` (default), `usb` or `wifi` |
| `IPHONE_MCP_ALLOW_PLAIN_WIFI` | `0` (default). `1` also allows the two unencrypted Wi-Fi routes to WebDriverAgent – usbmux over Wi-Fi sync and the iPhone's last known Wi-Fi IP. Only on networks you trust; the Xcode tunnel and the pymobiledevice3 tunnel are encrypted and need no opt-in |
| `IPHONE_MCP_WDA_URL` | Fixed WebDriverAgent address, e.g. `http://192.168.1.42:8100` |
| `IPHONE_MCP_KEEP_AWAKE` | `1` (default) keeps the screen awake while connected, `0` turns it off |
| `IPHONE_MCP_AUTO_RECOVER` | `1` (default) restarts WebDriverAgent and retries once if it crashed or the link dropped |
| `IPHONE_MCP_STOP_ON_EXIT` | `1` (default) stops WebDriverAgent when the last iphone-mcp server exits; `0` leaves it running |
| `IPHONE_MCP_LAUNCHER` | `xcodebuild` (default on macOS) or `pymobiledevice3` |
| `IPHONE_MCP_TEAM_ID` · `IPHONE_MCP_BUNDLE_ID` | Signing team and bundle ID for `setup` |
| `IPHONE_MCP_RUNNER_BUNDLE_ID` | Bundle ID of an installed WebDriverAgent runner (no-Xcode launch) |
| `IPHONE_MCP_TOKEN` | Access token for `serve --http` (at least 16 characters); without it one is generated and stored |
| `IPHONE_MCP_POLICY` | Optional admin policy file that limits apps and tools ([docs/enterprise.md](docs/enterprise.md#admin-policy)) |
| `IPHONE_MCP_TRUSTED_PROXY` | `tailscale` or `cloudflare` when `serve --http` runs behind that tunnel: the client address it reports is used for the failed sign-in block and the audit log. Default `none`; only trusted for requests from 127.0.0.1 |
| `IPHONE_MCP_RATE_LIMIT` | Requests per minute per client in `serve --http` (default 300, `0` = off) |
| `IPHONE_MCP_AUDIT_MAX_MB` · `IPHONE_MCP_AUDIT_BACKUPS` | Rotation of the remote audit log (default 10 MB, 5 files) |
| `IPHONE_MCP_OAUTH_ISSUER` · `…_AUDIENCE` · `…_SCOPES` · `IPHONE_MCP_PUBLIC_URL` | Optional company sign-in for `serve --http` ([docs/enterprise.md](docs/enterprise.md#company-sign-in-oauth)) |
| `IPHONE_MCP_WDA_REF` | WebDriverAgent release to build or download (default: a tested one, verified by commit and checksum) |
| `IPHONE_MCP_WDA_SHA256` | SHA-256 of `WebDriverAgentRunner-Runner.zip` when `setup --prebuilt` downloads a release other than the default |

iphone-mcp writes files only to these places, never to your project:

| What | macOS | Linux / Windows |
|---|---|---|
| Config | `~/.config/iphone-mcp/` | `~/.config/iphone-mcp/` |
| WebDriverAgent source, builds and test results of the running agent | `~/Library/Application Support/iphone-mcp/` | `~/.local/share/iphone-mcp/` |
| Logs | `~/Library/Logs/iphone-mcp/` | `~/.local/share/iphone-mcp/logs/` |

## 🔁 Reliability

- **Self-healing:** if WebDriverAgent crashes or the cable drops mid-session, the next tool call restarts it and
  retries once. If that is impossible (for example because the iPhone is locked), the tool says why.
- **Several agent windows, one iPhone:** every iphone-mcp process joins the running WebDriverAgent session
  instead of replacing it, and none stops the agent while another still uses it.
- **Cleans up:** when the last iphone-mcp server exits, WebDriverAgent is stopped, so port 8100 is not left
  open on the phone. An agent you started by hand with `iphone-mcp start` keeps running.
- **Check it yourself:** `iphone-mcp selftest` drives the real phone through a harmless sequence and prints ✓/✗ per step.

## 📐 Versioning

iphone-mcp follows [Semantic Versioning](https://semver.org). The public interface is the set of **MCP tools,
their parameters and annotations**, the **CLI commands** and the **environment variables** documented here.

- **1.0 is the first stable release** (2026-11-23). Earlier 0.x releases could still rename or merge tools
  (see the CHANGELOG).
- **From 1.0 on (now):** tools and parameters are only removed or renamed in a new major version. A tool that is
  going away is first marked *deprecated* in its description and the CHANGELOG, and keeps working for at least
  one minor release. New optional parameters and new tools come in minor releases.
- The interface is pinned by a snapshot test (`tests/api_contract.json`), so no change slips through by accident.

## 🛡️ Safety

This gives an AI agent hands on your real phone, with your accounts, messages and payment methods.

- The server tells the agent to **ask before anything with real-world effect**: sending messages, purchases, payments, deleting data, changing account or security settings. Watch what it does anyway, and keep your client's tool approvals on.
- **Pause the agent** at any time with `iphone-mcp mirror` ([Live mirror](#-live-mirror)): it can then neither see nor control the iPhone through iphone-mcp.
- iphone-mcp never types passwords, and never a passcode unless you turn on **auto-unlock** yourself (below).
- While WebDriverAgent runs, it listens on port 8100 on the iPhone **without authentication**. Use trusted networks only, and stop it when you're done (`iphone-mcp stop`).
- For access from outside your network use `iphone-mcp serve --http` behind Tailscale or Cloudflare Tunnel ([Remote access](#-remote-access-support)), never port 8100 itself.

### Auto-unlock (optional, off by default)

For unattended test devices, iphone-mcp can enter the iPhone's passcode itself when the agent unlocks the
phone. **This is a real risk on a personal phone:** whoever can use iphone-mcp – an agent, a prompt injection
in a page it reads, anyone with your remote token – can then unlock it and act in every app. Use it only on
test or company devices without personal data.

```bash
pip install 'iphone-mcp[auto-unlock]'   # or: uvx --with keyring iphone-mcp auto-unlock on
iphone-mcp auto-unlock on               # shows the warning, asks for "yes" and the passcode twice
iphone-mcp auto-unlock status
iphone-mcp auto-unlock off
```

- The passcode is kept in the system's credential store (macOS Keychain, Windows Credential Manager, Secret
  Service on Linux) – never in a file, a log or a tool result. Without a secure store it stays off.
- **Experimental:** entering the code on the lock-screen keypad has not been verified on a device yet;
  reports welcome.
- **One attempt:** if the iPhone is still locked afterwards, auto-unlock switches itself off, so a wrong code
  never counts towards iOS's erase limit.
- Over `serve --http` it is off unless `IPHONE_MCP_AUTO_UNLOCK_REMOTE=1`; an admin policy can forbid it
  (`auto_unlock = false`).

What iphone-mcp does and does not protect against, and why: [docs/security-assurance.md](docs/security-assurance.md).
See [SECURITY.md](SECURITY.md) for how to report vulnerabilities and how to verify releases, and the
[latest security review](docs/security-review-2026-12.md).

## 🏢 Teams & companies

Everything here is **optional** – for personal use you need none of it. Details in
**[docs/enterprise.md](docs/enterprise.md)**.

- **Admin policy:** a small file pins the agent to your own apps (by bundle ID), switches tools off, or allows
  only looking – e.g. “the agent may only test our TestFlight build”. Enforced by the server, fail-closed.
- **Company sign-in:** remote mode can accept sign-ins from Microsoft Entra ID, Okta, Google or any OpenID
  Connect provider instead of one shared token (OAuth 2.1, as the MCP specification describes). Each person
  appears by name in the audit log.
- **Audit log for your SIEM:** JSON lines, rotated, never with typed text or screenshots; rate limits and a
  health check for monitoring.
- **Managed iPhones (MDM):** what to allow on supervised devices and how to sign WebDriverAgent with your
  company's Apple Developer team.
- **Licence:** GPL-3.0 – internal use, including with proprietary apps and agents, creates no obligations
  ([docs/LICENSING.md](docs/LICENSING.md)).
- **Governance:** response times, decision making and how to become a maintainer – companies that rely on
  iphone-mcp are welcome to join ([GOVERNANCE.md](GOVERNANCE.md)).

## 🩺 Troubleshooting

| Symptom | Fix |
|---|---|
| `Unable to find a destination matching … id:` | The iPhone isn't connected right now – replug, unlock, run `iphone-mcp doctor`. |
| “Unlock … to Continue” / “device is locked” | Unlock the iPhone; the start continues by itself. |
| “Automation Running – Hold both volume buttons to stop” | iOS 15 and later displays this banner while WebDriverAgent is running. iOS keeps it visible on the phone and omits it from screenshots. Hold both volume buttons to end the session. With `IPHONE_MCP_AUTO_RECOVER` enabled, the next call can restart WebDriverAgent. If the banner persists after you quit the agent, the session is still active. Run `iphone-mcp stop` to end it. |
| `unavailable` after unplugging | Wi-Fi isn't set up – see [Wi-Fi](#-wi-fi). Is the iPhone on the same Wi-Fi as the computer? |
| Signing errors during `setup` | Xcode → Settings → Accounts: sign in. Use `--team` if you're in several teams. |
| Worked yesterday, not today (free Apple ID) | The signature expired after 7 days – run `iphone-mcp setup` again. |
| Runner exits immediately | Settings → Developer → **Enable UI Automation**, and trust the developer app under General → VPN & Device Management. |

Logs: `~/Library/Logs/iphone-mcp/wda-<udid>.log` (runtime, one per iPhone) and `build.log` (setup).

## 🤝 Contributing

Issues and pull requests are welcome – see [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

- **New here?** Pick an issue labelled [`good first issue`](https://github.com/DamienDrash/iphone-mcp/labels/good%20first%20issue) – most need no iPhone.
- **Have a Windows PC, an iPhone on iOS 17/18, or Linux with USB?** Run `iphone-mcp selftest` and send a
  [compatibility report](https://github.com/DamienDrash/iphone-mcp/issues/new?template=compatibility_report.yml) – that is the most useful help right now.
- **Found a security problem?** Report it [privately](https://github.com/DamienDrash/iphone-mcp/security/advisories/new), not as an issue.
- **Want to help maintain it?** Maintainers are welcome – as individuals or on behalf of a company. See
  [GOVERNANCE.md](GOVERNANCE.md#becoming-a-maintainer).
- **What's next?** The [roadmap](docs/roadmap.md) lists what is planned for the coming year – and what is not.

Run the checks with:

```bash
uv sync && uv run pytest && uv run mypy && uv run ruff check . && uv run ruff format --check .
```

## 👤 Author

Built by **Damien Frigewski** – [@DamienDrash](https://github.com/DamienDrash).

## 💖 Support the project

iphone-mcp gives an agent a real iPhone – your own. Device clouds rent one for $2,388 a year per parallel session and more ([comparison](docs/COMPARISON.md)). It is free and open source, and it stays that way. If it saves you time or a subscription, you can support its development through **[GitHub Sponsors](https://github.com/sponsors/DamienDrash)**. Monthly and one-time options are available, and every amount helps. **Sponsoring unlocks nothing in the software**: no paid features, no early builds. It keeps the work going: testing on more iPhones and iOS versions, and quick fixes when a new iOS release breaks something.

<a href="https://github.com/sponsors/DamienDrash"><img src="https://img.shields.io/badge/Sponsor_on_GitHub-%E2%9D%A4-db61a2?style=for-the-badge&logo=githubsponsors&logoColor=white" alt="Sponsor Damien Frigewski on GitHub"></a>

A ⭐ on GitHub helps too – it makes iphone-mcp easier for others to find.

## 📄 License & credits

[GPL-3.0-or-later](LICENSE). The GPL follows from [pymobiledevice3](https://github.com/doronz88/pymobiledevice3), which iphone-mcp builds on. Using it inside a company – also with proprietary apps, agents and CI – creates no obligations; see the [licensing FAQ](docs/LICENSING.md). Every file carries an SPDX licence header ([REUSE](https://reuse.software)-compliant).

[WebDriverAgent](https://github.com/appium/WebDriverAgent) (BSD-3-Clause, © Meta Platforms and Appium contributors) is downloaded and built or installed on your own machine; it is not redistributed here.

Not affiliated with Apple. iPhone, iOS and Xcode are trademarks of Apple Inc.
