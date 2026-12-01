# Security

iphone-mcp gives an AI agent control over a real phone. Please read the *Safety* section of the README.

- WebDriverAgent listens on port 8100 on the iPhone **without authentication** while it runs.
  Only run it on networks you trust and stop it when you are done (`iphone-mcp stop`).
  Never expose port 8100 to the internet; for remote use, use `iphone-mcp serve --http`, which requires a token.
- iphone-mcp never stores passwords or passcodes and never types them – except the iPhone passcode when the owner
  turns on the optional auto-unlock (`iphone-mcp auto-unlock on`); it is then kept in the OS credential store.
- Remote mode logs tool names (never arguments) to an audit log, blocks an address after 10 failed sign-ins
  per minute, and can use company sign-in (OAuth) instead of a shared token. An optional admin policy limits
  which apps and tools an agent may use. See [docs/enterprise.md](docs/enterprise.md).

## Supported versions

| Version | Security fixes |
|---|---|
| 1.x (latest release) | ✅ |
| 0.x | ❌ – please upgrade |

Upgrading within 1.x needs no changes: the tools, CLI commands and environment variables stay compatible
([Versioning](README.md#-versioning)). `uvx iphone-mcp` uses the latest release on its own; with a fixed
install, run `uv tool upgrade iphone-mcp` (or `pip install -U iphone-mcp`). Anything users notice is listed in
the [CHANGELOG](CHANGELOG.md).

What iphone-mcp does and does not protect against, and why: [docs/security-assurance.md](docs/security-assurance.md).

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/DamienDrash/iphone-mcp/security/advisories/new) instead.
Only the maintainer can see the report.

Helpful details: the affected version, how to reproduce it, and what an attacker could do (for example
control the phone, read the screen, or obtain the remote-mode token).

You will get a first answer within 3 working days (see [GOVERNANCE.md](GOVERNANCE.md#response-times)).

## How a report is handled

1. **Acknowledge** within 3 working days, in the private advisory.
2. **Assess** whether it is a vulnerability, which versions are affected and how severe it is (CVSS), and
   tell you the result. If it is not a vulnerability, we explain why and close the advisory.
3. **Fix** it in a private fork of the advisory, with a regression test. We aim to release a fix within
   30 days of confirmation, faster for critical issues, and keep you informed if it takes longer.
4. **Release** a new version, request a CVE through GitHub and publish the advisory together with the
   release. The CHANGELOG names the fixed vulnerability.
5. **Credit** you by name in the advisory and the CHANGELOG, unless you prefer to stay anonymous.

Please give us a chance to release the fix before you publish details; we will agree on a date with you.

## Security reviews

- [December 2026](docs/security-review-2026-12.md): full code and workflow review by the maintainer with an
  AI assistant (not independent). Nine findings, all fixed; residual risks are listed there.

## Verifying releases

Releases are built from `main` by GitHub Actions and published with PyPI Trusted Publishing – no personal
tokens or laptops are involved. Every file on PyPI carries a [Sigstore](https://www.sigstore.dev) attestation
that ties it to this repository and its release workflow; PyPI checks it and shows it on the file's page
("Provenance"). There is no long-lived signing key: Sigstore signs with a short-lived certificate issued to
the workflow's GitHub identity, and the signature is recorded in the public Rekor transparency log.

To verify a downloaded file yourself:

```bash
uvx pypi-attestations verify pypi --repository https://github.com/DamienDrash/iphone-mcp \
  pypi:iphone_mcp-<version>-py3-none-any.whl
```

GitHub releases (from 1.2.0 on) also attach `SHA256SUMS` and a signed SLSA build provenance; verify a file
with the [GitHub CLI](https://cli.github.com):

```bash
gh attestation verify iphone_mcp-<version>-py3-none-any.whl --repo DamienDrash/iphone-mcp
```

From 1.3.0 on, each GitHub release also attaches a **software bill of materials**
(`iphone-mcp-<version>.cdx.json`, CycloneDX 1.6): every runtime dependency installed from the lock file, with
version, licence, package URL and dependency graph – no development or test tools. It is signed and bound to
the wheel and sdist (from the release after 1.3.0 on – signing failed for 1.3.0, whose SBOM is attached
unsigned); check that the SBOM belongs to the file you downloaded with:

```bash
gh attestation verify iphone_mcp-<version>-py3-none-any.whl --repo DamienDrash/iphone-mcp \
  --predicate-type https://cyclonedx.org/bom
```
