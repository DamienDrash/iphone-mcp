# iphone-mcp for teams and companies

Everything on this page is **optional**. For personal use you need none of it: without a policy file and
without company sign-in, iphone-mcp works exactly as described in the README.

- [Admin policy: limit what the agent may do](#admin-policy)
- [Remote access with company sign-in (OAuth)](#company-sign-in-oauth)
- [Audit log, rate limits and health check](#audit-log-rate-limits-and-health-check)
- [Managed iPhones (MDM)](#managed-iphones-mdm)
- [Data flow and threat model](#data-flow-and-threat-model)
- [Licence, support and governance](#licence-support-and-governance)

## Admin policy

A policy file pins the agent to your own apps, switches tools off or allows only looking. The server checks
it itself, so an agent cannot turn it off. It applies to both the local server (stdio) and remote mode.

iphone-mcp reads, in this order:

1. the file named in `IPHONE_MCP_POLICY` (it must exist, otherwise the server does not start),
2. `~/.config/iphone-mcp/policy.toml` or `policy.json`,
3. nothing – no restrictions (the default).

```toml
# ~/.config/iphone-mcp/policy.toml
read_only = false                     # true: only status, screenshot, UI tree, wait_for and list_apps
allowed_apps = ["com.example.myapp", "com.apple.TestFlight"]   # bundle IDs; see iphone_list_apps
deny_tools = ["iphone_type"]          # tool names to switch off entirely
allowed_urls = ["myapp://", "https://staging.example.com/"]    # prefixes iphone_open_url may open
```

| Key | Effect |
|---|---|
| `read_only` | Removes every tool that changes something on the screen. The agent can still start WebDriverAgent and look. |
| `allowed_apps` | `iphone_launch_app` / `iphone_close_app` only accept these bundle IDs. Taps, swipes, scrolling, pinching and typing only work while one of them is in front (not on the home screen or in another app). System panels (`iphone_swipe(system=…)`: Control Center, notifications) are off. Looking (screenshots, UI tree, app list) is not limited – use `deny_tools` for that. |
| `deny_tools` | These tools disappear from the server; the agent never sees them, and `iphone_batch` cannot run them either. Unknown names are an error. To allow only single steps, add `iphone_batch`; to keep the agent on one iPhone, set `IPHONE_MCP_UDID` (then `iphone_select_device` refuses to switch). |
| `allowed_urls` | `iphone_open_url` only opens URLs that start with one of these prefixes. With `allowed_apps` but without `allowed_urls`, `iphone_open_url` is switched off, because a link can open any app. |
| `auto_unlock` | `false` forbids [auto-unlock](../README.md#auto-unlock-optional-off-by-default): iphone-mcp never enters a stored passcode, even if someone turned it on for this iPhone. Default `true` (it is still off until the owner turns it on). |

Example – “the agent may only test our TestFlight build”:

```toml
allowed_apps = ["com.example.myapp", "com.apple.TestFlight"]
```

`iphone-mcp doctor` shows the active policy. A policy that cannot be read, is not valid TOML/JSON or has an
unknown key stops the server (fail closed) instead of being ignored.

**What it is not:** a sandbox. It is a guard rail that stops an agent from wandering off; it is enforced in
iphone-mcp, not in iOS. Anyone with access to the computer can edit the file, so protect it like other
configuration (for example deploy it read-only with your Mac management tool). For hard isolation on the
phone itself, use iOS features: Single App Mode / Autonomous Single App Mode or MDM restrictions.

## Company sign-in (OAuth)

By default, remote mode (`iphone-mcp serve --http`) uses one shared access token. For teams, iphone-mcp can
instead accept sign-ins from your identity provider – Microsoft Entra ID, Okta, Google, Auth0, Keycloak or
any other OpenID Connect provider. iphone-mcp then acts as an OAuth 2.1 **resource server** as the
[MCP authorization specification](https://modelcontextprotocol.io/specification/latest/basic/authorization)
describes it:

- it publishes `/.well-known/oauth-protected-resource/mcp`, so MCP clients find your provider and sign the
  user in there (iphone-mcp never sees passwords);
- it checks every JWT access token: signature against the provider's published keys, issuer, audience,
  expiry and the required scopes; only asymmetric algorithms are accepted;
- the audit log names the person (`preferred_username`, `upn`, `email` or `sub`), and access ends when the
  token expires or the account is disabled at the provider.

| Variable | Meaning |
|---|---|
| `IPHONE_MCP_OAUTH_ISSUER` | Issuer URL of your provider – turns company sign-in on, e.g. `https://login.microsoftonline.com/<tenant-id>/v2.0` |
| `IPHONE_MCP_OAUTH_AUDIENCE` | The audience (`aud`) your provider puts into tokens for iphone-mcp, e.g. `api://iphone-mcp` |
| `IPHONE_MCP_PUBLIC_URL` | The https address clients use, e.g. `https://iphone.example.com/mcp` |
| `IPHONE_MCP_OAUTH_SCOPES` | Optional: scopes every token must carry, space-separated, e.g. `iphone.use` |
| `IPHONE_MCP_OAUTH_JWKS_URL` | Optional: the provider's key set; found automatically from the issuer's OpenID configuration |

With `IPHONE_MCP_OAUTH_ISSUER` set, the shared token is not used at all.

**Setting up the provider (outline):**

1. Register iphone-mcp as an API / resource in your provider and give it an identifier – that is the
   audience. In Entra ID: *App registrations → New registration → Expose an API*, set the Application ID URI
   (`api://iphone-mcp`) and add a scope such as `iphone.use`. In Okta: an authorization server with that
   audience and a custom scope.
2. Allow only the people or groups who may control the phones (Entra: *Enterprise applications →
   Assignment required*; Okta: access policy). This is where you decide who gets in.
3. Register the MCP client (for example Claude Code or your company's agent platform) as a client of that
   API, as your provider and client document it.
4. Start iphone-mcp behind HTTPS (Tailscale Serve, Cloudflare Tunnel or your reverse proxy):

   ```bash
   export IPHONE_MCP_OAUTH_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
   export IPHONE_MCP_OAUTH_AUDIENCE=api://iphone-mcp
   export IPHONE_MCP_OAUTH_SCOPES=iphone.use
   export IPHONE_MCP_PUBLIC_URL=https://iphone.example.com/mcp
   iphone-mcp serve --http
   ```

Token checks are covered by automated tests with locally generated keys. A sign-in against a real Entra ID or
Okta tenant has not been tested by the maintainer yet – reports are very welcome.

## Audit log, rate limits and health check

These apply to remote mode (`serve --http`) and need no setup.

**Audit log** – `remote.log` in the log folder (see `iphone-mcp doctor`), one JSON object per line, file mode
0600, rotated by size:

```json
{"ts": "2026-12-01T09:14:03.120+01:00", "event": "tool_call", "tool": "iphone_tap", "user": "ada@example.com", "client": "127.0.0.1 (tailscale-user-login: ada@example.com)", "path": "/mcp"}
```

Events: `tool_call`, `rejected` (with `reason`), `blocked` (too many failed sign-ins), `rate_limited`.
Tool **arguments are never logged** – no typed text, no URLs, no screenshots. Ship the file to your SIEM
with your usual log forwarder (Splunk Universal Forwarder, Elastic Agent, Fluent Bit, …).

| Variable | Default | Meaning |
|---|---|---|
| `IPHONE_MCP_AUDIT_MAX_MB` | `10` | Size at which `remote.log` is rotated |
| `IPHONE_MCP_AUDIT_BACKUPS` | `5` | Rotated files kept (`remote.log.1` … `.5`) |
| `IPHONE_MCP_RATE_LIMIT` | `300` | Requests per minute per person (OAuth) or client address; `0` turns it off |

After 10 failed sign-ins within a minute from one address, that address gets HTTP 429 for the rest of the
minute – before the token is even checked, so guessing the shared token is not practical. Behind Tailscale
Serve or Cloudflare Tunnel every request comes from 127.0.0.1; set `IPHONE_MCP_TRUSTED_PROXY=tailscale` or
`cloudflare` so the real client address from that tunnel is used. Only that one header is trusted, and only
from 127.0.0.1 – other forwarding headers can be forged by the client and are ignored.

The audit log fails closed: if it cannot be written, tool calls are refused (HTTP 503). Requests over 4 MB are
refused (HTTP 413). Tool names that the server does not know are logged as `?`, and a batch of more than 20
calls as one `(batch)` line with a count, so a client cannot flood the log. With company sign-in the rate limit
is counted per issuer and subject (`sub`), so a changed display name does not reset it.

**Health check** – `GET /healthz` answers `{"status": "ok"}` without sign-in and without revealing anything
about the phone, for load balancers and uptime monitors.

## Managed iPhones (MDM)

iphone-mcp works on company-owned, supervised iPhones, with a few requirements. This section has not been
tested by the maintainer on MDM-managed devices yet; reports are welcome.

**On the iPhone** (once per device, done by a person holding it):

- *Settings → Privacy & Security → Developer Mode* on (the phone restarts and asks for the passcode).
- *Settings → Developer → Enable UI Automation* on.
- Trust the computer it is connected to (*Trust This Computer*).

**MDM restrictions to check:**

- **Pairing with computers.** On supervised devices MDM can forbid pairing with any computer other than the
  one used for supervision ("Allow pairing with non-Configurator hosts"). iphone-mcp needs the Mac or PC next
  to the iPhone to be paired, so either allow pairing or supervise the devices from that computer.
- **App installation.** WebDriverAgent is installed as an app. Restrictions that block installing apps
  outside the App Store also block it.
- **Developer Mode.** Check with your MDM vendor whether your profile allows it; without Developer Mode
  WebDriverAgent cannot run.

**Signing WebDriverAgent with the company team:**

- Use your company's Apple Developer team instead of personal Apple IDs: `iphone-mcp setup --team <TEAM_ID>`
  (or `IPHONE_MCP_TEAM_ID`). Its development profiles last one year instead of seven days.
- WebDriverAgent runs as an XCUITest runner, which needs a **development** signature. Register the test
  iPhones' UDIDs in the team (Apple allows 100 iPhones per team and year), or let your MDM install the
  provisioning profile.
- When an app is installed by MDM, iOS trusts its developer automatically; when it is installed by hand,
  someone has to trust the developer once under *Settings → General → VPN & Device Management*
  ([Apple: install custom enterprise apps](https://support.apple.com/118254)).
- Without Xcode (Linux/Windows hosts), sign the prebuilt `.ipa` with the same team certificate and install
  it with `iphone-mcp setup --ipa signed.ipa`.

## Data flow and threat model

What goes where when an agent controls the phone:

| Data | Where it goes |
|---|---|
| Screenshots, UI tree (screen text) | iphone-mcp → **your MCP client → your AI model provider**. Treat the phone's screen as shared with that provider: use test accounts and test data, and your provider's enterprise / zero-retention terms where needed. |
| Taps, typed text, URLs | MCP client → iphone-mcp → WebDriverAgent on the iPhone. Not stored by iphone-mcp; the remote audit log has tool names only (for `iphone_batch`, the tool of every step). |
| WebDriverAgent traffic | Between the computer and the iPhone only: cable, or the encrypted Xcode / pymobiledevice3 tunnel. Unencrypted Wi-Fi routes are off unless `IPHONE_MCP_ALLOW_PLAIN_WIFI=1`. Port 8100 has no authentication – never expose it. |
| Telemetry | None. iphone-mcp sends no usage data to the maintainer or any third party. |
| Update check | Only `iphone-mcp doctor`: one request for the public package page on PyPI, without any data about the user, the iPhone or the installed version. `IPHONE_MCP_UPDATE_CHECK=0` turns it off. The server never checks. |

Main risks and the controls for them:

| Risk | Control |
|---|---|
| The agent does something with real-world effect (messages, purchases, deletion) | Server instructions tell it to ask first; client tool approvals; admin policy (`allowed_apps`, `deny_tools`, `read_only`); use test devices and test accounts |
| Someone else reaches the remote server | Bound to 127.0.0.1 by default; shared token or company sign-in; HTTPS through Tailscale / Cloudflare / your proxy; failed sign-in blocking; audit log |
| Someone reaches WebDriverAgent directly | Never forward port 8100; WebDriverAgent stops when the last server exits |
| Passwords or passcodes typed by the agent | iphone-mcp never types them; the user unlocks the phone |
| Prompt injection from content on the screen | Admin policy limits what the agent can reach; keep client approvals on for actions |
| Compromised dependency or release | Pinned and verified CI actions, CodeQL, Dependabot, OpenSSF Scorecard, PyPI Trusted Publishing with attestations |

## Licence, support and governance

- **Licence:** GPL-3.0-or-later. Using iphone-mcp inside your company – including with proprietary apps,
  agents and CI – creates no obligation; obligations only start when you distribute a modified iphone-mcp.
  Details: [docs/LICENSING.md](LICENSING.md).
- **Software bill of materials:** every GitHub release attaches a signed CycloneDX 1.6 SBOM of the runtime
  dependencies (versions, licences, package URLs, dependency graph) for your dependency and licence scanners;
  see [verifying releases](../SECURITY.md#verifying-releases).
- **Support:** community support through GitHub issues, with the response times in
  [GOVERNANCE.md](../GOVERNANCE.md). Security reports: [SECURITY.md](../SECURITY.md).
- **Becoming a maintainer:** people and companies who rely on iphone-mcp are welcome to help maintain it –
  see [GOVERNANCE.md](../GOVERNANCE.md#becoming-a-maintainer).
