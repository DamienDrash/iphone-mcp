# SPDX-FileCopyrightText: 2026 Damien Frigewski and iphone-mcp contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional auto-unlock: stored in the OS credential store, one attempt, never in results."""

import sys
import types

import httpx
import pytest

from iphone_mcp import autounlock, cli, policy, server
from tests.test_tools import SID, FakeWDA, run


class Store:
    priority = 5

    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}

    def get_password(self, service, account):
        return self.data.get((service, account))

    def set_password(self, service, account, value):
        self.data[(service, account)] = value

    def delete_password(self, service, account):
        del self.data[(service, account)]


@pytest.fixture
def store(monkeypatch):
    backend = Store()
    mod = types.ModuleType("keyring")
    mod.get_keyring = lambda: backend
    mod.get_password = backend.get_password
    mod.set_password = backend.set_password
    mod.delete_password = backend.delete_password
    errors = types.ModuleType("keyring.errors")
    errors.NoKeyringError = type("NoKeyringError", (Exception,), {})
    monkeypatch.setitem(sys.modules, "keyring", mod)
    monkeypatch.setitem(sys.modules, "keyring.errors", errors)
    return backend


def test_off_without_the_keyring_package(monkeypatch):
    monkeypatch.setitem(sys.modules, "keyring", None)
    assert autounlock.passcode("U1") is None
    with pytest.raises(autounlock.AutoUnlockError, match="pip install"):
        autounlock.store("U1", "123456")


def test_store_and_clear(store):
    autounlock.store("U1", " 123456 ")
    assert autounlock.passcode("U1") == "123456" and autounlock.enabled("U1")
    assert not autounlock.enabled("U2")
    assert autounlock.clear("U1") and not autounlock.clear("U1")
    with pytest.raises(autounlock.AutoUnlockError):
        autounlock.store("U1", "")


def test_refuses_an_insecure_store(store, monkeypatch):
    class PlaintextKeyring(Store):
        pass

    sys.modules["keyring"].get_keyring = lambda: PlaintextKeyring()
    with pytest.raises(autounlock.AutoUnlockError, match="No secure credential store"):
        autounlock.store("U1", "1234")


class LockScreen(FakeWDA):
    """Locked until the right digits were tapped on the keypad."""

    def __init__(self, code: str) -> None:
        super().__init__()
        self.code, self.typed, self.locked = code, "", True
        self.keys = {f"k{d}": d for d in "0123456789"}

    def handler(self, request: httpx.Request) -> httpx.Response:
        s = f"/session/{SID}"
        path = request.url.path
        if path == f"{s}/elements":
            import json

            value = json.loads(request.content)["value"]
            return self._v([{"ELEMENT": f"k{value}"}])
        if path.startswith(f"{s}/element/k") and path.endswith("/rect"):
            d = int(path.split("/")[4][1:])
            return self._v({"x": 40 * d, "y": 500, "width": 30, "height": 30})
        if path == f"{s}/wda/unlock":
            self.calls.append(("POST", path, None))
            return httpx.Response(
                500,
                json={
                    "value": {
                        "error": "unknown error",
                        "message": "Timed out while waiting until the screen gets unlocked",
                    }
                },
            )
        if path == f"{s}/actions":
            import json

            x = json.loads(request.content)["actions"][0]["actions"][0]["x"]
            self.typed += str(int((x - 15) // 40))
            if self.typed == self.code:
                self.locked = False
        return super().handler(request)


@pytest.fixture
def lockscreen(monkeypatch):
    fake = LockScreen("2580")
    client = server.WDAClient("http://wda")
    client._http = httpx.AsyncClient(base_url="http://wda", transport=httpx.MockTransport(fake.handler))

    async def get():
        return client

    async def no_wait(_):
        return None

    monkeypatch.setattr(server.conn, "get", get)
    monkeypatch.setattr(server.conn, "udid", "U1")
    monkeypatch.setattr(server.asyncio, "sleep", no_wait)
    return fake


def test_without_auto_unlock_the_user_must_unlock(lockscreen, store):
    assert "ask the user to unlock" in run(server.iphone_lock("unlock"))
    assert lockscreen.typed == ""


def test_auto_unlock_enters_the_stored_code(lockscreen, store):
    autounlock.store("U1", "2580")
    out = run(server.iphone_lock("unlock"))
    assert out == "Unlocked with the stored passcode (auto-unlock)."
    assert lockscreen.typed == "2580" and "2580" not in out


def test_wrong_code_switches_auto_unlock_off_after_one_try(lockscreen, store):
    autounlock.store("U1", "1111")
    out = run(server.iphone_lock("unlock"))
    assert "switched off" in out and "1111" not in out
    assert not autounlock.enabled("U1")
    assert "ask the user to unlock" in run(server.iphone_lock("unlock"))
    assert lockscreen.typed == "1111"  # no second attempt


def test_policy_and_remote_mode_block_auto_unlock(lockscreen, store, monkeypatch, tmp_path):
    autounlock.store("U1", "2580")
    monkeypatch.setattr(server, "POLICY", policy.parse({"auto_unlock": False}, tmp_path / "p.toml"))
    assert "ask the user" in run(server.iphone_lock("unlock"))
    monkeypatch.setattr(server, "POLICY", None)
    monkeypatch.setattr(server, "REMOTE", True)
    monkeypatch.delenv("IPHONE_MCP_AUTO_UNLOCK_REMOTE", raising=False)
    assert "ask the user" in run(server.iphone_lock("unlock"))
    monkeypatch.setenv("IPHONE_MCP_AUTO_UNLOCK_REMOTE", "1")
    assert run(server.iphone_lock("unlock")).startswith("Unlocked with the stored passcode")


def test_policy_rejects_a_non_boolean_auto_unlock(tmp_path):
    with pytest.raises(policy.PolicyError):
        policy.parse({"auto_unlock": "no"}, tmp_path / "p.toml")
    assert "auto-unlock off" in policy.parse({"auto_unlock": False}, tmp_path / "p.toml").summary()


def test_cli_status_off_and_non_interactive_on(store, capsys, monkeypatch):
    autounlock.store("U1", "2580")
    assert cli.main(["auto-unlock", "status", "--udid", "U1"]) == 0
    assert "Auto-unlock for U1: on" in capsys.readouterr().out
    assert cli.main(["auto-unlock", "off", "--udid", "U1"]) == 0
    assert "deleted" in capsys.readouterr().out and not autounlock.enabled("U1")
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    assert cli.main(["auto-unlock", "on", "--udid", "U1"]) == 2


def test_cli_on_needs_yes_and_two_matching_entries(store, monkeypatch, capsys):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert cli.main(["auto-unlock", "on", "--udid", "U1"]) == 1
    monkeypatch.setattr("builtins.input", lambda _: "yes")
    entries = iter(["2580", "2581"])
    monkeypatch.setattr("getpass.getpass", lambda _: next(entries))
    assert cli.main(["auto-unlock", "on", "--udid", "U1"]) == 1 and not autounlock.enabled("U1")
    monkeypatch.setattr("getpass.getpass", lambda _: "2580")
    assert cli.main(["auto-unlock", "on", "--udid", "U1"]) == 0
    assert autounlock.passcode("U1") == "2580"
    assert "2580" not in capsys.readouterr().out
