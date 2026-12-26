# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Property-based fuzz tests (Hypothesis) for the code that reads input from outside: HTTP request bodies and
headers in remote mode, policy files, token claims and text the agent sends."""

import asyncio
import json
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as st

from iphone_mcp import oauth, policy, remote, server

JSON = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(),
    lambda inner: st.lists(inner, max_size=5) | st.dictionaries(st.text(max_size=10), inner, max_size=5),
    max_leaves=20,
)
TOOLS = {t.name for t in asyncio.run(server.mcp.list_tools())}


@given(st.binary(max_size=2048))
def test_tool_calls_never_crash_on_any_bytes(body):
    assert isinstance(remote.tool_calls(body), list)


@given(JSON)
def test_tool_calls_never_crash_on_any_json(data):
    names = remote.tool_calls(json.dumps(data).encode())
    assert all(isinstance(n, str) for n in names)


@given(st.lists(st.tuples(st.binary(max_size=30), st.binary(max_size=60)), max_size=6))
def test_client_address_handles_any_headers(headers):
    scope = {"client": ("10.0.0.1", 1234), "headers": headers}
    assert isinstance(remote.client_address(scope), str)


@given(JSON)
@settings(max_examples=200)
def test_policy_parse_only_raises_policy_error(data):
    try:
        p = policy.parse(data, Path("policy.toml"), TOOLS)
    except policy.PolicyError:
        return
    hidden = p.hidden_tools(TOOLS)
    assert hidden <= TOOLS


@given(st.text(st.characters(blacklist_categories=("Cs",)), max_size=300))
@settings(deadline=1000)  # writes a file per example; slow disks (Windows) exceed the default 200 ms
def test_policy_toml_text_only_raises_policy_error(tmp_path_factory, text):
    f = tmp_path_factory.mktemp("p") / "policy.toml"
    f.write_text(text, encoding="utf-8")  # the Windows default (cp1252) cannot encode every character
    try:
        policy.load(TOOLS, f)
    except policy.PolicyError:
        pass


@given(st.text(max_size=200), st.lists(st.text(min_size=1, max_size=20), max_size=4))
def test_url_check_is_a_prefix_check(url, prefixes):
    p = policy.Policy(source=Path("p"), allowed_urls=tuple(prefixes))
    target = policy._with_root_path(url.strip())
    allowed = not prefixes or any(target.startswith(x) for x in prefixes)
    try:
        p.check_url(url)
        assert allowed
    except policy.PolicyDenied:
        assert not allowed


@given(st.dictionaries(st.sampled_from(["scope", "scp", "sub", "email", "upn"]), JSON))
def test_claims_helpers_never_crash(claims):
    assert all(isinstance(s, str) for s in oauth.scopes_of(claims))
    assert isinstance(oauth.person(claims), str)


@given(st.text(max_size=100))
def test_predicate_escape_leaves_no_unescaped_quote(text):
    escaped = server.predicate_escape(text)
    i = 0
    while i < len(escaped):
        if escaped[i] == "\\":
            i += 2
            continue
        assert escaped[i] != "'"
        i += 1


@given(
    st.sampled_from(["up", "down", "left", "right"]),
    st.floats(min_value=0, max_value=5),
    st.tuples(st.integers(min_value=100, max_value=2000), st.integers(min_value=100, max_value=3000)),
)
def test_scroll_stays_on_screen(direction, amount, size):
    x1, y1, x2, y2 = server.scroll_vector(direction, amount, size)
    for x in (x1, x2):
        assert 0 <= x <= size[0]
    for y in (y1, y2):
        assert 0 <= y <= size[1]
