import os
import time

import requests

from ...core.llm import raise_for_status


class QwenImageGenerator:
    edit_capabilities = {"image_prompt": True, "native_mask": False}
    def __init__(self, cfg):
        self.key = os.environ.get("DASHSCOPE_API_KEY", "")
        self.model = cfg.generator.get("qwen_model", "qwen-image-2.1-pro")
        self.base = (cfg.generator.get("qwen_endpoint")
                     or "https://dashscope.aliyuncs.com/api/v1").rstrip("/")

    def _call(self, content):
        if not self.key:
            raise RuntimeError("环境变量 DASHSCOPE_API_KEY 为空")
        r = requests.post(f"{self.base}/services/aigc/multimodal-generation/generation",
                          headers={"Authorization": f"Bearer {self.key}"},
                          json={"model": self.model,
                                "input": {"messages": [{"role": "user", "content": content}]},
                                "parameters": {"prompt_extend": True}},
                          timeout=300)
        raise_for_status(r)
        out = r.json().get("output") or {}
        task_id = out.get("task_id")
        return self._poll(task_id) if task_id else self._extract(out)

    def _poll(self, task_id):
        for _ in range(120):
            time.sleep(2)
            r = requests.get(f"{self.base}/tasks/{task_id}",
                             headers={"Authorization": f"Bearer {self.key}"}, timeout=60)
            raise_for_status(r)
            out = r.json().get("output") or {}
            if out.get("task_status") == "SUCCEEDED":
                return self._extract(out)
            if out.get("task_status") in ("FAILED", "CANCELED"):
                raise RuntimeError(f"qwen-image 任务 {task_id} {out.get('task_status')}: "
                                   f"{out.get('message', '')}")
        raise TimeoutError(f"qwen-image 任务 {task_id} 轮询超时")

    def _extract(self, out):
        if out.get("results"):
            return out["results"][0]["url"]
        try:
            content = out["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError(f"无法解析 qwen-image 输出: {out}")
        for item in content:
            if isinstance(item, dict) and item.get("image"):
                return item["image"]
        raise RuntimeError(f"输出里没有图片 URL: {out}")

    def generate(self, prompt):
        return self._call([{"text": prompt}])

    def edit(self, image_ref, instruction):
        from ...core.images import as_image_ref
        image_ref = as_image_ref(image_ref)
        return self._call([{"image": image_ref}, {"text": instruction}])
