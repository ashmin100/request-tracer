"""import 위치 찾기와 import 이름→배포 이름 대응."""

from depmap.imports import ImportSite, find_imports, map_to_distributions

SRC = '''
import os, yaml
import PIL.Image as Image
from yarl import URL
from . import local
from .sibling import thing
from services.common import helper

def f():
    import jwt
    try:
        import ujson
    except ImportError:
        pass
'''


def test_find_imports_top_level_names_with_lines():
    sites = find_imports({"a/b.py": SRC}, local_names={"services"})
    got = {(s.module, s.line) for s in sites}
    assert ("yaml", 2) in got and ("os", 2) in got
    assert ("PIL", 3) in got
    assert ("yarl", 4) in got
    assert ("jwt", 10) in got and ("ujson", 12) in got
    # 상대 import 와 저장소 안 모듈은 빼낸다
    assert not any(s.module in ("services", "local", "sibling", "thing") for s in sites)


def test_syntax_error_file_is_reported_not_raised():
    sites = find_imports({"bad.py": "def (:\n", "ok.py": "import yaml\n"}, local_names=set())
    assert [s.module for s in sites] == ["yaml"]


def test_map_to_distributions_canonicalizes():
    sites = [ImportSite("PIL", "x.py", 1), ImportSite("yaml", "x.py", 2), ImportSite("os", "x.py", 3)]
    owners = {"PIL": ["Pillow"], "yaml": ["PyYAML"]}
    by_dist = map_to_distributions(sites, owners)
    assert [s.path for s in by_dist["pillow"]] == ["x.py"]
    assert "pyyaml" in by_dist
    assert "os" not in by_dist   # 표준 라이브러리는 배포가 없다


def test_shared_namespace_resolves_by_submodule():
    # google 처럼 여러 배포가 같은 최상위 이름을 나눠 쓰면, 하위 모듈 이름으로 주인을 가린다
    src = "import google.genai\nfrom google.protobuf import message\nfrom google import auth\nimport google\n"
    sites = find_imports({"x.py": src}, local_names=set())
    owners = {"google": ["google-genai", "protobuf", "google-auth"],
              "google.genai": ["google-genai"], "google.protobuf": ["protobuf"], "google.auth": ["google-auth"]}
    by_dist = map_to_distributions(sites, owners)
    assert [s.line for s in by_dist["google-genai"]] == [1, 4]      # 4행 import google 은 가릴 수 없어 모두에 붙는다
    assert [s.line for s in by_dist["protobuf"]] == [2, 4]
    assert [s.line for s in by_dist["google-auth"]] == [3, 4]
    assert {s.module for s in sites} == {"google"}                  # 화면에 보이는 이름은 그대로 최상위
