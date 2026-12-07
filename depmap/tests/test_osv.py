"""OSV 공지와 설치 버전 대조."""
import io
import json
import zipfile

from depmap.osv import affected, load_advisories, match


def adv(id, name, events, aliases=(), versions=(), withdrawn=None, severity=None):
    d = {"id": id, "aliases": list(aliases), "summary": f"{id} 요약", "modified": "2026-12-01T00:00:00Z",
         "affected": [{"package": {"ecosystem": "PyPI", "name": name},
                       "ranges": [{"type": "ECOSYSTEM", "events": events}], "versions": list(versions)}]}
    if withdrawn:
        d["withdrawn"] = withdrawn
    if severity:
        d["database_specific"] = {"severity": severity}
    return d


def make_zip(tmp_path, records):
    p = tmp_path / "all.zip"
    with zipfile.ZipFile(p, "w") as z:
        for r in records:
            z.writestr(f"{r['id']}.json", json.dumps(r))
    return p


def test_affected_ranges():
    events = [{"introduced": "0"}, {"fixed": "3.14.4"}]
    assert affected(events, [], "3.13.2") is True
    assert affected(events, [], "3.14.4") is False
    assert affected([{"introduced": "2.0"}, {"last_affected": "2.5"}], [], "2.5") is True
    assert affected([{"introduced": "2.0"}, {"last_affected": "2.5"}], [], "2.6") is False
    assert affected([{"introduced": "2.0"}], [], "1.9") is False
    assert affected([], ["1.0"], "1.0") is True


def test_unparseable_version_is_unknown():
    assert affected([{"introduced": "0"}, {"fixed": "1.0"}], [], "not-a-version") is None


def test_match_dedupes_aliases_and_reports_fix(tmp_path):
    z = make_zip(tmp_path, [
        adv("GHSA-aaaa", "aiohttp", [{"introduced": "0"}, {"fixed": "3.14.4"}], aliases=["CVE-1", "PYSEC-1"], severity="HIGH"),
        adv("PYSEC-1", "aiohttp", [{"introduced": "0"}, {"fixed": "3.14.4"}], aliases=["CVE-1"]),
        adv("GHSA-bbbb", "aiohttp", [{"introduced": "0"}, {"fixed": "3.13.0"}]),
        adv("GHSA-cccc", "aiohttp", [{"introduced": "0"}, {"fixed": "9"}], withdrawn="2026-11-01T00:00:00Z"),
        adv("GHSA-dddd", "Py_JWT", [{"introduced": "0"}, {"fixed": "2.15.0"}]),
    ])
    db = load_advisories(z)
    found = match(db, "aiohttp", "3.13.2")
    assert len(found) == 1                                 # 같은 취약점 두 건은 한 건으로, 고쳐진 것·철회된 것은 빠진다
    f = found[0]
    assert set(f.ids) == {"GHSA-aaaa", "PYSEC-1", "CVE-1"}
    assert f.fixed == "3.14.4" and f.severity == "HIGH"
    assert match(db, "py-jwt", "2.10.1")                   # 이름은 정규화해서 맞춘다


def test_malicious_package_kind(tmp_path):
    z = make_zip(tmp_path, [adv("MAL-2026-1", "evilpkg", [{"introduced": "0"}])])
    (f,) = match(load_advisories(z), "evilpkg", "1.0")
    assert f.malicious and f.fixed is None
