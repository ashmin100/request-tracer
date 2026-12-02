import pytest

from tracer.baseline import Baseline


@pytest.fixture
def empty_baseline():
    return Baseline({})


def only(causes, rule):
    return [c for c in causes if c.rule_id == rule]
