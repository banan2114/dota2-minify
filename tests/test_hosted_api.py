"""The HTTP bridge only answers its own page, whatever else is open in the browser."""

import http.client
import json

import pytest

from ui.app import MAX_REQUEST_BYTES, _start_local_server, _stop_local_server


class _Api:
    """The tiny slice of the real API the bridge needs to be exercised."""

    def ping(self):
        return "pong"

    def _private(self):
        return "should never be reachable"


@pytest.fixture
def bridge(tmp_path):
    server = _start_local_server(str(tmp_path), _Api())
    try:
        yield server.server_port
    finally:
        _stop_local_server(server)


def post(port, body, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        payload = json.dumps(body).encode("utf-8")
        merged = {"Content-Type": "application/json", **(headers or {})}
        connection.request("POST", "/api", body=payload, headers=merged)
        response = connection.getresponse()
        return response.status, response.read().decode("utf-8")
    finally:
        connection.close()


def test_our_own_page_can_call_the_api(bridge):
    status, body = post(bridge, {"method": "ping"}, {"Origin": f"http://127.0.0.1:{bridge}"})

    assert status == 200
    assert json.loads(body)["result"] == "pong"


def test_a_request_without_an_origin_is_allowed(bridge):
    """Not a browser; the cross-site attack this guards against cannot happen."""
    status, body = post(bridge, {"method": "ping"})

    assert status == 200
    assert json.loads(body)["result"] == "pong"


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site", "Origin": "http://localhost:1"},
    ],
)
def test_another_page_is_refused(bridge, headers):
    status, _ = post(bridge, {"method": "ping"}, headers)

    assert status == 403


def test_private_methods_stay_private(bridge):
    status, body = post(bridge, {"method": "_private"}, {"Origin": f"http://127.0.0.1:{bridge}"})

    assert status == 500
    assert "Invalid API method" in json.loads(body)["error"]


def test_an_oversized_body_is_refused_before_it_is_read(bridge):
    # The body stays tiny on purpose: the refusal comes from the declared length, and
    # sending a megabyte only to be hung up on is how this test used to flake on Windows.
    connection = http.client.HTTPConnection("127.0.0.1", bridge, timeout=5)
    try:
        connection.request(
            "POST",
            "/api",
            body=b"{}",
            headers={"Content-Length": str(MAX_REQUEST_BYTES + 1)},
        )
        response = connection.getresponse()
        assert response.status == 413
    finally:
        connection.close()
