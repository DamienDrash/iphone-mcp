# Security requirements and assurance case

This page states what you can and cannot expect from iphone-mcp in terms of security (its security
requirements), and argues why the software meets them: threat model, trust boundaries, secure design
principles, how common weaknesses are countered, and how this is verified. The parts and data flows are
described in [architecture.md](architecture.md); reporting a vulnerability: [SECURITY.md](../SECURITY.md).

## What you can expect

1. **Only you decide who controls the phone.** The local server is reachable only by the MCP client that
   started it (stdio, no network port). Remote mode refuses every request without a valid shared token or a
   valid OAuth access token, and listens on `127.0.0.1` unless you choose otherwise.
2. **No secrets typed or stored for the user.** iphone-mcp never types passwords, passcodes or payment data,
   and never stores them. A locked iPhone has to be unlocked by a person. The one exception is opt-in:
   with auto-unlock turned on by the owner in a terminal, the iPhone passcode is kept in the OS credential
   store and entered once per unlock; a failed attempt switches it off, remote use and the admin policy can
   forbid it. Anyone who can use iphone-mcp can then unlock that phone – meant for test devices only.
3. **Admin limits are enforced by the server.** With a policy file, tools outside the policy are removed and
   apps and URLs outside the allow-lists are refused; an unreadable or invalid policy stops the server.
4. **Accountability in remote mode.** Every tool call and every rejected request is written to an audit log
   with time, tool name and client (and the person, with OAuth) – never with tool arguments.
5. **Nothing leaves the machine except what the agent asks for.** No telemetry. Screenshots and screen text go
   only to the MCP client that requested them. The command `iphone-mcp doctor` reads the public package page on
   PyPI to mention a newer version; it sends no data about the user or the iPhone and can be turned off.
6. **Supply-chain integrity.** Releases are built by GitHub Actions and published with PyPI Trusted
   Publishing; every PyPI file has a Sigstore-signed attestation, and GitHub releases attach a signed SLSA
   provenance and a signed CycloneDX SBOM (see [verifying releases](../SECURITY.md#verifying-releases)).

## What you cannot expect

- **No protection against the agent you connect.** iphone-mcp does what the agent asks within the tools and
  the policy. If the agent is wrong or manipulated (for example by text on the screen – prompt injection), it
  can do anything the phone's unlocked user can do in the allowed apps. Keep tool approvals in your client
  on, use the policy and test devices with test accounts.
- **No sandbox.** The admin policy is a guard rail in iphone-mcp, not an iOS restriction. Anyone who can
  change files or run programs as your user on the computer can change or bypass it. For hard limits use iOS
  features (Single App Mode, MDM restrictions).
- **WebDriverAgent itself has no authentication.** While it runs, anyone who can reach port 8100 on the iPhone
  can control it. iphone-mcp never exposes this port, but it cannot stop other software on the same network
  from reaching the phone directly. Use trusted networks and stop WebDriverAgent when you are done.
- **Privacy towards your AI provider** is outside iphone-mcp's control: screenshots and screen text the agent
  requests are sent to the model provider your client uses.
- **Transport security in remote mode** comes from the tunnel or proxy in front (Tailscale, Cloudflare Tunnel,
  your HTTPS reverse proxy). iphone-mcp itself speaks plain HTTP on the loopback interface.
- **WebDriverAgent speaks plain HTTP.** iphone-mcp reaches it through the encrypted Xcode or pymobiledevice3
  tunnel or over the USB cable. The two routes that would send this HTTP unencrypted across the network
  (usbmux Wi-Fi sync, last known Wi-Fi IP) are off unless you set `IPHONE_MCP_ALLOW_PLAIN_WIFI=1`; a fixed
  `IPHONE_MCP_WDA_URL` is used as you give it.

## Threat model

**Assets:** control of the iPhone (and the accounts and data on it), the screen content, the remote-mode
token and OAuth access tokens, the integrity of the released package.

| Threat actor | Goal | Main controls |
|---|---|---|
| Stranger on the internet or the local network | Control the phone through remote mode | Loopback binding by default; mandatory token (≥16 characters, generated with `secrets`) or OAuth; constant-time token comparison; failed sign-in blocking; rate limit; audit log |
| Stranger on the same Wi-Fi as the iPhone | Control the phone through WebDriverAgent | WebDriverAgent runs only while needed and stops with the last server; documentation warns never to forward port 8100 |
| Content on the screen (web page, message) | Steer the agent (prompt injection) | Server instructions to ask before real-world effects; client approvals; admin policy (`allowed_apps`, `deny_tools`, `read_only`, `allowed_urls`) |
| Web page in the browser, or another user of the computer | See or control the phone through `iphone-mcp mirror` | Loopback only; key in the link, then an `HttpOnly`, `SameSite=Strict` cookie; `Host`, `Origin` and `Sec-Fetch-Site` checks; no framing; fixed list of paths |
| Authenticated remote user | Exceed their role, hide their actions | Policy applies to remote mode too; per-person rate limit; audit log names the person (OAuth) |
| Attacker on the supply chain | Ship modified code | Pinned GitHub Actions (by commit), CodeQL, zizmor, Dependabot, OpenSSF Scorecard, branch protection with required checks, Trusted Publishing with Sigstore attestations |

## Trust boundaries

1. **MCP client ↔ iphone-mcp (stdio).** Same user, same machine. Tool arguments are untrusted input and are
   validated against the tool schemas.
2. **Network ↔ remote gate.** Everything before the gate is untrusted. Requests are authenticated before they
   reach the MCP app; the only exceptions are `GET /healthz` (returns a fixed answer) and, with OAuth, the
   public protected-resource metadata.
3. **iphone-mcp ↔ WebDriverAgent.** Over the encrypted Xcode or pymobiledevice3 tunnel or the USB cable;
   unencrypted Wi-Fi routes only after opt-in. WebDriverAgent's answers are parsed as data (JSON, images) only.
4. **iphone-mcp ↔ identity provider.** Keys and metadata are fetched over HTTPS only; redirects are not
   followed.
5. **Browser ↔ mirror.** `iphone-mcp mirror` treats every request as untrusted until it carries the cookie that the
   printed link hands out. The stream server behind it listens on a random loopback port with a random password.
   The floating window gives the page no access to its process; the page can ask the mirror only to resize, move,
   pin or close the window and to save a picture or recording in Downloads under a name the mirror chooses.
6. **Admin ↔ user.** The policy file is trusted configuration; it is read once at start and checked strictly.

## Secure design principles

| Principle | How it is applied |
|---|---|
| Economy of mechanism | Small code base (about 3,300 lines of Python), one purpose per module, no plug-in system, few dependencies. |
| Fail-safe defaults | Remote mode is off by default; when on, it binds to `127.0.0.1` and refuses requests without valid credentials. An invalid policy stops the server instead of being ignored. With `allowed_apps` but no `allowed_urls`, `iphone_open_url` is switched off. Unencrypted Wi-Fi routes to WebDriverAgent are off unless explicitly allowed. |
| Complete mediation | Every remote request passes the gate; every in-app gesture checks the foreground app against the policy at the time of the call. |
| Open design | All code and the security reasoning are public; security relies on secrets (tokens, keys), not on obscurity. |
| Separation of privilege | OAuth checks issuer, audience, expiry, signature and, optionally, scopes – all must pass. |
| Least privilege | No root or administrator rights needed (pymobiledevice3 userspace tunnel); remote mode can be limited to looking (`read_only`); CI workflows run with read-only tokens unless a job needs more. |
| Least common mechanism | One WebDriverAgent per iPhone is shared only between servers of the same user on the same machine; per-device state is locked. |
| Psychological acceptability | Safe behaviour needs no setup: personal use needs no configuration, the token is created and stored automatically, `iphone-mcp doctor` explains the active state. |

## Countering common weaknesses

| Weakness (CWE / OWASP) | Countermeasure |
|---|---|
| Missing or weak authentication (CWE-287, CWE-306) | Mandatory token with minimum length or OAuth; no remote mode without either. |
| Timing attacks on secrets (CWE-208) | Token compared with `hmac.compare_digest`. |
| Brute force (CWE-307) | Address blocked after 10 failed sign-ins per minute, before the token is checked. |
| Improper JWT validation (CWE-347) | Only asymmetric algorithms (`RS*`, `PS*`, `ES*`, `EdDSA`); `none` and HMAC are rejected; `exp`, `iss`, `aud` required. |
| Server-side request forgery via key discovery (CWE-918) | Only `https://` issuer and key-set URLs (except `http://localhost` for testing); redirects not followed. |
| Injection into WebDriverAgent predicates (CWE-74) | Text used in element queries is escaped (`predicate_escape`) and fuzzed. |
| Improper input validation (CWE-20) | Tool arguments validated by Pydantic schemas (types, ranges, fixed choices); policy keys and types validated against an allow-list; JSON-RPC bodies above 4 MB are not parsed for logging. |
| Uncontrolled resource consumption (CWE-400) | Rate limit per client; body size cap for logging; bounded token cache; size-rotated audit log. |
| Sensitive data in logs (CWE-532) | Tool arguments (typed text, URLs) and screenshots are never logged; log mode 0600. |
| Insecure file permissions (CWE-276) | Token and audit log created with mode 0600; token file created exclusively. |
| Use of components with known vulnerabilities (OWASP A06) | Dependabot security updates; locked dependency versions (`uv.lock`); upper bounds on major versions. |

## Input validation

All inputs from outside are checked against what is allowed and rejected otherwise:

- **Tool arguments:** JSON schemas generated from the type annotations; numbers have ranges (for example
  JPEG quality 20–95, wait time 1–60 s), directions and gestures are fixed choices (`Literal`). The MCP SDK
  rejects calls that do not match before any code runs.
- **HTTP requests in remote mode:** only `Authorization: Bearer` with a valid token is accepted; unknown paths
  go to the MCP app only after authentication.
- **Policy file:** only the four known keys; each value has a fixed type; tool names must exist.
- **Access tokens:** see the JWT row above.
- **Data from WebDriverAgent:** parsed as JSON or image data; malformed answers become error messages.

## Hardening

- Loopback binding by default; `--host 0.0.0.0` must be chosen explicitly and the documentation warns about it.
- Python is memory-safe; there is no native code in iphone-mcp.
- WebDriverAgent is stopped when the last iphone-mcp process exits, so it does not stay reachable.
- WebDriverAgent sources are cloned from Appium's repository at a pinned, tested release tag over HTTPS, and the
  checked-out commit must match the pinned commit. The prebuilt download (`setup --prebuilt`) must match the
  pinned SHA-256; for any other release the user has to supply the expected checksum.
- CI and release workflows: actions pinned by commit, minimal token permissions, no persisted credentials,
  audited with zizmor; releases only from protected `main`.

## Verification

- 200+ automated tests with at least 90 % coverage of statements and branches (enforced in CI), run on macOS, Linux and Windows with Python 3.11–3.13 on every change, including tests
  for authentication, rate limits, token checks and the policy.
- Fuzzing: Hypothesis property tests in every test run, and coverage-guided Atheris fuzzing in CI.
- Static analysis: CodeQL (Python and Actions), ruff, mypy, zizmor; OpenSSF Scorecard weekly.
- Real-device `iphone-mcp selftest` before releases.
- Security review of all code and workflows: [December 2026](security-review-2026-12.md) (findings, fixes and
  accepted residual risks).

## Known limitations

- Company sign-in (OAuth) and MDM-managed devices have not yet been tested by the maintainer against a real
  Entra ID or Okta tenant or a real MDM; the token checks are covered by automated tests.
- The [security review of December 2026](security-review-2026-12.md) was done by the maintainer with an AI
  assistant, not by an independent party. No independent security review has been done yet.
- Another user account on the same Mac can reach WebDriverAgent through the local port forward while it runs
  (web pages cannot: the forward checks the `Host` header). Use a Mac only you use.
- The pause button of `iphone-mcp mirror` binds iphone-mcp's tools, not the computer: an agent that can also run
  programs as your user could lift the pause or reach the iPhone in another way.
- Cookies do not distinguish ports: another web server on 127.0.0.1 that you visit in the same browser receives the
  mirror's cookie.
