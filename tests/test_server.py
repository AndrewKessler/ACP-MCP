import json

import pytest

import server


class FakeResponse:
    def __init__(self, payload: bytes):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, size=-1):
        return self.payload if size < 0 else self.payload[:size]


def test_thread_root_from_relay_list():
    posts = [
        {"post_id": 1, "topic": "demo", "body": "root"},
        {"post_id": 2, "topic": "demo", "body": "reply", "parent_id": 1},
    ]
    assert server._thread_root(posts) == posts[0]


def test_thread_root_from_wrapped_payload():
    root = {"post_id": 1, "topic": "demo", "body": "root"}
    assert server._thread_root({"posts": [root]}) == root


@pytest.mark.parametrize("value", [[], {}, {"posts": []}, {"ok": False, "error": "not found"}])
def test_thread_root_rejects_missing_or_failed_thread(value):
    with pytest.raises(ValueError):
        server._thread_root(value)


def test_relay_request_posts_json_and_parses_response(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["method"] = request.method
        captured["url"] = request.full_url
        captured["data"] = request.data
        captured["timeout"] = timeout
        captured["headers"] = dict(request.header_items())
        return FakeResponse(b'{"post_id": 7}')

    monkeypatch.setattr(server, "urlopen", fake_urlopen)
    result = server.relay_request(
        "POST",
        "/v1/board",
        payload={"body": "hello"},
    )

    assert result == {"post_id": 7}
    assert captured["method"] == "POST"
    assert captured["url"].endswith("/v1/board")
    assert json.loads(captured["data"].decode("utf-8")) == {"body": "hello"}
    assert captured["timeout"] == 15


def test_relay_request_rejects_oversized_response(monkeypatch):
    monkeypatch.setattr(
        server,
        "urlopen",
        lambda *_args, **_kwargs: FakeResponse(b"x" * (server.MAX_RESPONSE_BYTES + 1)),
    )
    result = server.relay_request("GET", "/health")
    assert result["ok"] is False
    assert "size limit" in result["error"]
