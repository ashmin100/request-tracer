"""규칙이 쓰는 "평소" 값. 같은 span 이름(+모델)의 최근 trace 중앙값, 표본이 모자라면 설정 기본값."""

from __future__ import annotations

from collections import defaultdict
from functools import cache
from pathlib import Path
from typing import Any, Iterable, Literal

import yaml

from tracer.model import Trace
from tracer.spans import gen_tps, http_failed, is_llm, is_parse, median, model_of, num, text, ttft_ms

CONFIG_PATH = Path(__file__).parent / "rules" / "config.yaml"
MB = 1024 * 1024

Source = Literal["data", "default", "none"]


@cache
def load_config() -> dict[str, Any]:
    return yaml.safe_load(CONFIG_PATH.read_text())


class Baseline:
    def __init__(self, samples: dict[str, list[float]], config: dict[str, Any] | None = None) -> None:
        self.samples = samples
        self.config = config or load_config()

    def value(self, key: str, default_key: str | None = None) -> tuple[float | None, Source]:
        xs = self.samples.get(key, [])
        if len(xs) >= self.config["baseline"]["min_samples"]:
            return median(xs), "data"
        default = self.config["defaults"].get(default_key or key)
        return (float(default), "default") if default is not None else (None, "none")

    @classmethod
    def from_traces(cls, traces: Iterable[Trace], config: dict[str, Any] | None = None) -> Baseline:
        samples: dict[str, list[float]] = defaultdict(list)
        for t in traces:
            for s in t.spans:
                if http_failed(s):  # 바로 실패한 요청(401 등)은 "평소"가 아니다
                    continue
                samples[f"duration:{s.service}:{s.name}"].append(s.duration_us / 1000)
                if is_llm(s):
                    model = model_of(s)
                    tps = gen_tps(s)
                    if tps:
                        samples[f"tps:{model}"].append(tps)
                    ttft, inp = ttft_ms(s), num(s, "gen_ai.usage.input_tokens")
                    if ttft is not None and inp:
                        samples[f"ttft_per_ktok:{model}"].append(ttft / (inp / 1000))
                if is_parse(s):
                    size = num(s, "app.file.bytes")
                    ext = text(s, "app.file.ext") or s.name.removeprefix("parse ")
                    if size and size > 0:
                        samples[f"parse_s_per_mb:{ext}"].append(s.duration_us / 1e6 / (size / MB))
        return cls(dict(samples), config)
