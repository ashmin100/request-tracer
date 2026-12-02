"""스킬 가져오기: GitHub 공개 저장소(API·raw 로 읽기만), zip 업로드. 상한·경로 조작·압축 폭탄 방지."""

import io
import json
import zipfile

import httpx
import pytest

from tracer.skills.fetch import FetchError, from_github, from_zip, parse_github_url


def zbytes(entries: dict[str, bytes], compression=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        for name, data in entries.items():
            info = zipfile.ZipInfo("placeholder")
            info.filename = name  # 공격 zip 처럼 이름을 정리하지 않고 그대로 넣는다
            info.compress_type = compression
            z.writestr(info, data)
    return buf.getvalue()


@pytest.mark.parametrize("url, expected", [
    ("https://github.com/acme/skills", ("acme", "skills", None, "")),
    ("https://github.com/acme/skills/", ("acme", "skills", None, "")),
    ("https://github.com/acme/skills.git", ("acme", "skills", None, "")),
    ("https://github.com/acme/skills/tree/main/skills/pdf", ("acme", "skills", "main", "skills/pdf")),
    ("https://github.com/acme/skills/blob/v1/skills/pdf/SKILL.md", ("acme", "skills", "v1", "skills/pdf/SKILL.md")),
])
def test_parse_github_url(url, expected):
    assert parse_github_url(url) == expected


@pytest.mark.parametrize("url", [
    "http://github.com/acme/skills", "https://gitlab.com/acme/skills", "https://github.com/acme",
    "https://github.com.evil.example/acme/x", "https://user:pw@github.com/acme/x", "file:///etc/passwd",
    "https://github.com/acme/skills/tree/main/../../x",
])
def test_bad_urls_rejected(url):
    with pytest.raises(FetchError) as e:
        parse_github_url(url)
    assert e.value.status == 400


def gh_handler(tree, contents, repo_status=200):
    def handler(req: httpx.Request) -> httpx.Response:
        assert "authorization" not in {k.lower() for k in req.headers}  # 토큰 없이
        if req.url.host == "api.github.com" and req.url.path == "/repos/acme/skills":
            return httpx.Response(repo_status, json={"default_branch": "main"})
        if req.url.host == "api.github.com" and req.url.path.startswith("/repos/acme/skills/git/trees/"):
            return httpx.Response(200, json={"tree": tree, "truncated": False})
        if req.url.host == "raw.githubusercontent.com":
            path = req.url.path.split("/main/", 1)[1]
            return httpx.Response(200, content=contents[path])
        raise AssertionError(f"예상 밖 요청 {req.url}")
    return httpx.MockTransport(handler)


async def test_from_github_reads_text_files_under_path():
    tree = [{"path": "skills/pdf/SKILL.md", "type": "blob", "size": 20},
            {"path": "skills/pdf/run.sh", "type": "blob", "size": 10},
            {"path": "skills/pdf/logo.png", "type": "blob", "size": 99},
            {"path": "skills/other/SKILL.md", "type": "blob", "size": 5},
            {"path": "skills/pdf", "type": "tree"}]
    contents = {"skills/pdf/SKILL.md": b"---\nname: pdf\n---\n", "skills/pdf/run.sh": b"echo hi\n"}
    files, source = await from_github("https://github.com/acme/skills/tree/main/skills/pdf",
                                      transport=gh_handler(tree, contents))
    assert sorted(files) == ["skills/pdf/SKILL.md", "skills/pdf/run.sh"]
    assert source == "github.com/acme/skills@main/skills/pdf"


async def test_private_or_missing_repo_is_404():
    with pytest.raises(FetchError) as e:
        await from_github("https://github.com/acme/skills", transport=gh_handler([], {}, repo_status=404))
    assert e.value.status == 404 and "비공개" in e.value.message


async def test_too_many_files_or_bytes_is_413():
    many = [{"path": f"f{i}.md", "type": "blob", "size": 1} for i in range(501)]
    with pytest.raises(FetchError) as e:
        await from_github("https://github.com/acme/skills", transport=gh_handler(many, {}))
    assert e.value.status == 413
    big = [{"path": "a.md", "type": "blob", "size": 11 * 1024 * 1024}]
    with pytest.raises(FetchError) as e:
        await from_github("https://github.com/acme/skills", transport=gh_handler(big, {}))
    assert e.value.status == 413


def test_from_zip_reads_text_files_only():
    data = zbytes({"my-skill/SKILL.md": b"---\nname: x\n---\n", "my-skill/run.sh": b"echo\n", "my-skill/a.png": b"x"})
    files = from_zip(data)
    assert sorted(files) == ["my-skill/SKILL.md", "my-skill/run.sh"]


@pytest.mark.parametrize("name", ["../evil.sh", "/etc/passwd", "a/../../b.sh", "C:\\x\\y.sh"])
def test_zip_slip_names_rejected(name):
    with pytest.raises(FetchError) as e:
        from_zip(zbytes({name: b"x"}))
    assert e.value.status == 422


def test_zip_bomb_rejected():
    bomb = zbytes({"a.md": b"0" * (12 * 1024 * 1024)})  # 압축하면 작지만 풀면 12MB
    assert len(bomb) < 100_000
    with pytest.raises(FetchError) as e:
        from_zip(bomb)
    assert e.value.status == 413


def test_zip_too_many_files_and_not_a_zip():
    with pytest.raises(FetchError) as e:
        from_zip(zbytes({f"f{i}.md": b"x" for i in range(501)}))
    assert e.value.status == 413
    with pytest.raises(FetchError) as e:
        from_zip(b"not a zip")
    assert e.value.status == 422


def test_snapshot_json_shape_example():
    # 추천 목록 파일 형식(다른 갈래가 만든다)을 읽을 수 있는지
    from tracer.skills.recommend import recommend

    snap = {"collected_at": "2026-12-02", "sources": ["s"], "categories": [{"id": "doc", "name_ko": "문서",
            "description_ko": "d"}], "items": [
        {"name": "pdf", "kind": "skill", "source_url": "u", "repo_url": "r", "publisher": "anthropic",
         "official": True, "installs": 50, "installs_source": "x", "stars": 1, "categories": ["doc"],
         "summary_ko": "PDF 읽기", "notes": ""},
        {"name": "xlsx", "kind": "skill", "source_url": "u", "repo_url": "r", "publisher": "anthropic",
         "official": True, "installs": 90, "installs_source": "x", "stars": 1, "categories": ["doc"],
         "summary_ko": "엑셀", "notes": ""},
        {"name": "lint", "kind": "plugin", "source_url": "u", "repo_url": "r", "publisher": "x", "official": False,
         "installs": None, "installs_source": None, "stars": 9, "categories": ["dev"], "summary_ko": "코드 검사",
         "notes": ""}]}
    out = recommend(snap, category="doc", q=None)
    assert [i["name"] for i in out["items"]] == ["xlsx", "pdf"]
    assert [i["name"] for i in recommend(snap, None, "검사")["items"]] == ["lint"]
    assert [i["name"] for i in recommend(snap, None, None)["items"]] == ["xlsx", "pdf", "lint"]
    assert json.dumps(out, ensure_ascii=False)
