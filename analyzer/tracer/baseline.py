"""규칙이 쓰는 "평소" 값.

같은 구간(span 이름, 나가는 호출은 이름@대상)의 표본 중앙값이 기본이다. 비교 조건(route·model·file_ext)을
켜면 대상 span 과 그 값이 같은 표본만 쓴다. 표본이 min_samples 보다 적으면 남은 조건 중 빼면 표본이
가장 많이 늘어나는 것부터 하나씩 풀고(동률이면 file_ext → model → route), 그래도 모자라면
설정 기본값(없으면 none)을 쓴다.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any, Iterable, Literal

import yaml

from tracer.model import Span, Trace
from tracer.tokens import first_call_input
from tracer.spans import (duration_key, gen_tps, http_failed, is_llm, is_parse, median, model_of, num, route_of,
                          text, ttft_ms)

CONFIG_PATH = Path(__file__).parent / "rules" / "config.yaml"
MB = 1024 * 1024

Source = Literal["data", "default", "none"]
GROUPS = ("route", "model", "file_ext")  # 표본 수가 같을 때 푸는 순서는 이 반대(file_ext 먼저)
WINDOWS = (1, 3, 6, 12, 24, 168, 720)
DEFAULT_WINDOW_HOURS = 168
FIRST_CALL_KEY = "first_call_input"

Attrs = dict[str, str | None]


@cache
def load_config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text())


def span_group_values(span: Span, route: str | None) -> Attrs:
    """비교 조건에 쓰는 값. 모델은 LLM span 에만, 형식은 app.file.ext 가 있는 span 에만 있다."""
    return {
        "route": route,
        "model": text(span, "gen_ai.request.model") if is_llm(span) else None,
        "file_ext": text(span, "app.file.ext"),
    }


@dataclass
class Lookup:
    value: float | None
    source: Source
    samples: int
    used: list[str] = field(default_factory=list)


class Baseline:
    def __init__(
        self,
        samples: dict[str, list[float]] | None = None,
        config: dict[str, Any] | None = None,
        *,
        records: dict[str, list[tuple[Attrs, float]]] | None = None,
        group: Iterable[str] = (),
        from_us: int | None = None,
        to_us: int | None = None,
        traces_scanned: int = 0,
        actual_earliest_us: int | None = None,
        max_traces: int | None = None,
    ) -> None:
        self.records = records if records is not None else {
            k: [({}, v) for v in vs] for k, vs in (samples or {}).items()
        }
        self.config = config or load_config()
        self.group = [g for g in GROUPS if g in set(group)]
        self.from_us = from_us
        self.to_us = to_us
        self.traces_scanned = traces_scanned
        self.actual_earliest_us = actual_earliest_us
        self.max_traces = max_traces

    @property
    def samples(self) -> dict[str, list[float]]:
        return {k: [v for _, v in rs] for k, rs in self.records.items()}

    def with_group(self, group: Iterable[str]) -> Baseline:
        """같은 표본을 다른 비교 조건으로 본다(표본은 다시 모으지 않는다)."""
        return Baseline(config=self.config, records=self.records, group=group, from_us=self.from_us,
                        to_us=self.to_us, traces_scanned=self.traces_scanned,
                        actual_earliest_us=self.actual_earliest_us, max_traces=self.max_traces)

    def lookup(self, key: str, default_key: str | None = None, target: Attrs | None = None) -> Lookup:
        target = target or {}
        records = self.records.get(key, [])
        used = [g for g in self.group if target.get(g) is not None]  # 해당 값이 없는 조건은 적용하지 않음
        min_n = self.config["baseline"]["min_samples"]

        def matching(conds: list[str]) -> list[float]:
            return [v for a, v in records if all(a.get(g) == target[g] for g in conds)]

        while True:
            vals = matching(used)
            if len(vals) >= min_n:
                return Lookup(median(vals), "data", len(vals), list(used))
            if not used:
                break
            # 빼면 표본이 가장 많아지는 조건을 푼다. 동률이면 뒤쪽(file_ext → model → route) 먼저
            drop = max(reversed(used), key=lambda g: len(matching([c for c in used if c != g])))
            used.remove(drop)
        # 조건을 다 풀고도 모자란 경우: 실제로 찾은 표본 수는 남긴다
        found = len(vals)
        default = self.config["defaults"].get(default_key or key)
        if default is not None:
            return Lookup(float(default), "default", found)
        return Lookup(None, "none", found)

    def first_call_input(self) -> tuple[float | None, int | None, int]:
        """평소 기준 요청들의 첫 메인 LLM 호출 입력: (중앙값, 최솟값, 표본 수)."""
        xs = [v for _, v in self.records.get(FIRST_CALL_KEY, [])]
        return (median(xs), int(min(xs)), len(xs)) if xs else (None, None, 0)

    def value(self, key: str, default_key: str | None = None, target: Attrs | None = None) -> tuple[float | None, Source]:
        lk = self.lookup(key, default_key, target)
        return lk.value, lk.source

    def evidence(self, lk: Lookup) -> dict[str, Any]:
        """원인 근거에 붙이는 평소 값 정보. 표본이 모자라 기본값을 썼으면 표본 수는 찾은 만큼."""
        return {
            "baseline_from_us": self.from_us,
            "baseline_to_us": self.to_us,
            "baseline_group_requested": list(self.group),
            "baseline_group_used": lk.used,
            "baseline_samples": lk.samples,
            "baseline_source": lk.source,
        }

    @classmethod
    def from_traces(
        cls,
        traces: Iterable[Trace],
        config: dict[str, Any] | None = None,
        *,
        group: Iterable[str] = (),
        from_us: int | None = None,
        to_us: int | None = None,
        max_traces: int | None = None,
    ) -> Baseline:
        records: dict[str, list[tuple[Attrs, float]]] = defaultdict(list)
        traces = list(traces)
        for t in traces:
            route = route_of(t)
            fci = first_call_input(t)  # 요청의 첫 메인 LLM 호출 입력(질문과 무관하게 깔리는 입력 짐작용)
            if fci is not None:
                records[FIRST_CALL_KEY].append(({"route": route}, fci))
            for s in t.spans:
                if http_failed(s) or s.in_progress or s.incomplete:  # 실패·미완료 구간은 "평소"가 아니다
                    continue
                a = span_group_values(s, route)
                records[duration_key(s)].append((a, s.duration_us / 1000))
                if is_llm(s):
                    model = model_of(s)
                    tps = gen_tps(s)
                    if tps:
                        records[f"tps:{model}"].append((a, tps))
                    ttft, inp = ttft_ms(s), num(s, "gen_ai.usage.input_tokens")
                    if ttft is not None and inp:
                        records[f"ttft_per_ktok:{model}"].append((a, ttft / (inp / 1000)))
                if is_parse(s):
                    size = num(s, "app.file.bytes")
                    ext = text(s, "app.file.ext") or s.name.removeprefix("parse ")
                    if size and size > 0:
                        records[f"parse_s_per_mb:{ext}"].append((a, s.duration_us / 1e6 / (size / MB)))
        return cls(
            config=config, records=dict(records), group=group, from_us=from_us, to_us=to_us,
            traces_scanned=len(traces), actual_earliest_us=min((t.start_us for t in traces), default=None),
            max_traces=max_traces,
        )
