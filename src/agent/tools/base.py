"""工具层：模型可调用的动作。

每个工具声明式描述（name/description/parameters/read_only），执行体单独实现，
Harness 在执行前统一做白名单、预算、参数校验。
"""

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    read_only: bool = False
    costly: bool = True          # True 表示消耗图像执行预算
    execute: Callable[..., Any] | None = None

    def declaration(self):
        return {"name": self.name, "description": self.description,
                "parameters": self.parameters}

    def run(self, **kwargs):
        if self.execute is None:
            raise NotImplementedError(f"工具 {self.name} 没有执行体")
        return self.execute(**kwargs)


def schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required)}


STR = {"type": "string"}
INT = {"type": "integer"}
NUM = {"type": "number"}
ARR = {"type": "array", "items": {"type": "string"}}
