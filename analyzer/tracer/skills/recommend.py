"""추천 목록. 다른 갈래가 모은 recommend_snapshot.json 을 읽어 카테고리·검색으로 거르고 설치 수 순으로 준다."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SNAPSHOT_PATH = Path(__file__).with_name("recommend_snapshot.json")
EMPTY_MESSAGE = "추천 목록이 아직 없습니다(recommend_snapshot.json 이 없음)."


def load_snapshot() -> dict[str, Any] | None:
    try:
        data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def recommend(snap: dict[str, Any], category: str | None, q: str | None) -> dict[str, Any]:
    items = [i for i in snap.get("items") or [] if isinstance(i, dict)]
    if category:
        items = [i for i in items if category in (i.get("categories") or [])]
    if q:
        needle = q.lower()
        fields = ("name", "summary_ko", "publisher", "notes")
        items = [i for i in items if any(needle in str(i.get(f) or "").lower() for f in fields)]
    # 설치 수 큰 순, 설치 수가 없으면 뒤로(별 수로)
    items.sort(key=lambda i: (i.get("installs") is None, -(i.get("installs") or 0), -(i.get("stars") or 0)))
    return {"collected_at": snap.get("collected_at"), "sources": snap.get("sources") or [],
            "categories": snap.get("categories") or [], "items": items}
