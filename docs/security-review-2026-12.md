<!--
SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
SPDX-License-Identifier: GPL-3.0-or-later
-->

# Security review, December 2026

**Scope:** every module in `iphone_mcp/` and all GitHub workflows, at the state of `main` after 1.1.1 plus
the opt-in Wi-Fi change. Checked against the [security requirements and threat model](security-assurance.md),
the [trust boundaries](security-assurance.md#trust-boundaries), [enterprise features](enterprise.md) and the
[architecture](architecture.md).

**Who and how:** the maintainer, with an AI assistant (Claude) doing a read-only review. That review read
all the code and ran small local experiments with no network access. This is **not an independent review**:
reviewer and author are on the same side. The fixes listed below are in 1.2.0, each with
regression tests.

**Result:** no authentication bypass, no shell or predicate injection, no unsafe deserialisation. The main gaps
were in rate limiting and the audit log of remote mode, and in what other programs on the same Mac can reach.

## Findings and what was done

| # | Severity | Finding | Fix |
|---|---|---|---|
| 1 | Medium | **Remote mode: the failed sign-in block could be bypassed.** The rate-limit key included the Tailscale and Cloudflare client headers even when no tunnel set them. Changing them on every request gave a fresh key each time, and the key store could grow without limit. | Tunnel headers count only if the admin names the tunnel (`IPHONE_MCP_TRUSTED_PROXY=tailscale\|cloudflare`), only that one header, and only for requests from this computer. A check no longer creates entries. The key count is capped; above the cap, new clients share one bucket. |
| 2 | Medium | **Remote mode: an authenticated user could avoid or flood the audit log.** (a) Bodies over 4 MB were passed on without a log entry. (b) Arbitrary tool names and large batches could force the log through all its backups. (c) Spoofable headers came first in the `client` field. (d) Write errors were ignored. | (a) Too-large bodies are answered with 413 and logged as rejected. (b) Unknown tool names are logged as `?`, and more than 20 calls in one batch become a single line with a count. (c) As in #1. (d) If the log cannot be written, the call is refused with 503 (fail closed). |
| 3 | Medium | **The local WebDriverAgent port forward could be reached by other local users and, through DNS rebinding, by web pages.** WebDriverAgent has no authentication, port 8100 was predictable, and nothing checked the `Host` header. | The local forward only answers requests whose `Host` is `127.0.0.1`, `localhost` or `[::1]` with its port; anything else gets 421. The port is random. In 1.2.0 this covered the launcher; after 1.2.0 the usbmux route uses the same forward. Residual risk below. |
| 4 | Low | **A stale or reused process ID could be stopped.** The saved WebDriverAgent PID was trusted whenever some process had that number. | The PID is only signalled if it is still `xcodebuild`. No plain `kill` fallback after a failed process-group kill. |
| 5 | Low | **Admin policy gaps.** `allowed_urls` without a path (`https://staging.example.com`) also matched look-alike hosts. With `allowed_apps`, the agent could open Control Center or notifications from an allowed app. Read tools are not limited by `allowed_apps`. | URLs without a path end at the host. System-panel swipes are refused with `allowed_apps`. The documentation now says that looking is not limited and that `deny_tools` is the way to limit it. |
| 6 | Low | **OAuth URL checks were string prefixes.** `http://localhost.attacker.tld` passed as "this computer". The PyJWT floor allowed versions that were not checked. | The issuer, public URL and key-set URL are parsed: HTTPS with a host, or HTTP only to `localhost`, `127.0.0.1` or `::1`. PyJWT ≥ 2.15. |
| 7 | Low | **Setup: a custom WebDriverAgent release was built without a commit check**, and an existing checkout was reused by tag name. | A source build needs a known commit (pinned for the default release, `IPHONE_MCP_WDA_COMMIT` for others). An existing checkout is reused only if it is that commit. The prebuilt download already needed a SHA-256. |
| 8 | Low | **Release workflow:** no check that a tag is on `main`; the job that ran tests also held the PyPI publishing token; the tag was interpolated into a script. | Build and tests run in a job without publishing rights, from the lock file, after `git merge-base --is-ancestor` checks the tag is on `main`. Only a separate job, which runs no project code, can publish. The tag goes through an environment variable. |
| 9 | Info | Non-HTTP requests (WebSocket) passed the gate without authentication; the OAuth identity used `preferred_username`, which can change. | Only `lifespan` passes. Rate limit and audit key on issuer plus subject (`iss`, `sub`); the name is only shown. |

Found earlier in the same work and fixed before the review:

- WebDriverAgent over Wi-Fi without a tunnel is plain HTTP. These routes are now off unless
  `IPHONE_MCP_ALLOW_PLAIN_WIFI=1`.
- A deeply nested JSON body made the audit parser raise `RecursionError`. Found by fuzzing.
- `av` 18.1.0, locked as a dependency, was yanked for memory corruption. Now 18.1.1.

## Checked and found sound

- **Bearer token:** compared with `hmac.compare_digest`. The token file is recreated with `O_EXCL` at mode
  0600.
- **Order of checks in remote mode:** health check (exact path, GET/HEAD), then `/.well-known/` (OAuth only),
  then failure block, then authentication, then rate limit. Every other path needs authentication.
- **JWT checks:** only asymmetric algorithms; `exp`, `iss` and `aud` required; the key set is fetched without
  following redirects.
- **No injection paths:** agent input reaches WebDriverAgent only inside JSON bodies, never in URL paths, shell
  commands or file paths. Predicate strings are escaped. No `shell=True`, `eval` or `pickle`.
- **Audit parser:** in the reviewer's tests (big numbers, BOM, UTF-16, invalid UTF-8, duplicate keys, trailing
  data), no input made the audit parser fail while the MCP SDK accepted the call.
- **Policy:** unknown keys or wrong types stop the server (fail closed); bundle IDs compare exactly.
- **State files:** written atomically under a file lock.
- **Workflows:** actions pinned by commit, minimal permissions, no persisted credentials, the MCP publisher
  verified with cosign.

## Residual risks (accepted, documented)

- **Other users on the same Mac:** the local port forward to WebDriverAgent checks the `Host` header, which
  stops web pages, but another user account on the same Mac can still connect to it while it runs.
  Mitigation: use a Mac only you use, and stop WebDriverAgent when you are done (`iphone_stop_agent`).
  *Update after 1.2.0:* until then, the usbmux route used pymobiledevice3's forwarder, which could not check
  `Host`; it now uses the same checked forward as the launcher ([forwarder.py](../iphone_mcp/forwarder.py)).
- **Foreground check and gesture** are two separate requests to WebDriverAgent, so the app in front can change
  in between (a small race). With `allowed_apps`, `iphone_press_button("home")` is allowed; the next gesture
  is refused because the home screen is not an allowed app.
- **PID check:** another `xcodebuild` that happens to get the old process ID would pass the check. This needs
  the same user and a reused ID.
- **Audit log rotation:** two remote servers sharing `remote.log` can race when rotating; only lines are lost.

## Next review

Before 2.0, or within a year, whichever comes first. An independent review is welcome; see
[SECURITY.md](../SECURITY.md) for how to report findings.
