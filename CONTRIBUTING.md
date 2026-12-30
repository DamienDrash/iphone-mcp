# Contributing

Thanks for helping! Bug reports, device/iOS compatibility notes and pull requests are all welcome.
Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
You can also support the project financially through [GitHub Sponsors](https://github.com/sponsors/DamienDrash).

## Development setup

```bash
git clone https://github.com/DamienDrash/iphone-mcp.git
cd iphone-mcp
uv sync
uv run pytest
uv run mypy
uv run ruff check . && uv run ruff format --check .
```

Try your changes against a real device with `uv run iphone-mcp doctor` and `uv run iphone-mcp start`,
or drive the server from any MCP client with `uv --directory /path/to/iphone-mcp run iphone-mcp`.

## Website

The website at <https://damiendrash.github.io/iphone-mcp/> is built from this repository: the landing page
is `site/pages/index.html`, the documentation pages are made from `README.md`, `docs/*.md`, `CHANGELOG.md`
and `SKILL.md`. So a change to the README or the docs is a change to the website. Build and look at it with:

```bash
uv run site/build.py                                   # writes site/_build, needs nothing but uv
mkdir -p /tmp/site && ln -sfn "$PWD/site/_build" /tmp/site/iphone-mcp
python3 -m http.server 8000 --directory /tmp/site      # http://localhost:8000/iphone-mcp/
```

The landing page is a scroll-driven film: its text is the plain HTML of `site/pages/index.html`, its look is
`site/static/landing.css` on top of `site/static/site.css`, and its script is `site/static/landing.js`, a bundle of
`site/src/landing/*.js`. After changing the script source run `site/dev/build-js.sh` (needs Node.js) and commit the
bundle with it; the site build itself still needs nothing but uv. How the film frames in `site/media/film`, the
other pictures and the social picture are made is written down in `site/dev/README.md`. The typeface is Recursive
(SIL OFL 1.1, `site/static/fonts`, licence text also in `LICENSES/`).

The build stops with a message when a README section or a docs file has no page yet, when a link or anchor
leads nowhere, or when a command on the landing page is no longer in the README; which section goes on which
page is the list `GROUPS` in `site/build.py`. The pull request check *Pages* runs the same build, and a push to
`main` publishes it. The website is not part of the Python package.

## Coding style

- Python follows [PEP 8](https://peps.python.org/pep-0008/) as implemented by the
  [ruff formatter](https://docs.astral.sh/ruff/formatter/) (line length 120) and the ruff lint rules
  `E`, `F`, `I`, `B`, `UP` (pycodestyle, Pyflakes, import order, bugbear, modern syntax).
- Public functions have type hints; [mypy](https://mypy-lang.org) checks the package
  (`check_untyped_defs`, see `pyproject.toml`). Docstrings follow [PEP 257](https://peps.python.org/pep-0257/).
- CI enforces all of this on every pull request: `ruff check`, `ruff format --check` and `mypy` must pass.
- User-facing text (tool descriptions, CLI output, docs) is short, plain English that says what happens.

## Guidelines

- New functionality needs automated tests in `tests/`, and bug fixes should come with a test that would have
  caught the bug. Pull requests without tests for new behaviour are not merged. CI fails if coverage of
  statements and branches drops below 90 % (`uv run pytest --cov=iphone_mcp` shows it locally).
- The tool interface is pinned in `tests/api_contract.json`. If you change a tool on purpose, regenerate it with
  `uv run python -m tests.contract > tests/api_contract.json` and describe the change in `CHANGELOG.md`.
- Run `uv run iphone-mcp selftest` against a real iPhone before sending changes to tools or the connection.

- Keep tools small and predictable; return short, factual text the agent can act on.
- Never add anything that types passwords, passcodes or payment data on the user's behalf.
- Device-specific behaviour (iOS version, locale) belongs behind identifiers, not on-screen text.
- When you report a bug, include the output of `uv run iphone-mcp doctor` and the end of
  `~/Library/Logs/iphone-mcp/wda-<udid>.log` (remove anything personal first).

## Where to start

- Issues labelled [`good first issue`](https://github.com/DamienDrash/iphone-mcp/labels/good%20first%20issue)
  are small, self-contained and do not need an iPhone unless they say so.
- **Compatibility reports are just as valuable as code.** iphone-mcp is only tested on the maintainer's own
  iPhone. If you run it on Windows, on iOS 17/18 or over Wi-Fi without a Mac, run `iphone-mcp selftest` and
  share the result with the *Compatibility report* issue form.

## Pull request flow

1. For anything bigger than a small fix, open an issue first so we can agree on the approach.
2. Fork the repository and create a branch from `main`.
3. Make the change with tests. Unit tests run against a simulated WebDriverAgent (`tests/test_tools.py`),
   so most changes can be tested without a device.
4. Run all checks locally (see *Development setup*) and add an entry under *Unreleased* in `CHANGELOG.md`
   for anything users will notice.
5. Open the pull request and fill in the template, including whether you tested on a real iPhone.
   CI runs the same checks on Linux and Windows with Python 3.11–3.13, and on macOS with Python 3.13
   (all three on `main`). macOS jobs that GitHub cannot give a runner are re-run automatically.
6. The maintainer reviews, may ask for changes, and squash-merges. Releases are cut separately.
   New source files start with the two SPDX header lines used in the existing files (CI checks this).

## Code review

Every change reaches `main` through a pull request. Branch protection requires the CI checks (tests on
macOS, Linux and Windows, CodeQL, licensing, workflow audit) to pass; nobody can push to `main` directly.

**Who reviews.** A maintainer other than the author reviews each pull request whenever one is available.
Changes by the lead maintainer are reviewed by the deputy maintainer or another maintainer before the next
release. A change that has to go out without a second reviewer (for example an urgent security fix) is
marked as such in the pull request and reviewed afterwards.

**What the reviewer checks:**

1. **Purpose** – the change is wanted (an issue or a clear description) and fits the
   [roadmap](docs/roadmap.md) and the safety rules (nothing types passwords, passcodes or payment data).
2. **Correctness** – it does what it says, including error cases; the reviewer reads the code, not only the
   description.
3. **Tests** – new behaviour has tests, bug fixes have a regression test, coverage stays at or above 90 %.
4. **Security** – input from outside is validated, no secrets in code or logs, no new network route or file
   permission that weakens [docs/security-assurance.md](docs/security-assurance.md); new dependencies are
   justified, maintained and licence-compatible ([docs/LICENSING.md](docs/LICENSING.md)).
5. **Public interface** – tools, parameters, CLI commands and environment variables stay compatible within
   1.x; intentional changes update `tests/api_contract.json` and the CHANGELOG.
6. **Documentation** – README, docs and CHANGELOG match the new behaviour.

**When it is accepted.** All CI checks are green, the reviewer approves on GitHub (or, for the exception
above, the pull request says why there was no review), and open review comments are resolved. Maintainers
merge with *squash*, so each pull request becomes one commit on `main`.

## Becoming a maintainer

Help with reviews, triage and releases is very welcome – from individuals and from companies that use
iphone-mcp. How it works and what to expect: [GOVERNANCE.md](GOVERNANCE.md#becoming-a-maintainer).

## Security

Never open a public issue for a vulnerability. Use the
[private reporting form](https://github.com/DamienDrash/iphone-mcp/security/advisories/new) – see [SECURITY.md](SECURITY.md).

