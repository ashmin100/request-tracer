"""uv.lock 읽기와 역추적 — 작은 가짜 잠금 파일로 경우별 동작을 확인한다."""
from depmap.lock import LINUX_X86_64, parse_lock

LOCK = '''
version = 1
revision = 3
requires-python = "==3.11.*"

[[package]]
name = "app"
version = "0.1.0"
source = { virtual = "." }
dependencies = [
    { name = "aiohttp" },
    { name = "yarl" },
    { name = "maconly", marker = "sys_platform == 'darwin'" },
    { name = "kit", extra = ["extra1"] },
    { name = "torch", version = "2.0", source = { registry = "https://x" }, marker = "sys_platform == 'darwin'" },
    { name = "torch", version = "2.0+cpu", source = { registry = "https://x" }, marker = "sys_platform != 'darwin'" },
]

[package.dev-dependencies]
dev = [{ name = "pytest" }]

[package.metadata]
requires-dist = [
    { name = "aiohttp", specifier = "==3.13.2" },
    { name = "yarl", specifier = "==1.22.0" },
    { name = "maconly", marker = "sys_platform == 'darwin'" },
    { name = "kit", extras = ["extra1"], specifier = ">=1" },
    { name = "torch", specifier = ">=2" },
]

[package.metadata.requires-dev]
dev = [{ name = "pytest", specifier = ">=8" }]

[[package]]
name = "aiohttp"
version = "3.13.2"
source = { registry = "https://pypi.org/simple" }
dependencies = [{ name = "yarl" }]

[[package]]
name = "yarl"
version = "1.22.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "maconly"
version = "1.0"
source = { registry = "https://pypi.org/simple" }
dependencies = [{ name = "macdep" }]

[[package]]
name = "macdep"
version = "1.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "kit"
version = "1.0"
source = { registry = "https://pypi.org/simple" }

[package.optional-dependencies]
extra1 = [{ name = "kitplus" }]
extra2 = [{ name = "unused" }]

[[package]]
name = "kitplus"
version = "1.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "unused"
version = "1.0"
source = { registry = "https://pypi.org/simple" }

[[package]]
name = "torch"
version = "2.0"
source = { registry = "https://x" }

[[package]]
name = "torch"
version = "2.0+cpu"
source = { registry = "https://x" }

[[package]]
name = "pytest"
version = "8.0"
source = { registry = "https://pypi.org/simple" }
'''


def g():
    return parse_lock(LOCK)


def test_root_and_constraints():
    lock = g()
    assert lock.root.name == "app"
    assert lock.root_constraints["yarl"].specifier == "==1.22.0"
    assert lock.root_constraints["pytest"].group == "dev"


def test_parents_direct_and_transitive():
    parents = {e.parent.name for e in g().parents_of("yarl")}
    assert parents == {"app", "aiohttp"}


def test_versions_disambiguated_by_lock_entry():
    lock = g()
    torch = sorted(n.version for n in lock.nodes_named("torch"))
    assert torch == ["2.0", "2.0+cpu"]
    assert {e.parent.name for e in lock.parents_of("torch")} == {"app"}


def test_extra_edges_belong_to_the_extra():
    lock = g()
    (edge,) = lock.parents_of("kitplus")
    assert edge.parent.name == "kit" and edge.extra == "extra1"


def test_linux_applicability():
    reach = g().reachable(LINUX_X86_64)
    names = {n.name: n for n in reach}
    assert "maconly" not in names and "macdep" not in names
    assert "kitplus" in names            # 요청된 extra 는 따라간다
    assert "unused" not in names         # 요청되지 않은 extra 는 따라가지 않는다
    assert {n.version for n in reach if n.name == "torch"} == {"2.0+cpu"}


def test_dev_scope():
    lock = g()
    assert lock.scope("pytest", LINUX_X86_64) == "dev"
    assert lock.scope("yarl", LINUX_X86_64) == "runtime"
    assert lock.scope("macdep", LINUX_X86_64) is None


def test_edge_count_includes_extras_and_groups():
    # app 6 + dev 1 + aiohttp 1 + maconly 1 + kit extra 2
    assert len(g().edges) == 11
