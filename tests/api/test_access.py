"""Tests that nobody gets past the password, and that it never crosses a network readable."""

import re

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocketDisconnect

from tablesleuth.api.access import COOKIE
from tablesleuth.config import Settings, settings
from tablesleuth.main import create_app
from tablesleuth.services import sign_in
from tablesleuth.services.sign_in import NoPasswordError, SignIn

PASSWORD = "a password that is long"
KEY = "a-key-that-is-long-enough"
WEBSOCKET = "ws://localhost/api/ws/tasks"
CLOUD = "tables.example.com"


@pytest.fixture
def make_client(monkeypatch):
    """Create the application anew, with these settings."""

    def make(password=PASSWORD, key=KEY, base_url="http://localhost"):
        monkeypatch.setattr(settings, "tablesleuth_password", SecretStr(password))
        monkeypatch.setattr(settings, "tablesleuth_api_key", SecretStr(key))
        monkeypatch.setattr(settings, "allowed_hosts", f"localhost,127.0.0.1,{CLOUD}")
        return TestClient(create_app(), base_url=base_url)

    return make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def clock(monkeypatch):
    """Let a test move the time."""

    class Clock:
        now = 1_800_000_000.0

        def time(self):
            return self.now

        monotonic = time

    clock = Clock()
    monkeypatch.setattr(sign_in, "time", clock)
    return clock


def _signs_in(client, password=PASSWORD, **more):
    return client.post("/api/session", json={"password": password}, **more)


def _is_open(client, **more):
    return client.get("/api/openapi.json", **more).status_code == 200


def _every_address(client):
    """Every method and path that the API has, and some that it doesn't."""
    for path, methods in client.app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), re.sub(r"{\w+}", "1", path)
    for path in ("/api/docs", "/api/openapi.json", "/api/nothing", "/docs", "/openapi.json", "/"):
        yield "GET", path


OPEN = {
    ("GET", "/api/health"),
    ("GET", "/api/session"),
    ("POST", "/api/session"),
    ("DELETE", "/api/session"),
}


@pytest.mark.parametrize("key", [KEY, ""], ids=["with a key set", "without one"])
def test_every_address_needs_signing_in(make_client, key):
    client = make_client(key=key)
    addresses = set(_every_address(client))
    assert len(addresses) > 40
    assert addresses >= OPEN
    for method, path in addresses - OPEN:
        for given, detail in (
            (None, "Sign in first"),
            ("", "Sign in first"),
            (KEY + "x", "The API key is wrong"),
        ):
            headers = {} if given is None else {"x-api-key": given}
            answer = client.request(method, path, headers=headers)
            assert (answer.status_code, answer.json()) == (401, {"detail": detail}), path


@pytest.mark.parametrize(
    "path",
    [
        "/api/health/",
        "/api//health",
        "/api/HEALTH",
        "/api/health/../tasks",
        "/api/health%2f..%2ftasks",
        "/api/health;/tasks",
        "/api/session/../tasks",
        "//api/session",
        "/api/session/x",
    ],
)
def test_odd_spellings_of_open_addresses_are_not_open(client, path):
    assert client.get(path).status_code == 401


def test_signing_in_and_out(client):
    assert client.get("/api/session").json() == {"signed_in": False}
    assert not _is_open(client)

    answer = _signs_in(client)
    assert (answer.status_code, answer.content) == (204, b"")
    assert client.get("/api/session").json() == {"signed_in": True}
    assert _is_open(client)

    answer = client.delete("/api/session")
    assert answer.status_code == 204
    assert client.get("/api/session").json() == {"signed_in": False}
    assert not _is_open(client)


def test_scripts_and_other_websites_can_not_use_the_cookie(client):
    cookie = _signs_in(client).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "max-age=2592000" in cookie
    assert "domain" not in cookie


@pytest.mark.parametrize("given", ["", "wrong", PASSWORD + " ", PASSWORD.upper(), "pässword"])
def test_a_wrong_password_is_refused_without_repeating_it(client, given):
    answer = _signs_in(client, given)
    assert (answer.status_code, answer.json()) == (401, {"detail": "This is not the password"})
    assert "set-cookie" not in answer.headers


@pytest.mark.parametrize("body", [{"password": ["secret"]}, {"password": "secret" * 200}, "secret"])
def test_an_answer_never_repeats_what_was_sent(client, body):
    answer = client.post("/api/session", json=body)
    assert answer.status_code == 422
    assert "secret" not in answer.text


def test_the_password_is_not_in_the_log(client, caplog):
    caplog.set_level("DEBUG")
    _signs_in(client)
    _signs_in(client, "something else that is secret")
    assert PASSWORD not in caplog.text
    assert "something else" not in caplog.text


def test_changed_cookies_are_refused(client):
    _signs_in(client)
    ends, _, signature = client.cookies[COOKIE].partition(".")
    changed = [
        f"{int(ends) + 1}.{signature}",
        f"{ends}.{signature[:-1]}",
        f"{ends}.{signature[:-1]}{'0' if signature[-1] != '0' else '1'}",
        f"{ends}.",
        ends,
        f".{signature}",
        ".",
        "",
        "x.y",
    ]
    client.cookies.clear()
    for value in changed:
        assert not _is_open(client, headers={"cookie": f"{COOKIE}={value}"}), value
    assert _is_open(client, headers={"cookie": f"{COOKIE}={ends}.{signature}"})


def test_a_cookie_ends_after_30_days(client, clock):
    _signs_in(client)
    cookie = {"cookie": f"{COOKIE}={client.cookies[COOKIE]}"}
    client.cookies.clear()
    clock.now += 30 * 86_400 - 1
    assert _is_open(client, headers=cookie)
    clock.now += 1
    assert not _is_open(client, headers=cookie)


def test_a_new_password_signs_everyone_out_and_a_restart_does_not(make_client):
    client = make_client()
    _signs_in(client)
    cookie = {"cookie": f"{COOKIE}={client.cookies[COOKIE]}"}
    assert _is_open(make_client(), headers=cookie)
    assert not _is_open(make_client(password=PASSWORD + "2"), headers=cookie)


def test_guessing_is_slowed_down(client, clock):
    signed_in = client.app
    _signs_in(client)
    guesser = TestClient(signed_in, base_url="http://localhost")
    for _ in range(10):
        assert _signs_in(guesser, "a wrong one").status_code == 401
    # Also the right one, or guessing could simply go on.
    assert _signs_in(guesser).status_code == 429
    assert _is_open(client), "whoever is signed in notices nothing"
    clock.now += 59
    assert _signs_in(guesser).status_code == 429
    clock.now += 1
    assert _signs_in(guesser).status_code == 204


def test_programs_can_use_the_key(client):
    assert _is_open(client, headers={"x-api-key": KEY})
    assert not _is_open(client, headers={"x-api-key": "\u00e9".encode("latin-1")})


@pytest.mark.parametrize("cookie", [{}, {"cookie": f"{COOKIE}=1.2"}], ids=["none", "wrong"])
def test_live_updates_need_signing_in(client, cookie):
    with (
        pytest.raises((WebSocketDisconnect, WebSocketDenialResponse)),
        client.websocket_connect(WEBSOCKET, headers=cookie),
    ):
        pass


def test_http_is_refused_on_a_network(make_client):
    client = make_client(base_url=f"http://{CLOUD}")
    for method, path in set(_every_address(client)) - {("GET", "/api/health")}:
        answer = client.request(method, path, headers={"x-api-key": KEY})
        assert answer.status_code == 403, path
        assert "HTTPS" in answer.json()["detail"]
    assert "set-cookie" not in _signs_in(client).headers
    with (
        pytest.raises((WebSocketDisconnect, WebSocketDenialResponse)),
        client.websocket_connect(f"ws://{CLOUD}/api/ws/tasks", headers={"x-api-key": KEY}),
    ):
        pass


@pytest.mark.parametrize("proxies", ["https", "https, http"])
def test_https_ends_at_the_load_balancer(make_client, proxies):
    client = make_client(base_url=f"http://{CLOUD}")
    headers = {"x-forwarded-proto": proxies}
    cookie = _signs_in(client, headers=headers).headers["set-cookie"]
    assert "; secure" in cookie.lower()
    # Sent by hand: the test client itself keeps to the rule that such a cookie needs HTTPS.
    headers["cookie"] = cookie.split(";")[0]
    assert _is_open(client, headers=headers)
    headers["x-forwarded-proto"] = "http"
    assert not _is_open(client, headers=headers)


def test_the_health_check_says_nothing_else(make_client, monkeypatch):
    async def healthy():
        return []

    monkeypatch.setattr("tablesleuth.api.routes.health.check_storage", healthy)
    for address in ("http://localhost", f"http://{CLOUD}"):
        answer = make_client(base_url=address).get("/api/health")
        assert (answer.status_code, answer.json()) == (200, {"ok": True})


def test_it_does_not_start_without_a_password(make_client):
    client = make_client(password="")
    with pytest.raises(NoPasswordError, match="TABLESLEUTH_PASSWORD"), client:
        pass


def test_without_a_password_nobody_gets_in(make_client):
    client = make_client(password="", key="")
    assert _signs_in(client, "").status_code == 401
    forged = SignIn("").new_pass()
    assert not _is_open(client, headers={"cookie": f"{COOKIE}={forged}"})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("tablesleuth_password", "hunter2hunt"),
        ("tablesleuth_api_key", "short"),
        ("tablesleuth_api_key", 'has"quotes;and spaces'),
        ("tablesleuth_api_key", "ends-in-a-new-line\n"),
    ],
)
def test_an_unusable_setting_is_refused_without_showing_it(name, value):
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **{name: value})
    assert value not in str(error.value)


def test_nothing_is_set_by_default(monkeypatch):
    for name in ("TABLESLEUTH_PASSWORD", "TABLESLEUTH_API_KEY"):
        monkeypatch.delenv(name)
    found = Settings(_env_file=None)
    assert found.tablesleuth_password.get_secret_value() == ""
    assert found.tablesleuth_api_key.get_secret_value() == ""
