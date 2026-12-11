import os

import requests

from ...core.llm import raise_for_status


class SeedreamGenerator:
    edit_capabilities = {"image_prompt": True, "native_mask": False}
    # 火山方舟 OpenAI 兼容接口
    def __init__(self, cfg):
        self.key = os.environ.get("VOLC_ARK_API_KEY", "")
        self.model = cfg.generator.model
        self.base = "https://ark.cn-beijing.volces.com/api/v3"
        self.size = cfg.generator.get("size", "2k")
        self.watermark = cfg.generator.get("watermark", False)

    def _call(self, payload):
        if not self.key:
            raise RuntimeError("环境变量 VOLC_ARK_API_KEY 为空")
        r = requests.post(f"{self.base}/images/generations",
                          headers={"Authorization": f"Bearer {self.key}"},
                          json={**payload, "response_format": "url", "watermark": self.watermark},
                          timeout=180)
        raise_for_status(r)
        try:
            return r.json()["data"][0]["url"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError(f"无法解析 seedream 输出: {r.text[:300]}")

    def generate(self, prompt):
        return self._call({"model": self.model, "prompt": prompt, "size": self.size})

    def edit(self, image_ref, instruction):
        from ...core.images import as_image_ref
        image_ref = as_image_ref(image_ref)
        return self._call({"model": self.model, "prompt": instruction,
                           "size": self.size, "image": image_ref})
