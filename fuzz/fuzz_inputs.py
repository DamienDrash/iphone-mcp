# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Coverage-guided fuzzing with Atheris (https://github.com/google/atheris) for the code that reads input
from outside: HTTP request bodies and headers in remote mode, policy files (TOML and JSON), token claims and
text the agent sends.

The property-based tests in tests/test_fuzz.py check the same code on every test run; this harness explores
it with coverage feedback and runs for a fixed time in CI (Linux, see .github/workflows/ci.yml):

    uv sync --group fuzz          # Linux x86_64, Python 3.12+
    uv run --no-sync python fuzz/fuzz_inputs.py -max_total_time=60

Any exception other than the documented ones is a finding and stops the run with a reproducer file.
"""

import json
import sys
import tomllib
from pathlib import Path

import atheris

with atheris.instrument_imports():
    from iphone_mcp import oauth, policy, remote, server

TOOLS = {
    "iphone_status",
    "iphone_screenshot",
    "iphone_ui_tree",
    "iphone_tap",
    "iphone_type",
    "iphone_open_url",
    "iphone_launch_app",
}
SOURCE = Path("policy.toml")


def check_request_body(data: bytes) -> None:
    names = remote.tool_calls(data)
    assert isinstance(names, list) and all(isinstance(n, str) for n in names)


def check_headers(fdp: atheris.FuzzedDataProvider) -> None:
    headers = [
        (fdp.ConsumeBytes(fdp.ConsumeIntInRange(0, 40)), fdp.ConsumeBytes(fdp.ConsumeIntInRange(0, 80)))
        for _ in range(fdp.ConsumeIntInRange(0, 6))
    ]
    assert isinstance(remote.client_address({"client": ("10.0.0.1", 1234), "headers": headers}), str)


def check_policy(doc: object) -> None:
    try:
        p = policy.parse(doc, SOURCE, TOOLS)
    except policy.PolicyError:
        return
    assert p.hidden_tools(TOOLS) <= TOOLS
    assert isinstance(p.summary(), str)


def check_policy_text(text: str, as_toml: bool) -> None:
    try:
        doc = tomllib.loads(text) if as_toml else json.loads(text)
    except (tomllib.TOMLDecodeError, ValueError, RecursionError):
        return
    check_policy(doc)


def check_claims(text: str) -> None:
    try:
        claims = json.loads(text)
    except (ValueError, RecursionError):
        return
    if not isinstance(claims, dict):
        return
    assert all(isinstance(s, str) for s in oauth.scopes_of(claims))
    assert isinstance(oauth.person(claims), str)


def check_escape(text: str) -> None:
    escaped = server.predicate_escape(text)
    i = 0
    while i < len(escaped):
        if escaped[i] == "\\":
            i += 2
            continue
        assert escaped[i] != "'", (text, escaped)
        i += 1


def test_one_input(data: bytes) -> None:
    fdp = atheris.FuzzedDataProvider(data)
    target = fdp.ConsumeIntInRange(0, 5)
    if target == 0:
        check_request_body(fdp.ConsumeBytes(fdp.remaining_bytes()))
    elif target == 1:
        check_headers(fdp)
    elif target == 2:
        check_policy_text(fdp.ConsumeUnicodeNoSurrogates(fdp.remaining_bytes()), as_toml=True)
    elif target == 3:
        check_policy_text(fdp.ConsumeUnicodeNoSurrogates(fdp.remaining_bytes()), as_toml=False)
    elif target == 4:
        check_claims(fdp.ConsumeUnicodeNoSurrogates(fdp.remaining_bytes()))
    else:
        check_escape(fdp.ConsumeUnicodeNoSurrogates(fdp.remaining_bytes()))


if __name__ == "__main__":
    atheris.Setup(sys.argv, test_one_input)
    atheris.Fuzz()
