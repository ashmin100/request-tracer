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


def test_cvss_v3_vector_becomes_rating():
    from depmap.osv import _severity
    vec = lambda v: {"severity": [{"type": "CVSS_V3", "score": v}]}
    assert _severity(vec("CVSS:3.0/AV:L/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:H")) == "HIGH"        # 7.8
    assert _severity(vec("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")) == "CRITICAL"    # 9.8
    assert _severity(vec("CVSS:3.1/AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:N/A:N")) == "LOW"         # 3.1
    assert _severity(vec("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N")) == "MEDIUM"      # 6.1
    assert _severity({"database_specific": {"severity": "moderate"}, **vec("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H")}) == "MODERATE"
    assert _severity({"severity": [{"type": "CVSS_V4", "score": "CVSS:4.0/AV:N"}]}) is None   # 계산하지 않는 형식은 미상
    assert _severity({}) is None


def test_unknown_severity_still_ranks_above_no_finding():
    from depmap.snapshot import severity_rank
    assert severity_rank(None) == 1 and severity_rank("HIGH") == 3 and severity_rank("MEDIUM") == 2


def test_given_rating_wins_over_computed_in_alias_group(tmp_path):
    # GHSA 에 적힌 MODERATE 와, 같은 취약점 PYSEC 의 CVSS 벡터(계산하면 HIGH)가 묶이면 적힌 등급을 쓴다
    pysec = adv("PYSEC-9", "transformers", [{"introduced": "0"}, {"fixed": "5.0"}], aliases=["GHSA-zzzz"])
    pysec["severity"] = [{"type": "CVSS_V3", "score": "CVSS:3.0/AV:L/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:H"}]
    ghsa = adv("GHSA-zzzz", "transformers", [{"introduced": "0"}, {"fixed": "5.0"}], aliases=["PYSEC-9"], severity="MODERATE")
    for order in ([pysec, ghsa], [ghsa, pysec]):
        db = load_advisories(make_zip(tmp_path, order))
        [f] = match(db, "transformers", "4.57.1")
        assert f.severity == "MODERATE"
    db = load_advisories(make_zip(tmp_path, [pysec]))
    assert match(db, "transformers", "4.57.1")[0].severity == "HIGH"      # 적힌 등급이 없으면 계산한 등급
