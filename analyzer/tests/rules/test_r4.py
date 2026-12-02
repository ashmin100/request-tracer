from tests.factory import base_spans, sp, tr
from tests.rules.conftest import only
from tracer.baseline import Baseline
from tracer.rules import run_rules

MB = 1024 * 1024


def parse(a, b, size=None, ext="pptx"):
    attrs = {"app.file.ext": ext}
    if size is not None:
        attrs["app.file.bytes"] = size
    return sp(f"parse {ext}", a, b, id="p", parent="run", attrs=attrs)


def test_fires_over_absolute_10s():
    [c] = only(run_rules(tr(*base_spans(30), parse(6.4, 19.5, int(24.9 * MB))), Baseline({}), []), "R4")
    assert c.message == "파싱 13.10초 (24.9MB pptx)"


def test_fires_when_per_mb_3x_baseline():
    b = Baseline({"parse_s_per_mb:pptx": [0.17] * 5})
    [c] = only(run_rules(tr(*base_spans(30), parse(1, 7, 10 * MB)), b, []), "R4")
    assert c.message == "파싱 6.00초 (10.0MB pptx)"
    assert c.evidence["baseline_s_per_mb"] == 0.17


def test_does_not_fire_normal_speed():
    b = Baseline({"parse_s_per_mb:pptx": [0.17] * 5})
    assert only(run_rules(tr(*base_spans(30), parse(1, 2.5, 10 * MB)), b, []), "R4") == []


def test_without_size_only_absolute_rule():
    assert only(run_rules(tr(*base_spans(30), parse(1, 7)), Baseline({}), []), "R4") == []
    [c] = only(run_rules(tr(*base_spans(30), parse(1, 13)), Baseline({}), []), "R4")
    assert c.message == "파싱 12.00초 (pptx)"


def test_image_extract_is_not_parse():
    t = tr(*base_spans(30), sp("image.extract", 1, 20, parent="run",
                               attrs={"app.file.ext": "png", "app.file.bytes": 30 * MB}))
    assert only(run_rules(t, Baseline({}), []), "R4") == []
