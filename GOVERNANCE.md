# Governance

iphone-mcp is an independent open-source project. This page says who decides what, how fast you can expect
an answer, and how you – or your company – can become a maintainer.

## Roles

| Role | Who | Can | Responsibilities |
|---|---|---|---|
| **Lead maintainer** | Damien Frigewski ([@DamienDrash](https://github.com/DamienDrash)) | Merge, release, manage the repository, PyPI and the MCP Registry entry, handle security reports | Answer within the [response times](#response-times); handle vulnerability reports as described in [SECURITY.md](SECURITY.md); cut releases and keep the CHANGELOG; keep dependencies and CI healthy; keep the documentation in line with the current release; onboard new maintainers |
| **Deputy maintainer** | [@FuerstDataSolution](https://github.com/FuerstDataSolution) | Write access to the repository (triage, merge pull requests with green checks, push release tags, which publish to PyPI through Trusted Publishing); designated GitHub successor of the lead maintainer's account | Keep the project running when the lead maintainer is unavailable: answer security reports and issues within the response times, merge fixes and cut releases (see [Continuity](#continuity)) |
| **Maintainers** | none yet – [apply](#becoming-a-maintainer) | Review and merge pull requests, triage issues, help with releases | Review pull requests against [CONTRIBUTING.md](CONTRIBUTING.md) (tests, style, safety rules, public interface); triage and label issues; follow the Code of Conduct and enforce it in the spaces they moderate |
| **Contributors** | everyone who opens an issue, a pull request or a compatibility report | Propose changes; every merged contribution is credited in the changelog | Follow [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md); add tests for new behaviour; report vulnerabilities privately |

Everyone with write access to the repository or PyPI must use two-factor authentication.

## How decisions are made

- Day-to-day changes are decided in the pull request: a change is merged when the checks are green and a
  maintainer has reviewed it (while there is only one maintainer, that is the lead maintainer). Branch
  protection makes a pull request with green checks the only way onto `main` – for the lead maintainer too.
- Larger changes (new tools, changes to the public interface, new dependencies) start as an issue so they
  can be discussed before anyone writes code.
- The public interface follows [Semantic Versioning](README.md#-versioning): tools and parameters are only
  removed or renamed in a new major version, after being marked deprecated for at least one minor release.
- Safety comes first: changes that let the agent type passwords, passcodes or payment data, or that weaken
  authentication, are not accepted.
- While there is one maintainer, the lead maintainer decides when there is no agreement. With three or more
  maintainers, open disagreements are settled by a simple majority of maintainers.

## Response times

These are targets for a volunteer-run project, not a paid service-level agreement:

| What | First answer within |
|---|---|
| Security report ([private form](https://github.com/DamienDrash/iphone-mcp/security/advisories/new)) | 3 working days |
| Bug report or pull request | 7 days |
| Feature request or question | 14 days |

Confirmed security problems are fixed in a new release as fast as possible and published as a GitHub
security advisory. Only the latest 1.x release gets fixes (see [SECURITY.md](SECURITY.md)).

## Becoming a maintainer

More maintainers make the project more reliable for everyone who depends on it. If you use iphone-mcp and
want to help keep it healthy, you are welcome – as a person or **on behalf of a company**. Companies that
rely on iphone-mcp are explicitly invited to send someone; it is the best way to make sure it keeps working
for you.

What we look for:

- a few merged pull requests or helpful reviews, compatibility reports or issue triage;
- care for the safety rules and the public interface described above;
- two-factor authentication on your GitHub account.

How to apply: open an issue titled **“Maintainer application”** (or, if you prefer, use the
[private form](https://github.com/DamienDrash/iphone-mcp/security/advisories/new) with that title) and
describe what you have done so far, what you would like to look after, and – if you apply for a company –
which one. New maintainers start with triage and review rights; merge and release rights follow after a few
months of working together.

## Continuity

- Releases are built and published by GitHub Actions with PyPI Trusted Publishing, so they do not depend on
  anyone's laptop or personal tokens.
- Nobody is a single point of failure for day-to-day work: the deputy maintainer has write access to the
  repository, so issues, pull requests and releases continue without the lead maintainer (releases need no
  personal PyPI rights: the release workflow publishes through Trusted Publishing). A release is cut by pushing a `v*` tag on `main`; the release workflow does the rest.
- If the lead maintainer does not respond for 7 days to an urgent matter (a security report, a broken
  release), the deputy maintainer takes over the lead maintainer's tasks until they are back.
- If the lead maintainer is unreachable for 90 days, the deputy maintainer and any other maintainers may ask
  GitHub and PyPI to transfer the remaining administrative rights to them, pointing to this page. The deputy
  maintainer is also the designated successor of the lead maintainer's GitHub account.
- Should the project ever be discontinued, it will be announced in the README and the repository archived,
  so nobody depends on it unknowingly. The licence lets anyone continue it as a fork.

## Changes to this document

Changes to governance are made by pull request and stay open for at least 7 days before they are merged.
