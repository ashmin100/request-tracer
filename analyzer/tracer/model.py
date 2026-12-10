"""trace 모델. 저장소(Jaeger 등)와 무관한 형태로, 규칙·집계는 이것만 본다."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Event(BaseModel):
    name: str
    ts_us: int
    attrs: dict[str, Any] = Field(default_factory=dict)


class Span(BaseModel):
    span_id: str
    parent_id: str | None
    trace_id: str
    name: str
    service: str
    kind: str  # server | client | internal | producer | consumer
    start_us: int
    duration_us: int
    attrs: dict[str, Any] = Field(default_factory=dict)
    events: list[Event] = Field(default_factory=list)
    error: bool = False
    error_message: str | None = None
    in_progress: bool = False  # 아직 끝나지 않아 표시(span.started)로 합성한 구간
    incomplete: bool = False  # 표시만 남은 채 grace 를 넘긴 구간(끊김)
    version: str | None = None  # 보낸 서비스의 버전(자원 속성 service.version)

    @property
    def end_us(self) -> int:
        return self.start_us + self.duration_us

    @property
    def duration_ms(self) -> float:
        return self.duration_us / 1000

    def event(self, name: str) -> Event | None:
        return next((e for e in self.events if e.name == name), None)


class Trace(BaseModel):
    trace_id: str
    spans: list[Span]
    in_progress: bool = False  # 열린 구간이 있거나, 루트 없이 최근까지 구간이 도착하는 중
    incomplete: bool = False  # 루트 없이 grace 가 지났다(끊긴 요청)

    def span(self, span_id: str | None) -> Span | None:
        return next((s for s in self.spans if s.span_id == span_id), None)

    def root(self) -> Span | None:
        """부모가 없거나 부모가 trace 안에 없는 span 중 가장 이른 것."""
        ids = {s.span_id for s in self.spans}
        roots = [s for s in self.spans if s.parent_id is None or s.parent_id not in ids]
        return min(roots, key=lambda s: (s.start_us, -s.duration_us), default=None)

    def children(self, span_id: str) -> list[Span]:
        return sorted((s for s in self.spans if s.parent_id == span_id), key=lambda s: s.start_us)

    def descendants(self, span_id: str) -> list[Span]:
        out: list[Span] = []
        stack = [span_id]
        seen = {span_id}
        while stack:
            for c in self.children(stack.pop()):
                if c.span_id not in seen:  # 순환 참조가 있어도 끝나게
                    seen.add(c.span_id)
                    out.append(c)
                    stack.append(c.span_id)
        return out

    def by_name(self, prefix: str) -> list[Span]:
        return sorted((s for s in self.spans if s.name.startswith(prefix)), key=lambda s: s.start_us)

    @property
    def start_us(self) -> int:
        return min((s.start_us for s in self.spans), default=0)

    @property
    def end_us(self) -> int:
        return max((s.end_us for s in self.spans), default=0)

    @property
    def total_ms(self) -> float:
        return (self.end_us - self.start_us) / 1000

    def _response_root(self) -> Span | None:
        """응답 끝을 알려 주는 맨 위 구간. 부모가 없거나 SERVER 인 루트만 믿는다(조각만 온 trace 는 나누지 않는다)."""
        r = self.root()
        return r if r and (r.parent_id is None or r.kind == "server") else None

    def background(self) -> list[Span]:
        """응답 뒤 작업: 맨 위 구간이 끝난 뒤에도 이어진 구간(BackgroundTasks, 기다리지 않는 비동기 작업)."""
        r = self._response_root()
        return [s for s in self.spans if s.end_us > r.end_us + BACKGROUND_GRACE_US] if r else []

    @property
    def response_ms(self) -> float:
        """응답까지 걸린 시간. 응답 뒤 작업이 없으면 total_ms 와 같다."""
        return (self._response_root().end_us - self.start_us) / 1000 if self.background() else self.total_ms

    @property
    def background_ms(self) -> float | None:
        """응답이 끝난 뒤 마지막 작업이 끝날 때까지. 응답 뒤 작업이 없으면 None."""
        bg = self.background()
        return (max(s.end_us for s in bg) - self._response_root().end_us) / 1000 if bg else None


# 서버마다 시계가 조금씩 달라 하위 구간이 루트보다 몇 ms 늦게 끝난 것처럼 보일 수 있다. 그 정도는 응답 뒤 작업으로 세지 않는다
BACKGROUND_GRACE_US = 1_000_000


class MetricPoint(BaseModel):
    ts_us: int
    running: float
    waiting: float
    source: Literal["vllm", "trace_estimate"]
