"""서비스 지도의 「바뀐 점」. 기간 안에서 서비스 버전이 바뀐 지점 전·후, 또는 직전 같은 길이 기간과 비교할 숫자."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from tracer.spans import percentile

if TYPE_CHECKING:
    from tracer.service_map import ServiceMap


class ChangeStat(BaseModel):
    calls: int
    p90_ms: float | None = None
    error_ratio: float = 0.0


class VersionChange(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: str | None = Field(None, alias="from")  # 바뀌기 직전 버전
    to: str
    at_us: int  # 새 버전 구간이 처음 들어온 시각
    before: ChangeStat
    after: ChangeStat


class NodeChange(BaseModel):
    prev: ChangeStat | None = None  # 직전 같은 길이 기간
    version: VersionChange | None = None


class CompareInfo(BaseModel):
    versions: bool  # 기간 안 서비스 구간에 버전 칸이 하나라도 있었다
    prev: bool  # 직전 같은 길이 기간의 요청을 읽었다


class Entry(NamedTuple):
    """요청 하나가 서비스 카드로 들어온 기록."""
    start_us: int  # 그 요청에서 이 카드로 처음 들어온 구간의 시작
    version: str | None
    ms: list[float]  # 이 카드로 들어온 구간들의 시간(진행 중인 구간 제외)
    calls: int
    errored: bool


def _stat(es: list[Entry]) -> ChangeStat:
    ms = [x for e in es for x in e.ms]
    return ChangeStat(calls=sum(e.calls for e in es), p90_ms=round(percentile(ms, 0.9), 2) if ms else None,
                      error_ratio=round(sum(e.errored for e in es) / len(es), 4) if es else 0.0)


def version_change(entries: list[Entry]) -> VersionChange | None:
    """버전이 둘 이상이면 마지막 바뀜(다른 버전이 마지막으로 보인 바로 뒤)으로 전·후를 나눈다.
    되돌림(a → b → a)도 b → a 로 본다."""
    es = sorted(entries, key=lambda e: e.start_us)
    vs = [e for e in es if e.version]
    if len({e.version for e in vs}) < 2:
        return None
    to = vs[-1].version
    i = max(k for k, e in enumerate(vs) if e.version != to)
    at = vs[i + 1].start_us
    return VersionChange(from_=vs[i].version, to=to, at_us=at, before=_stat([e for e in es if e.start_us < at]),
                         after=_stat([e for e in es if e.start_us >= at]))


def with_prev(m: ServiceMap, prev: ServiceMap | None) -> ServiceMap:
    """직전 같은 길이 기간의 지도(prev)에서 카드별 호출 수·p90·에러율을 옮겨 붙인다."""
    if prev is None:
        return m
    old = {n.name: ChangeStat(calls=n.calls, p90_ms=n.p90_ms, error_ratio=n.error_ratio) for n in prev.nodes}
    nodes = [n.model_copy(update={"change": NodeChange(prev=old[n.name], version=n.change.version if n.change else None)})
             if n.name in old else n for n in m.nodes]
    return m.model_copy(update={"nodes": nodes, "compare": CompareInfo(versions=bool(m.compare and m.compare.versions),
                                                                      prev=True)})
