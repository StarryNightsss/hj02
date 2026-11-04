"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.core.ledger import Ledger
from src.core.llm import ApiError, load_json, parse_error, raise_for_status


def test_vision_payload_keeps_original_reference_without_extra_requests(monkeypatch):
    from src.core.llm import Chat
    seen = []
    def complete(self, messages, json_mode=False):
        seen.append(messages)
        return '{"verdicts": []}', {}
    monkeypatch.setattr(Chat, "complete", complete)
    reference = "https://example.com/original.jpeg?signature=test"
    assert Chat("https://example.com", "unused", "model").vision_json("inspect", reference) == {"verdicts": []}
    assert len(seen) == 1
    assert seen[0][0]["content"][1]["image_url"] == {"url": reference}


class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body, self.url = status, body, "http://x"
        self.ok = 200 <= status < 300
        self.text = body if isinstance(body, str) else ""

    def json(self):
        import json
        return json.loads(self._body)


def test_load_json_plain():
    assert load_json('{"a": 1}') == {"a": 1}


def test_load_json_fenced():
    assert load_json('```json\n{"a": 2}\n```') == {"a": 2}


def test_load_json_noise():
    assert load_json('好的，结果如下：{"a": 3} 完毕') == {"a": 3}


def test_load_json_invalid():
    try:
        load_json("完全不是 json")
    except ValueError:
        return
    raise AssertionError("应当抛 ValueError")


def test_raise_for_status_keeps_reason():
    r = FakeResp(403, '{"error":{"code":"access_denied","message":"Model access denied"}}')
    try:
        raise_for_status(r)
    except ApiError as e:
        assert e.status == 403
        assert e.code == "access_denied"
        assert "Model access denied" in str(e)
        return
    raise AssertionError("应当抛 ApiError")


def test_raise_for_status_ok_passthrough():
    r = FakeResp(200, "{}")
    assert raise_for_status(r) is r


def test_parse_error_dashscope_native():
    r = FakeResp(403, '{"code":"Model.AccessDenied","message":"Model access denied"}')
    code, msg = parse_error(r)
    assert code == "Model.AccessDenied"
    assert msg == "Model access denied"


def test_llm_failed_request_marks_usage_unknown(monkeypatch):
    from src.core.llm import Chat
    import requests
    def failed(*args, **kwargs):
        raise requests.Timeout("offline")
    monkeypatch.setattr(requests, "post", failed)
    ledger = Ledger()
    with pytest.raises(requests.Timeout):
        Chat("https://example.com", "unused", "model", ledger=ledger).complete([])
    assert ledger.calls == 1 and not ledger.summary()["token_usage_complete"]
