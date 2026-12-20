import json
import os
import re

import requests

from .report_repair import ReportError, parse_report

HINT = {
    401: "API key 无效或没读到（检查 config/.env、key 是否填对）",
    403: "key 有效，但账号/业务空间没有这个模型的调用权限 —— 去厂商控制台开通模型，并检查 key 的授权范围",
    404: "模型不存在，或该模型没有对当前账号开通",
    429: "限流或免费额度用尽",
    400: "请求被拒，通常是参数不对，或该模型只支持异步调用",
}


class ApiError(RuntimeError):
    def __init__(self, status, code, message, url, hint=""):
        self.status, self.code, self.message, self.url = status, code, message, url
        self.hint = hint or HINT.get(status, "")
        text = f"HTTP {status}"
        if code:
            text += f" {code}"
        text += f": {message}\n  url : {url}"
        if self.hint:
            text += f"\n  原因: {self.hint}"
        super().__init__(text)


def parse_error(resp):
    code = message = ""
    try:
        data = resp.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        err = data.get("error")
        if not isinstance(err, dict):
            err = data
        code = err.get("code") or err.get("type") or ""
        message = err.get("message") or ""
    if not message:
        message = (resp.text or "").strip()[:300] or "(no response body)"
    return str(code), str(message)


def raise_for_status(resp):
    if resp.ok:
        return resp
    code, message = parse_error(resp)
    raise ApiError(resp.status_code, code, message, resp.url)


def load_json(text):
    if isinstance(text, (dict, list)):
        return text
    s = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*(.*?)\s*```", s, re.S)
    if fence:
        s = fence.group(1).strip()
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    for opener, closer in (("{", "}"), ("[", "]")):
        start, end = s.find(opener), s.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(s[start:end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError(f"模型输出不是合法 JSON: {s[:300]!r}")


class Chat:
    records_calls = True

    def __init__(self, base_url, api_key, model, temperature=0, ledger=None, *, thinking=None,
                 supports_json_mode=True, vision_output="json", max_tokens=None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key, self.model, self.temperature = api_key, model, temperature
        self.ledger = ledger
        self.thinking = thinking
        self.supports_json_mode = supports_json_mode
        if vision_output not in {"json", "tool"}:
            raise ValueError("vision_output must be json or tool")
        self.vision_output = vision_output
        self.last_response = None
        if max_tokens is not None and (type(max_tokens) is not int or max_tokens < 1):
            raise ValueError("max_tokens must be a positive integer")
        self.max_tokens = max_tokens

    def _charge(self, usage):
        if self.ledger is not None:
            if not usage or any(type(usage.get(k)) is not int for k in ("prompt_tokens", "completion_tokens")):
                self.ledger.token_usage_complete = False
            for field, key in (("in_tokens", "prompt_tokens"), ("out_tokens", "completion_tokens")):
                value = (usage or {}).get(key)
                if type(value) is int and value >= 0:
                    setattr(self.ledger, field, getattr(self.ledger, field) + value)
                else:
                    self.ledger.token_usage_complete = False

    def complete(self, messages, json_mode=False, *, tools=None):
        self.last_response = None
        if self.ledger is not None:
            self.ledger.add_call()
        body = {"model": self.model, "temperature": self.temperature, "messages": messages}
        if self.max_tokens is not None:
            body["max_tokens"] = self.max_tokens
        if self.thinking is not None:
            body["thinking"] = {"type": self.thinking}
        if json_mode and self.supports_json_mode:
            body["response_format"] = {"type": "json_object"}
        if tools is not None:
            body.update(tools=tools, tool_choice="auto", stream=False)
        try:
            r = requests.post(self.url, headers={"Authorization": f"Bearer {self.key}"}, json=body, timeout=180)
            raise_for_status(r)
            data = r.json()
            choice = data["choices"][0]
            message = choice["message"]
            self.last_response = {"model": data.get("model"), "finish_reason": choice.get("finish_reason"),
                                  "content": message.get("content"),
                                  "tool_calls": message.get("tool_calls") or []}
            if message.get("refusal"):
                self.last_response["refusal"] = message["refusal"]
            return message.get("content"), data.get("usage", {})
        except Exception:
            if self.ledger is not None:
                self.ledger.token_usage_complete = False
                self.ledger.record("llm_usage_unknown", reason="request_failed_without_usage")
            raise

    def complete_json(self, system, user):
        content, usage = self.complete(
            [{"role": "system", "content": system}, {"role": "user", "content": user}], True)
        self._charge(usage)
        return load_json(content)

    def vision_json(self, text, image_url):
        return self._vision_json(text, image_url, require_report=False)

    def vision_report_json(self, text, image_url):
        return self._vision_json(text, image_url, require_report=True)

    def _vision_json(self, text, image_url, *, require_report):
        from .images import as_image_ref
        image_url = as_image_ref(image_url)
        msg = [{"role": "user", "content": [
            {"type": "text", "text": text},
            {"type": "image_url", "image_url": {"url": image_url}}]}]
        if require_report and self.vision_output == "json":
            msg.insert(0, {"role": "system", "content": (
                "Return exactly one JSON object with a top-level verdicts array. "
                "Every array element must contain constraint_id and observation. "
                "Never use constraint IDs as property names or nest one verdict inside another. "
                "Follow the user's observation protocol; report only image evidence. "
                "Use concise evidence, double-quoted strings, no comments, no trailing commas, "
                "no Markdown and no simulated tool calls.")})
        if self.vision_output == "tool":
            msg.insert(0, {"role": "system", "content": (
                "Submit your image observations by calling submit_judgment exactly once. "
                "The report JSON described in the user message is the function arguments. "
                "Do not simulate tool calls in text. This function only records your report; "
                "no external action or follow-up response is needed.")})
            content, usage = self.complete(msg, tools=[JUDGMENT_TOOL])
            self._charge(usage)
            self._check_report_finish(tool=True)
            calls = (self.last_response or {}).get("tool_calls", [])
            if (not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict)
                    or not isinstance(calls[0].get("function"), dict)
                    or calls[0]["function"].get("name") != "submit_judgment"):
                raise ReportError("invalid_tool_call", "Expected exactly one submit_judgment tool call")
            return self._parse_report(calls[0]["function"].get("arguments"), "argument_repair")
        content, usage = self.complete(msg, True)
        self._charge(usage)
        if require_report:
            self._check_report_finish()
        return self._parse_report(content, "report_repair") if require_report else load_json(content)

    def _check_report_finish(self, *, tool=False):
        metadata = self.last_response or {}
        finish = metadata.get("finish_reason")
        if metadata.get("refusal") or finish == "content_filter":
            raise ReportError("refusal", "Judge refused the request", repairable=False)
        allowed = {"stop", "tool_calls"} if tool else {"stop", None}
        if finish not in allowed:
            raise ReportError("incomplete_response", "Incomplete judgment response: " + str(finish))

    def _parse_report(self, text, metadata_key):
        try:
            report, repair = parse_report(text)
        except ReportError as exc:
            if self.last_response is not None:
                self.last_response[metadata_key] = {"policy": "report_local_v1", "status": "rejected",
                                                   "error_code": exc.code}
            raise
        if repair:
            if self.last_response is not None:
                self.last_response[metadata_key] = repair
            if self.ledger is not None:
                self.ledger.record("judge_arguments_repaired", policy=repair["policy"],
                                   edit_count=repair["edit_count"])
        return report


VOLC_BASE = "https://ark.cn-beijing.volces.com/api/v3"

JUDGMENT_TOOL = {"type": "function", "function": {
    "name": "submit_judgment", "description": "Record all image observations in one report.",
    "parameters": {"type": "object", "properties": {"verdicts": {
        "type": "array", "minItems": 1, "items": {"type": "object", "properties": {
            "constraint_id": {"type": "string"},
            "observation": {"type": "object", "description": (
                "Follow the supplied protocol. Count: decision_mode=observe. "
                "Pursuit actions only: decision_mode=facts. Attribute and spatial: "
                "participants and checks; omit decision_mode and facts."),
                            "additionalProperties": True}},
            "required": ["constraint_id", "observation"], "additionalProperties": False}}},
        "required": ["verdicts"], "additionalProperties": False}}}


def chat_config(cfg, role="judge"):
    """Legacy configs share judge settings; explicit roles are independent."""
    return cfg.get(role, cfg["judge"])


def build_chat(cfg, role="judge"):
    settings = chat_config(cfg, role)
    provider = settings["provider"]
    if provider == "dashscope":
        base = settings.get("endpoint") or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        return Chat(base, _require_key("DASHSCOPE_API_KEY", provider),
                    settings["model"], settings.get("temperature", 0))
    if provider == "volcengine":
        return Chat(VOLC_BASE, _require_key("VOLC_ARK_API_KEY", provider),
                    settings["model"], settings.get("temperature", 0))
    if provider == "zhipu":
        base = settings.get("endpoint") or "https://open.bigmodel.cn/api/paas/v4"
        return Chat(base, _require_key("ZHIPU_API_KEY", provider),
                    settings["model"], settings.get("temperature", 0),
                    thinking=settings.get("thinking", "disabled"),
                    supports_json_mode=settings.get("supports_json_mode", False),
                    vision_output=settings.get("vision_output", "json"))
    if provider == "deepseek":
        base = settings.get("endpoint") or "https://api.deepseek.com"
        return Chat(base, _require_key("DEEPSEEK_API_KEY", provider),
                    settings["model"], settings.get("temperature", 0),
                    thinking=settings.get("thinking", "enabled"),
                    supports_json_mode=settings.get("supports_json_mode", True),
                    vision_output=settings.get("vision_output", "json"),
                    max_tokens=settings.get("max_tokens"))
    raise ValueError(f"未知 judge provider: {provider}")


def _require_key(name, provider):
    key = os.environ.get(name, "").strip()
    if not key:
        raise RuntimeError(f"环境变量 {name} 为空（judge.provider={provider}），请写进 config/.env")
    return key
