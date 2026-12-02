import pytest

from tracer.spans import fmt_dur


@pytest.mark.parametrize("seconds, text", [
    (0.0039, "3.9ms"), (0.0, "0.0ms"), (0.9994, "999.4ms"), (1.0, "1.00초"), (1.234, "1.23초"),
    (59.99, "59.99초"), (59.996, "1분 0초"), (60, "1분 0초"), (152.4, "2분 32초"),
])
def test_fmt_dur(seconds, text):
    assert fmt_dur(seconds) == text
