"""Agent 各层共用的数据契约：工具、调用、结果、事件。

工具的执行函数、参数 schema、读写属性、观察投影集中在一处定义，
声明与实际执行共用同一份描述，避免「提示词里说的」和「真正跑的」不一致。
"""

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str = ""
    parameters: dict = field(default_factory=dict)
    read_only: bool = True
    execute: Callable[..., Any] | None = None
    project: Callable[[Any], tuple[Any, bool]] | None = None

    def declaration(self):
        return {"name": self.name, "description": self.description,
                "parameters": self.parameters}

    def run(self, **kwargs):
        if self.execute is None:
            raise NotImplementedError(f"工具 {self.name} 没有执行体")
        return self.execute(**kwargs)


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str
    content: Any
    is_error: bool = False


@dataclass(frozen=True)
class AgentEvent:
    event: str
    stage: str
    sequence: int
    elapsed_ms: int
    details: dict = field(default_factory=dict)

    def to_dict(self):
        return {"event": self.event, "stage": self.stage, "sequence": self.sequence,
                "elapsed_ms": self.elapsed_ms, **self.details}
