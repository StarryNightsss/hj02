"""模型 API 自检：python -m tools.doctor [--only models|judge|image|volc|sweep|ark]"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, "config", "config.yaml")
ENV_FILE = os.path.join(ROOT, "config", ".env")
ARK = "https://ark.cn-beijing.volces.com/api/v3"

HINTS = {
    401: "key rejected (invalid_api_key) -> key 写错 / 已撤销 / 区域不对",
    403: "key 有效，但账号或业务空间没开通该模型 -> 去厂商控制台开通，并检查 key 的授权范围",
    404: "模型 id 不存在，或没有对当前账号开通",
    429: "限流或免费额度用尽",
    400: "请求被拒 -> 参数不对，或该模型只支持异步调用",
}


def load_env(path=ENV_FILE):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def parse_simple_yaml(text):
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        key, _, val = line.strip().partition(":")
        while len(stack) > 1 and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        val = val.strip().strip("\"'")
        if val == "":
            node = {}
            parent[key.strip()] = node
            stack.append((indent, node))
        else:
            parent[key.strip()] = val
    return root


def load_config(path=CONFIG):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return parse_simple_yaml(f.read())


def request(method, url, key, body=None, headers=None, timeout=120):
    hdrs = {"Authorization": "Bearer " + key} if key else {}
    if headers:
        hdrs.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw, status = r.read().decode("utf-8", "replace"), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8", "replace"), e.code
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, e)
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


def err_code(payload):
    if not isinstance(payload, dict):
        return ""
    for holder in (payload.get("error"), payload):
        if isinstance(holder, dict):
            code = holder.get("code") or holder.get("type") or ""
            if code:
                return str(code)
    return ""


def describe(status, payload):
    if status is None:
        return "network error -> %s" % payload
    if isinstance(payload, dict):
        err = payload.get("error") if isinstance(payload.get("error"), dict) else payload
        code = err.get("code") or err.get("type") or ""
        msg = err.get("message") or ""
        if code or msg:
            return "HTTP %s %s: %s" % (status, code, msg)
    return "HTTP %s" % status


def hint_for(status, payload):
    if status is None:
        return "没有任何 HTTP 响应 -> DNS / 代理 / 防火墙 / TLS 问题"
    text = describe(status, payload)
    code = err_code(payload).lower()
    if "does not support asynchronous" in text.lower():
        return "这个空间只支持同步调用 -> 去掉 X-DashScope-Async 头"
    if "modelnotopen" in code or "not activated" in text.lower():
        return HINTS[404] + "（火山原文：请在 Ark 控制台开通该模型）"
    if "model_not_found" in code or "invalidendpointormodel" in code:
        return HINTS[404]
    if "api_key" in code:
        return HINTS[401]
    if "accessdenied" in code.replace("_", "").replace(".", "") or "access denied" in text.lower():
        return HINTS[403]
    return HINTS.get(status, "")


RESULTS = []


def record(name, status, payload, ok=None, extra=""):
    if ok is None:
        ok = status in (200, 201)
    msg = describe(status, payload) + (" | " + extra if extra else "")
    RESULTS.append((name, ok, msg, "" if ok else hint_for(status, payload)))
    print("  [%s] %s: %s" % ("PASS" if ok else "FAIL", name, msg))
    if not ok:
        h = hint_for(status, payload)
        if h:
            print("         -> %s" % h)
    return ok


def dashscope_key():
    return os.environ.get("DASHSCOPE_API_KEY", "")


def volc_key():
    return os.environ.get("VOLC_ARK_API_KEY", "")


def compat_base(cfg):
    return ((cfg.get("parser") or cfg.get("judge") or {}).get("endpoint")
            or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/")


def native_base(cfg):
    return ((cfg.get("generator") or {}).get("qwen_endpoint")
            or "https://dashscope.aliyuncs.com/api/v1").rstrip("/")


def check_models(cfg):
    status, payload = request("GET", compat_base(cfg) + "/models", dashscope_key(), timeout=60)
    n = len(payload.get("data", [])) if isinstance(payload, dict) else 0
    record("dashscope model list", status, payload, extra="%d models visible" % n if n else "")
    if n:
        print("         note: /models 是全站目录，不代表这个 key 有权调用；用 --only sweep 查真实可调列表")


def check_judge(cfg):
    judge = cfg.get("judge") or {}
    provider = judge.get("provider", "dashscope")
    model = judge.get("model") or "qwen3-vl-plus"
    if provider == "volcengine":
        url, key = ARK + "/chat/completions", volc_key()
    elif provider == "zhipu":
        url = (judge.get("endpoint") or "https://open.bigmodel.cn/api/paas/v4").rstrip("/") + "/chat/completions"
        key = os.environ.get("ZHIPU_API_KEY", "")
    elif provider == "deepseek":
        url = (judge.get("endpoint") or "https://api.deepseek.com").rstrip("/") + "/chat/completions"
        key = os.environ.get("DEEPSEEK_API_KEY", "")
    else:
        url = (judge.get("endpoint") or "https://dashscope.aliyuncs.com/compatible-mode/v1").rstrip("/") + "/chat/completions"
        key = dashscope_key()
    body = {"model": model, "temperature": 0, "max_tokens": 16,
            "messages": [{"role": "user", "content": "Reply with exactly: ok"}]}
    if provider in {"zhipu", "deepseek"}:
        body["thinking"] = {"type": judge.get("thinking", "disabled")}
    status, payload = request("POST", url, key, body, timeout=120)
    text = ""
    if isinstance(payload, dict):
        try:
            text = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            text = ""
    record("judge chat %s (%s)" % (model, provider), status, payload,
           extra="reply=%r" % text if text else "")


def check_image(cfg):
    gen = cfg.get("generator") or {}
    base, model = native_base(cfg), gen.get("qwen_model") or "qwen-image-3.0"
    body = {"model": model,
            "input": {"messages": [{"role": "user",
                                    "content": [{"text": "a red apple on a wooden table"}]}]},
            "parameters": {"prompt_extend": True}}
    url = base + "/services/aigc/multimodal-generation/generation"
    status, payload = request("POST", url, dashscope_key(), body, timeout=300)
    if not record("qwen image submit %s" % model, status, payload):
        return
    out = payload.get("output") or {}
    task_id = out.get("task_id")
    if not task_id:
        ok = bool(out.get("choices") or out.get("results"))
        record("qwen image result", 200 if ok else 400,
               {"ok": True} if ok else {"error": {"code": "no_task_id", "message": str(out)[:200]}},
               extra="synced inline")
        return
    for _ in range(60):
        time.sleep(2)
        s, p = request("GET", "%s/tasks/%s" % (base, task_id), dashscope_key(), timeout=60)
        o = (p or {}).get("output") or {} if isinstance(p, dict) else {}
        state = o.get("task_status")
        if state == "SUCCEEDED":
            record("qwen image task", 200, {"ok": True}, extra="task %s SUCCEEDED" % task_id)
            return
        if state in ("FAILED", "CANCELED"):
            record("qwen image task", 400,
                   {"error": {"code": state, "message": o.get("message", "")}}, extra=task_id)
            return
    record("qwen image task", 408,
           {"error": {"code": "timeout", "message": "polling gave up"}}, extra=task_id)


def check_volc(cfg):
    gen = cfg.get("generator") or {}
    model = gen.get("model") or "doubao-seedream-5-0-lite-260128"
    body = {"model": model, "prompt": "a red apple on a wooden table",
            "size": gen.get("size", "2k"), "response_format": "url", "watermark": False}
    status, payload = request("POST", ARK + "/images/generations", volc_key(), body, timeout=180)
    has_url = isinstance(payload, dict) and bool(payload.get("data"))
    record("seedream image %s" % model, 200 if has_url else status, payload,
           extra="image url returned" if has_url else "")


def check_sweep(cfg):
    base = compat_base(cfg)
    status, payload = request("GET", base + "/models", dashscope_key(), timeout=60)
    if status != 200 or not isinstance(payload, dict):
        record("dashscope catalog", status, payload)
        return
    ids = [m.get("id") for m in payload.get("data", []) if m.get("id")]
    print("         catalog = %d ids, probing each with max_tokens=1 ..." % len(ids))

    def probe(mid):
        body = {"model": mid, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}
        s, p = request("POST", base + "/chat/completions", dashscope_key(), body, timeout=45)
        return mid, s, err_code(p)

    with ThreadPoolExecutor(max_workers=8) as ex:
        res = list(ex.map(probe, ids))
    ok = [r for r in res if r[1] == 200]
    denied = [r for r in res if r[1] == 403]
    other = [r for r in res if r[1] not in (200, 403)]
    print("         callable  = %d %s" % (len(ok), [r[0] for r in ok] if ok else ""))
    print("         denied    = %d (403 access_denied)" % len(denied))
    for s, c in sorted({(r[1], r[2]) for r in other}):
        n = sum(1 for r in other if r[1] == s and r[2] == c)
        print("         other     = %s %s x%d" % (s, c, n))
    record("dashscope sweep (%d ids)" % len(ids), 200 if ok else 403,
           {"ok": True} if ok else {"error": {"code": "all_models_denied",
                                              "message": "0 / %d callable" % len(ids)}})


def check_ark(cfg):
    status, payload = request("GET", ARK + "/models", volc_key(), timeout=60)
    if status != 200 or not isinstance(payload, dict):
        record("ark model list", status, payload)
        return
    ids = sorted(m["id"] for m in payload.get("data", [])
                 if m.get("status") not in ("Shutdown", "Retiring"))
    print("         active ids = %d, probing each ..." % len(ids))

    def probe(mid):
        body = {"model": mid, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}
        s, p = request("POST", ARK + "/chat/completions", volc_key(), body, timeout=60)
        return mid, s, err_code(p)

    with ThreadPoolExecutor(max_workers=6) as ex:
        res = list(ex.map(probe, ids))
    ok = [r[0] for r in res if r[1] == 200]
    print("         activated chat models = %d %s" % (len(ok), ok))
    record("ark chat models", 200 if ok else 404,
           {"ok": True} if ok else {"error": {"code": "none_activated",
                                              "message": "0 / %d callable" % len(ids)}})
    if ok:
        print("         hint: judge.provider=volcengine + judge.model 填上面某个 id 即可")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="smoke-check the model APIs used by this project")
    ap.add_argument("--only", nargs="+",
                    choices=["models", "judge", "image", "volc", "sweep", "ark"],
                    help="run only these checks (default: models judge image volc)")
    args = ap.parse_args(argv)

    os.chdir(ROOT)
    load_env()
    cfg = load_config()
    parts = args.only or ["models", "judge", "image", "volc"]

    judge, gen = cfg.get("judge") or {}, cfg.get("generator") or {}
    print("config : %s" % CONFIG)
    print("env    : %s" % ENV_FILE)
    print("judge  : %s / %s @ %s" % (judge.get("provider"), judge.get("model"), judge.get("endpoint")))
    print("gen    : %s / %s (+ qwen: %s)" % (gen.get("provider"), gen.get("model"), gen.get("qwen_model")))
    dk, vk = dashscope_key(), volc_key()
    print("\nkeys   : DASHSCOPE_API_KEY=%s, VOLC_ARK_API_KEY=%s, ZHIPU_API_KEY=%s, DEEPSEEK_API_KEY=%s"
          % ("set" if dk else "MISSING", "set" if vk else "MISSING",
             "set" if os.environ.get("ZHIPU_API_KEY", "").strip() else "MISSING",
             "set" if os.environ.get("DEEPSEEK_API_KEY", "").strip() else "MISSING"))

    runners = {"models": check_models, "judge": check_judge, "image": check_image,
               "volc": check_volc, "sweep": check_sweep, "ark": check_ark}
    for name in parts:
        print("\n[%s]" % name)
        try:
            runners[name](cfg)
        except Exception as e:
            print("  [FAIL] %s crashed: %s: %s" % (name, type(e).__name__, e))
            RESULTS.append((name, False, "crashed: %s" % e, ""))

    bad = [r for r in RESULTS if not r[1]]
    print("\n" + "=" * 72)
    print("SUMMARY: %d passed, %d failed" % (len(RESULTS) - len(bad), len(bad)))
    for name, ok, msg, h in bad:
        print("  FAIL %s: %s" % (name, msg))
        if h:
            print("       %s" % h)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
