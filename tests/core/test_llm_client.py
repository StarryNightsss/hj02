"""Functional regression tests; shared setup lives in tests.support."""

import pytest
from src.core.ledger import Ledger
from src.core.llm import ApiError, load_json, parse_error, raise_for_status


def test_deepseek_judge_preserves_other_roles(monkeypatch):
    from src.core.llm import build_chat
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-deepseek")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-ali")
    cfg = {"judge": {"provider": "deepseek", "model": "deepseek-v4-flash", "vision_output": "tool"},
           "director": {"provider": "dashscope", "model": "qwen3-vl-plus"}}
    chat = build_chat(cfg)
    assert chat.url == "https://api.deepseek.com/chat/completions"
    assert chat.key == "offline-deepseek" and chat.model == "deepseek-v4-flash"
    assert chat.vision_output == "tool" and chat.thinking == "enabled"
    assert build_chat(cfg, "director").model == "qwen3-vl-plus"
    monkeypatch.delenv("DEEPSEEK_API_KEY")
    with pytest.raises(RuntimeError, match="DEEPSEEK_API_KEY"):
        build_chat(cfg)


@pytest.mark.parametrize("content,finish,error", [
    ('{"verdicts":[{"constraint_id":"c1","observation":{}}]}', "stop", None),
    ("   ", "stop", "empty_response"),
    ('{"verdicts":[]}', "length", "incomplete_response"),
])
def test_deepseek_official_json_report_request(monkeypatch, content, finish, error):
    from src.core.llm import build_chat
    from src.core.report_repair import ReportError
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline")
    seen = []
    class Response:
        ok = True
        def json(self):
            return {"model": "deepseek-flash", "choices": [{"finish_reason": finish,
                "message": {"content": content}}], "usage": {"prompt_tokens": 12, "completion_tokens": 5}}
    def post(url, **kwargs):
        seen.append(kwargs["json"])
        return Response()
    monkeypatch.setattr("src.core.llm.requests.post", post)
    chat = build_chat({"judge": {"provider": "deepseek", "model": "deepseek-v4-flash",
                                "vision_output": "json", "max_tokens": 32768}})
    chat.ledger = Ledger()
    if error:
        with pytest.raises(ReportError) as exc:
            chat.vision_report_json("Return JSON", "https://example.com/image.png")
        assert exc.value.code == error
    else:
        assert chat.vision_report_json("Return JSON", "https://example.com/image.png")["verdicts"][0]["constraint_id"] == "c1"
    assert seen[0]["response_format"] == {"type": "json_object"}
    assert "tools" not in seen[0] and seen[0]["max_tokens"] == 32768
    assert chat.ledger.calls == 1 and chat.ledger.out_tokens == 5


def test_zhipu_judge_and_independent_roles(monkeypatch):
    from src.core.llm import build_chat
    monkeypatch.setenv("ZHIPU_API_KEY", "test-zhipu")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-ali")
    cfg = {"judge": {"provider": "zhipu", "model": "glm-4.6v-flash"},
           "director": {"provider": "dashscope", "model": "qwen3-vl-plus"},
           "parser": {"provider": "dashscope", "model": "parser-model"}}
    judge = build_chat(cfg)
    assert judge.url == "https://open.bigmodel.cn/api/paas/v4/chat/completions"
    assert judge.key == "test-zhipu" and judge.thinking == "disabled"
    director = build_chat(cfg, "director")
    assert director.model == "qwen3-vl-plus" and director.key == "test-ali"
    assert director.thinking is None
    assert build_chat(cfg, "parser").model == "parser-model"
    assert build_chat({"judge": cfg["judge"]}, "director").model == judge.model


def test_zhipu_missing_key_fails_before_request(monkeypatch):
    from src.core.llm import build_chat
    monkeypatch.delenv("ZHIPU_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ZHIPU_API_KEY"):
        build_chat({"judge": {"provider": "zhipu", "model": "glm-4.6v-flash"}})


@pytest.mark.parametrize("case", ["valid", "repair", "missing_call", "wrong_name", "bad_args", "length"])
def test_judge_function_output_channel(monkeypatch, case):
    import json
    from src.core.llm import Chat
    seen = []
    arguments = {"verdicts": [{"constraint_id": "c1", "observation": {}}]}
    calls = [{"type": "function", "function": {"name": "submit_judgment",
                                               "arguments": json.dumps(arguments)}}]
    if case == "missing_call":
        calls = []
    elif case == "wrong_name":
        calls[0]["function"]["name"] = "other"
    elif case == "bad_args":
        calls[0]["function"]["arguments"] = '{"verdicts": "not-an-array"}'
    elif case == "repair":
        arguments["verdicts"][0]["observation"] = {"note": "visible"}
        calls[0]["function"]["arguments"] = (
            '{"verdicts":[{"constraint_id":"c1","observation":{"note":"visible"}]}')
    class Response:
        ok = True
        def json(self):
            return {"model": "glm-5.4", "choices": [{"finish_reason": "length" if case == "length" else "tool_calls",
                "message": {"content": None, "tool_calls": calls}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 4}}
    def post(url, **kwargs):
        seen.append(kwargs["json"])
        return Response()
    monkeypatch.setattr("src.core.llm.requests.post", post)
    ledger = Ledger()
    chat = Chat("https://example.com", "unused", "glm-5.4", ledger=ledger, vision_output="tool")
    if case in {"missing_call", "wrong_name", "bad_args", "length"}:
        with pytest.raises(ValueError):
            chat.vision_json("inspect", "https://example.com/image.png")
    else:
        assert chat.vision_json("inspect", "https://example.com/image.png") == arguments
    assert ledger.calls == 1 and ledger.in_tokens == 3 and ledger.out_tokens == 4
    assert "response_format" not in seen[0]
    assert seen[0]["tools"][0]["function"]["name"] == "submit_judgment"
    assert seen[0]["tool_choice"] == "auto" and seen[0]["stream"] is False
    assert chat.last_response["model"] == "glm-5.4"
    if case == "repair":
        assert chat.last_response["argument_repair"]["status"] == "repaired"
        assert chat.last_response["tool_calls"][0]["function"]["arguments"] == calls[0]["function"]["arguments"]
        assert ledger.calls == 1
        assert any(e["event"] == "judge_arguments_repaired" for e in ledger.events)


def test_zhipu_vision_request_and_usage(monkeypatch):
    from src.core.llm import build_chat
    monkeypatch.setenv("ZHIPU_API_KEY", "test-only")
    seen = []
    class Response:
        ok = True
        def json(self):
            return {"choices": [{"message": {"content": '{"verdicts": []}'}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 5}}
    def post(url, **kwargs):
        seen.append((url, kwargs["json"]))
        return Response()
    monkeypatch.setattr("src.core.llm.requests.post", post)
    chat = build_chat({"judge": {"provider": "zhipu", "model": "glm-4.6v-flash"}})
    chat.ledger = Ledger()
    assert chat.vision_json("Return JSON", "https://example.com/test.png") == {"verdicts": []}
    body = seen[0][1]
    assert body["thinking"] == {"type": "disabled"}
    assert "response_format" not in body
    assert body["messages"][0]["content"][1]["image_url"]["url"] == "https://example.com/test.png"
    assert chat.ledger.calls == 1 and chat.ledger.in_tokens == 12 and chat.ledger.out_tokens == 5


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
