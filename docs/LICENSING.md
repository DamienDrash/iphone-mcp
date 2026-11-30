# Licensing

iphone-mcp is licensed under the **GNU General Public License, version 3 or later** (SPDX:
`GPL-3.0-or-later`). The full text is in [LICENSE](../LICENSE). Every source file names its licence and
copyright holder in a machine-readable [SPDX](https://spdx.dev) header, and the repository follows the
[REUSE specification](https://reuse.software), so licence scanners (FOSSA, Black Duck, Snyk, ORT, ScanCode)
read it without guessing.

> This page explains how the GPL is commonly understood, so you can judge quickly whether it matters for you.
> It is not legal advice. For decisions that matter, ask your legal team; the authoritative explanations are
> the [GPL FAQ by the Free Software Foundation](https://www.gnu.org/licenses/gpl-faq.html).

## Why the GPL

iphone-mcp builds on [pymobiledevice3](https://github.com/doronz88/pymobiledevice3), which is licensed
GPL-3.0-or-later. A program that imports it as a Python library forms one combined work with it, so
iphone-mcp has to be GPL-compatible – and is GPL itself. This cannot be changed without replacing
pymobiledevice3.

## Common questions

**Can my company use iphone-mcp internally – in development, QA or CI?**
Yes, without any obligation. The GPL places no conditions on running a program, and using it inside one
organisation (including by employees and contractors working for it) is not distribution
([GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html#GPLRequireSourcePostedPublic)).

**Does using iphone-mcp make my app, my tests or my AI agent GPL?**
No. Your app runs on the iPhone and is only operated through the screen, like a person would. Your agent or
MCP client is a separate program that talks to iphone-mcp over the MCP protocol (stdio or HTTP). The FSF
treats programs that communicate through pipes, sockets or command lines as separate programs, not one
combined work ([GPL FAQ: aggregate vs. combined work](https://www.gnu.org/licenses/gpl-faq.html#MereAggregation)).
Test scripts and prompts that call iphone-mcp's tools are yours.

**Can we offer iphone-mcp as a hosted service (for example a device farm)?**
Yes. The GPL (unlike the AGPL) has no obligations for software that users only reach over a network.

**Can we change iphone-mcp?**
Yes. As long as you only use the changed version inside your organisation, you owe nobody anything. We would
of course be glad if you contributed the change back.

**When do obligations start?**
When you **distribute** iphone-mcp – modified or not – to someone outside your organisation, for example in
an installer, a container image you hand to customers, or a product you sell. Then you must pass on the same
freedoms: provide the licence text and the complete corresponding source code of what you distributed,
under GPL-3.0-or-later, and keep the copyright notices
([GPL section 4–6](https://www.gnu.org/licenses/gpl-3.0.html#section4)).

**Can we bundle iphone-mcp with our proprietary product?**
You can ship them side by side as separate programs (an "aggregate"), with iphone-mcp under the GPL and your
product under your licence. Importing iphone-mcp's Python code into your proprietary program is different:
that combined program would have to be GPL as a whole when distributed.

**Is there a commercial licence?**
No. Because of pymobiledevice3, iphone-mcp cannot be relicensed.

## Third-party components

Installed with iphone-mcp from PyPI (direct dependencies, each under its own licence):

| Component | Licence |
|---|---|
| [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) | GPL-3.0-or-later |
| [mcp](https://github.com/modelcontextprotocol/python-sdk) (MCP Python SDK) | MIT |
| [httpx](https://github.com/encode/httpx) | BSD-3-Clause |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU |
| [pydantic](https://github.com/pydantic/pydantic) | MIT |
| [PyJWT](https://github.com/jpadilla/pyjwt) | MIT |

Not distributed with iphone-mcp, but downloaded and built or installed on your own machine by
`iphone-mcp setup`:

| Component | Licence |
|---|---|
| [WebDriverAgent](https://github.com/appium/WebDriverAgent) (© Meta Platforms and Appium contributors) | BSD-3-Clause |

A full list of all transitive dependencies and their licences can be produced with your usual tools, for
example `uvx pip-licenses` in an environment where iphone-mcp is installed.

## Trademarks

iphone-mcp is not affiliated with Apple. iPhone, iOS and Xcode are trademarks of Apple Inc.
