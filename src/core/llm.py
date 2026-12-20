import json
import os
import re

import requests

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

    def __init__(self, base_url, api_key, model, temperature=0, ledger=None,
                 thinking=None, supports_json_mode=True):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.key, self.model, self.temperature = api_key, model, temperature
        self.ledger = ledger
        self.thinking = thinking
        self.supports_json_mode = supports_json_mode

    def _charge(self, usage):
        if self.ledger is not None:
            add_usage = getattr(self.ledger, "add_usage", None)
            if add_usage is not None:
                add_usage(usage)
                return
            if not usage or any(type(usage.get(k)) is not int for k in ("prompt_tokens", "completion_tokens")):
                self.ledger.token_usage_complete = False
            for field, key in (("in_tokens", "prompt_tokens"), ("out_tokens", "completion_tokens")):
                value = (usage or {}).get(key)
                if type(value) is int and value >= 0:
                    setattr(self.ledger, field, getattr(self.ledger, field) + value)
                else:
                    self.ledger.token_usage_complete = False

    def complete(self, messages, json_mode=False):
        if self.ledger is not None:
            self.ledger.add_call()
        body = {"model": self.model, "temperature": self.temperature, "messages": messages}
        if json_mode and self.supports_json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.thinking:
            body["thinking"] = {"type": self.thinking} if isinstance(self.thinking, str) else self.thinking
        try:
            r = requests.post(self.url, headers={"Authorization": f"Bearer {self.key}"}, json=body, timeout=180)
            raise_for_status(r)
            data = r.json()
            return data["choices"][0]["message"]["content"], data.get("usage", {})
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
        from .images import as_image_ref
        image_url = as_image_ref(image_url)
        msg = [{"role": "user", "content": [
            {"type": "text", "text": text},
            {"type": "image_url", "image_url": {"url": image_url}}]}]
        content, usage = self.complete(msg, True)
        self._charge(usage)
        return load_json(content)


VOLC_BASE = "https://ark.cn-beijing.volces.com/api/v3"
ZHIPU_BASE = "https://open.bigmodel.cn/api/paas/v4"
DEEPSEEK_BASE = "https://api.deepseek.com"


def build_chat_from_spec(spec):
    """Build a Chat from a {provider, model, endpoint?, temperature?} mapping."""
    provider = spec.get("provider", "dashscope")
    temperature = spec.get("temperature", 0)
    model = spec.get("model")
    if not model:
        raise ValueError("judge model is required")
    if provider == "dashscope":
        base = spec.get("endpoint") or "https://dashscope.aliyuncs.com/compatible-mode/v1"
        key = _require_key("DASHSCOPE_API_KEY", provider)
    elif provider == "volcengine":
        base = spec.get("endpoint") or VOLC_BASE
        key = _require_key("VOLC_ARK_API_KEY", provider)
    elif provider == "zhipu":
        base = spec.get("endpoint") or ZHIPU_BASE
        key = _require_key("ZHIPU_API_KEY", provider)
    elif provider == "deepseek":
        base = spec.get("endpoint") or DEEPSEEK_BASE
        key = _require_key("DEEPSEEK_API_KEY", provider)
    else:
        raise ValueError(f"未知 judge provider: {provider}")
    return Chat(base, key, model, temperature,
                thinking=spec.get("thinking"),
                supports_json_mode=spec.get("supports_json_mode", True))


def build_chat(cfg):
    return build_chat_from_spec(dict(cfg.judge))


def _require_key(name, provider):
    key = os.environ.get(name, "").strip()
    if not key:
        raise RuntimeError(f"环境变量 {name} 为空（judge.provider={provider}），请写进 config/.env")
    return key
