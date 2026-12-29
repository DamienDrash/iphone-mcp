# iphone-mcp compared with other ways to automate a real iPhone

All facts about other products were read on **3 December 2026** from the vendors' own pricing pages,
documentation and repositories, linked below. Prices are in US dollars as the pages showed them; taxes,
regional prices, discounts and enterprise deals differ. *No public price* means the vendor only quotes on
request. If something here is out of date or wrong, please
[open an issue](https://github.com/DamienDrash/iphone-mcp/issues) with a source.

## Cloud device farms and paid services

These rent you real iPhones in the vendor's data centre. They are built for test suites in CI, not for an AI
agent working on your own phone, but they are what teams usually pay for when they want automation on real
iOS hardware.

| | iphone-mcp | BrowserStack App Automate | TestMu AI (formerly LambdaTest) | AWS Device Farm | Firebase Test Lab | Kobiton | Sauce Labs Real Device Cloud |
|---|---|---|---|---|---|---|---|
| **Price** | **free** | $199/month billed yearly ($2,388/year) or $249 month to month | $199/month billed yearly ($2,388/year) | $0.17 per device-minute, or $250/month per unmetered device slot | $5 per physical device-hour (Blaze plan) | from $83/month for 500 minutes | no public price for automated testing |
| **Unit** | – | per parallel session | per parallel session | per minute or per slot | per hour, billed per minute | minutes per month | – |
| **Free tier or trial** | – | not shown for App Automate | 100 minutes once | 1,000 device-minutes once | small daily quota (documented for Android) | trial, limits not stated | trial, limits not stated |
| **Which iPhone** | **your own, with your apps and data** | shared cloud device, wiped after the session | shared cloud device | shared cloud device (private devices extra) | Google's devices | cloud, dedicated or on-premises | cloud or private devices |
| **Account** | **none** (a free Apple ID signs WebDriverAgent) | yes | yes | AWS account | Google account | yes | yes |
| **Device traffic (screenshots, taps)** | **only between your computer and your phone** | vendor's cloud | vendor's cloud | AWS | Google | vendor's cloud | vendor's cloud |
| **MCP server for AI agents** | **yes, it is one** | yes, needs an App Automate plan | yes | none from AWS | none found | listed on the website, plans not stated | yes; device tools need the paid Private Devices add-on |

What an hour a day costs, as an example: 22 working days × 60 minutes on AWS Device Farm is about
**$224 a month**; one parallel session on BrowserStack or TestMu AI is **$2,388 a year**.

Maestro Cloud ($250 per device per month) is not in the table: its cloud runs iOS tests on simulators only.

### Sources

- **BrowserStack:** [App Automate pricing](https://www.browserstack.com/pricing?product=app-automate) · [MCP server, App Automate tools](https://www.browserstack.com/docs/browserstack-mcp-server/tools/app-automate)
- **TestMu AI (LambdaTest):** [pricing](https://www.testmuai.com/pricing/) (lambdatest.com/pricing redirects there) · [MCP server](https://www.testmuai.com/mcp/)
- **AWS Device Farm:** [pricing](https://aws.amazon.com/device-farm/pricing/)
- **Firebase Test Lab:** [usage, quotas and pricing](https://firebase.google.com/docs/test-lab/usage-quotas-pricing) · [iOS](https://firebase.google.com/docs/test-lab/ios/get-started)
- **Kobiton:** [pricing](https://kobiton.com/pricing/)
- **Sauce Labs:** [pricing](https://saucelabs.com/pricing) (the self-service plan, $39/month billed yearly, excludes automated testing) · [Sauce MCP](https://docs.saucelabs.com/sauce-ai/sauce-mcp/)
- **Maestro:** [pricing](https://maestro.dev/pricing) · [supported platforms](https://docs.maestro.dev/get-started/supported-platform)

## Free and open-source tools

| | iphone-mcp | mobile-mcp | appium-mcp | Appium with the XCUITest driver |
|---|---|---|---|---|
| **Price** | free, GPL-3.0 | free, Apache-2.0 | free, Apache-2.0 | free |
| **Real iPhones** | yes, cable or Wi-Fi | yes, over USB | yes | yes |
| **MCP server** | yes | yes | yes | no (appium-mcp wraps it) |
| **Runs on** | macOS; Linux and Windows without Xcode | macOS with Xcode | macOS with Xcode 16+, Node.js and a JDK | macOS with Xcode |
| **Builds and signs WebDriverAgent for you** | yes (`iphone-mcp setup`) | setup described in its wiki | yes | no, by hand |

From version 1.6.0, iphone-mcp also has a [live mirror](../README.md#-live-mirror): you watch the agent on your
computer, pause it with one click and take over with mouse and keyboard (iOS 27).

<img src="../assets/mirror.png" alt="The live mirror while the agent works (green edge) and while it is paused (orange edge)" width="480">

### Sources

- [mobile-mcp](https://github.com/mobile-next/mobile-mcp) · [appium-mcp](https://github.com/appium/appium-mcp) · [Appium XCUITest driver, real device setup](https://appium.github.io/appium-xcuitest-driver/latest/getting-started/device-setup/)

## What the paid services offer and iphone-mcp does not

To be fair about the gaps:

| Feature | Who has it |
|---|---|
| Hundreds of iPhone and iPad models and iOS versions without buying them | BrowserStack, TestMu AI, AWS Device Farm, Firebase Test Lab, Kobiton, Sauce Labs |
| Many devices in parallel for large test suites in CI | all cloud farms above |
| Test reports, video recordings and dashboards | all cloud farms above |
| Support contracts, SSO and compliance attestations | BrowserStack, TestMu AI, Kobiton, Sauce Labs |
| Testing without an iPhone of your own | all cloud farms above |

iphone-mcp needs an iPhone you own and controls one per server (you can [switch between several](../README.md#-several-iphones)).
In return it works on the phone you actually use, with your apps, accounts and settings, and the connection to
the phone stays in your network.

What your AI agent sees is a separate question for all of these options: screenshots and the UI tree go to
the model your MCP client uses, under that provider's terms.
