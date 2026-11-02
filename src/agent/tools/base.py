"""工具层：模型可调用的动作。

每个工具声明式描述（name/description/parameters/read_only），执行体单独实现，
Harness 在执行前统一做白名单、预算、参数校验。
"""

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    read_only: bool = False
    costly: bool = True          # True 表示消耗图像执行预算
    execute: Callable[..., Any] | None = None
    image_executor: Any = None

    def declaration(self):
        return {"name": self.name, "description": self.description,
                "parameters": self.parameters}

    def run(self, **kwargs):
        self.validate(kwargs)
        if self.execute is None:
            raise NotImplementedError(f"工具 {self.name} 没有执行体")
        return self.execute(**kwargs)

    def validate(self, kwargs):
        from ...core.errors import HarnessError
        if "properties" not in self.parameters:
            return
        for key in self.parameters.get("required", []):
            if key not in kwargs:
                raise HarnessError(f"缺少参数 {key}", "invalid_arguments")
        for key, value in kwargs.items():
            spec = self.parameters.get("properties", {}).get(key)
            if spec is None:
                raise HarnessError(f"未知参数 {key}", "invalid_arguments")
            kind = spec.get("type")
            if kind == "object" and isinstance(value, dict):
                Tool(key, "", spec).validate(value)
                continue
            valid = ((kind == "string" and isinstance(value, str) and bool(value.strip()))
                     or (kind == "integer" and type(value) is int)
                     or (kind == "array" and isinstance(value, list)
                         and all(isinstance(v, str) for v in value)))
            if not valid or ("enum" in spec and value not in spec["enum"]):
                raise HarnessError(f"参数 {key} 类型或取值不合法", "invalid_arguments")


def schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required)}


STR = {"type": "string"}
INT = {"type": "integer"}
ARR = {"type": "array", "items": {"type": "string"}}
