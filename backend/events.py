"""事件定义 —— Agent 内核与所有消费者之间唯一的契约。

内核产出事件流，CLI / Web(SSE) / 测试各自消费。改界面不会碰内核。
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Event(BaseModel):
    seq: int
    session_id: str
    ts: datetime = Field(default_factory=datetime.now)
    type: str

    def to_sse(self) -> tuple[str, str]:
        """返回 (事件名, JSON 数据)，供 SSE 推送。"""
        return self.type, self.model_dump_json()


class ThinkEvent(Event):
    type: Literal["think"] = "think"
    text: str


class ToolCallEvent(Event):
    type: Literal["tool_call"] = "tool_call"
    tool: str
    args: dict


class ObservationEvent(Event):
    type: Literal["observation"] = "observation"
    ok: bool
    result: str
    chart_id: str | None = None


class AnswerEvent(Event):
    type: Literal["answer"] = "answer"
    text: str


class ErrorEvent(Event):
    type: Literal["error"] = "error"
    scope: str
    message: str
    recoverable: bool = True


class StoppedEvent(Event):
    type: Literal["stopped"] = "stopped"
    reason: str
