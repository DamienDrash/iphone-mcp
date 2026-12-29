# Roadmap

What iphone-mcp intends to do – and not do – over the next year (December 2026 to December 2027). It is a
plan, not a promise: priorities can change with feedback, and items move faster when someone helps. Ideas
and offers to help are welcome as [issues](https://github.com/DamienDrash/iphone-mcp/issues).

## Planned

**Reliability and compatibility**

- Test with several real iPhones at the same time (one server per iPhone, `IPHONE_MCP_UDID`) and fix what
  shows up.
- Confirm iOS 17 and 18, Linux and Windows hosts, and Wi-Fi without a Mac (RemotePairing) through
  compatibility reports, and document the results in the README's *Tested on* table.
- Follow new iOS, Xcode, WebDriverAgent and MCP SDK releases; raise dependency upper bounds after testing.

**Live mirror** (`iphone-mcp mirror`)

- Approve a step in the mirror before the agent carries it out, for example sending a message.
- Collect experience with other iPhones, iOS versions, browsers, and Linux and Windows hosts.

**Teams and companies**

- Test company sign-in (OAuth) against real Microsoft Entra ID and Okta tenants and document provider-specific
  steps.
- Collect experience with MDM-managed iPhones and extend [enterprise.md](enterprise.md).

**Project health**

- Reach the OpenSSF Best Practices *gold* level (*silver* reached in December 2026) – this needs a second
  reviewer for changes and contributors from outside the maintainer's circle – and keep the Scorecard checks
  green.
- Keep automated test coverage at 90 % or more of statements and branches (CI enforces it; 93 % in December
  2026).
- Grow from one to several maintainers, including people from companies that use iphone-mcp
  ([GOVERNANCE.md](../GOVERNANCE.md#becoming-a-maintainer)).

## Not planned

These are deliberate decisions, mostly for safety:

- **Typing passwords or payment data.** A person does that. The only passcode iphone-mcp ever enters is the
  iPhone's own, and only with the opt-in auto-unlock meant for test devices.
- **Bypassing iOS security**: no jailbreak, no private entitlements, no disabling of iOS protections.
- **Telemetry or any data sent to the maintainer** or third parties.
- **A hosted service run by the project.** iphone-mcp runs on your own computer next to your own iPhone.
- **Breaking the public interface in 1.x.** Tools and parameters are only removed in a new major version
  (see [Versioning](../README.md#-versioning)).
