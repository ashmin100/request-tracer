from tests.factory import base_spans, llm, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules

MB = 1024 * 1024
IMG = {"app.input.images": 4, "app.input.image_max_bytes": 11 * MB}


def test_fires_on_timeout_without_first_token_with_images():
    t = tr(*base_spans(125), llm(2, 122, out=None, attrs=IMG, error=True, msg="LLM stream timeout: no chunk for 120s"))
    [c] = only(run_rules(t, Baseline({}), []), "R7")
    assert c.message == "모델 첫 응답 없음 2분 0초, 입력 이미지 4장(최대 11MB)"


def test_does_not_fire_when_first_token_arrived():
    t = tr(*base_spans(125), llm(2, 122, ft=3, attrs=IMG, error=True, msg="timeout"))
    assert only(run_rules(t, Baseline({}), []), "R7") == []


def test_fires_without_images_and_omits_image_text():
    t = tr(*base_spans(125), llm(2, 122, out=None, error=True, msg="ReadTimeout"))
    [c] = only(run_rules(t, Baseline({}), []), "R7")
    assert c.message == "모델 첫 응답 없음 2분 0초"
    assert c.evidence["images"] is None


def test_does_not_fire_for_other_errors():
    t = tr(*base_spans(125), llm(2, 122, out=None, attrs=IMG, error=True, msg="500 internal"))
    assert only(run_rules(t, Baseline({}), []), "R7") == []
