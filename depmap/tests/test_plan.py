"""함께 올릴 묶음 계산 — 네트워크 없이 확인할 수 있는 부분."""
import tomllib

from depmap.lock import parse_lock
from depmap.plan import apply_targets, diff_locks, parse_failure, relax

PYPROJECT = '''[project]
name = "app"
version = "0.1.0"
dependencies = [
    "aiohttp==3.13.2",
    "yarl==1.22.0",
    "uvicorn[standard]==0.30.0",
    'torch>=2.5,<2.13; sys_platform != "darwin"',
    "requests>=2",
]

[tool.uv]
package = false
'''


def deps(text):
    return tomllib.loads(text)["project"]["dependencies"]


def test_apply_direct_target_replaces_specifier():
    out, upgrade = apply_targets(PYPROJECT, ["aiohttp==3.14.4", "uvicorn==0.31.0"])
    assert "aiohttp==3.14.4" in deps(out)
    assert "uvicorn[standard]==0.31.0" in deps(out)
    assert upgrade == ["aiohttp", "uvicorn"]


def test_apply_transitive_target_adds_constraint():
    out, upgrade = apply_targets(PYPROJECT, ["multidict>=6.9.1"])
    assert tomllib.loads(out)["tool"]["uv"]["constraint-dependencies"] == ["multidict>=6.9.1"]
    assert upgrade == ["multidict"]
    assert deps(out) == deps(PYPROJECT)


def test_relax_removes_upper_bound_keeps_marker_and_extras():
    out = relax(PYPROJECT, "torch")
    assert 'torch; sys_platform != "darwin"' in deps(out)
    out = relax(PYPROJECT, "uvicorn")
    assert "uvicorn[standard]" in deps(out)


UV_ERROR = """error: No solution found when resolving dependencies for split (markers: python_full_version == '3.11.*' and sys_platform == 'darwin')
  cause: Because aiohttp==3.14.4 depends on yarl>=1.25.1,<2.0 and your project depends on aiohttp==3.14.4, we can conclude that your project depends on yarl>=1.25.1,<2.0.
         And because your project depends on yarl==1.22.0, we can conclude that your project's requirements are unsatisfiable.
"""


def test_parse_failure_finds_pins_and_requirements():
    f = parse_failure(UV_ERROR)
    assert f.project_requires == {"aiohttp": "==3.14.4", "yarl": "==1.22.0"}
    assert ("aiohttp==3.14.4", "yarl>=1.25.1,<2.0") in f.requires


UV_ERROR_ALL_OF = """error: No solution found when resolving dependencies for split (markers: python_full_version == '3.11.*' and sys_platform == 'darwin')
  cause: Because all of:
             pandasai>=1.5.0,<=1.5.14
             pandasai>=2.1,<=2.3.2
             pandasai>=3.0.0b10
         depend on pillow>=10.1.0,<11.0.0 and pandasai==3.0.0b9 was yanked, we can conclude that all of:
             pandasai>=1.5.0,<=1.5.14
             pandasai>=3.0.0b4
         depend on pillow>=10.1.0,<11.0.0.
         And because all versions of pandasai-litellm depend on pandasai>=3.0.0b4, we can conclude that all versions of pandasai-litellm depend on pillow>=10.1.0,<11.0.0.
         And because your project depends on pandasai-litellm and pillow==13.0.0, we can conclude that your project's requirements are unsatisfiable.
"""


def test_parse_failure_reads_all_of_blocks_and_skips_conclusions():
    f = parse_failure(UV_ERROR_ALL_OF)
    assert ("pandasai>=3.0.0b10", "pillow>=10.1.0,<11.0.0") in f.requires
    assert ("pandasai-litellm", "pandasai>=3.0.0b4") in f.requires
    assert ("pandasai-litellm", "pillow>=10.1.0,<11.0.0") not in f.requires   # uv 가 끌어낸 결론
    assert f.project_requires == {"pandasai-litellm": "", "pillow": "==13.0.0"}


LOCK_A = '''version = 1
[[package]]
name = "app"
version = "0.1.0"
source = { virtual = "." }
dependencies = [{ name = "aiohttp" }, { name = "old" }]
[[package]]
name = "aiohttp"
version = "3.13.2"
source = { registry = "https://pypi.org/simple" }
[[package]]
name = "old"
version = "1.0"
source = { registry = "https://pypi.org/simple" }
'''
LOCK_B = LOCK_A.replace('"3.13.2"', '"3.14.4"').replace('name = "old"', 'name = "new"').replace('{ name = "old" }', '{ name = "new" }')


def test_diff_locks():
    d = diff_locks(parse_lock(LOCK_A), parse_lock(LOCK_B))
    assert d.changed == {"aiohttp": ("3.13.2", "3.14.4")}
    assert d.added == {"new": "1.0"} and d.removed == {"old": "1.0"}
