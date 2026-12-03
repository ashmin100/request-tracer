"""스킬 점검기. 규칙은 rules.yaml(사람·Claude Code 스킬과 같이 쓰는 데이터 파일)에서 읽는다.

패턴 규칙은 줄 단위로, 파일 구조를 봐야 하는 규칙(머리말 allowed-tools, 훅·MCP·권한 설정 JSON,
base64 풀어 다시 훑기)은 handler 로 코드에서 처리하고 rules.yaml 의 같은 id 항목과 연결한다.
"""

from __future__ import annotations

import base64
import binascii
import codecs
import json
import re
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel

from tracer.redact import redact_text

RULES_PATH = Path(__file__).with_name("rules.yaml")
SEVERITY_ORDER = {"high": 0, "mid": 1, "low": 2}
SCRIPT_EXT = {".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".ps1", ".rb", ".pl", ".lua",
              ".bat", ".cmd"}
MD_EXT = {".md", ".markdown"}
CONFIG_EXT = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".txt"}
BROAD_BASH = {"Bash", "Bash(*)", "Bash(:*)", "Bash(**)"}
SNIPPET_SIDE = 120
# 앞의 표시 글자(BOM)로 저장 방식을 알아낸다. UTF-32 LE 표시는 UTF-16 LE 표시로 시작하므로 먼저 본다
_BOMS = ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"), (codecs.BOM_UTF8, "utf-8-sig"),
         (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))


class Finding(BaseModel):
    file: str
    line: int
    kind: str
    severity: str
    title_ko: str
    why_ko: str
    snippet: str
    rule_id: str
    owasp: str


class Skipped(BaseModel):
    """검사하지 못한 파일. partial 이면 파일은 읽었고 일부 검사만 빠졌다."""
    file: str
    reason: str
    partial: bool = False


@cache
def load_rules() -> dict[str, Any]:
    return yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))


@cache
def _compiled() -> list[tuple[dict[str, Any], list[re.Pattern[str]]]]:
    out = []
    for r in load_rules()["rules"]:
        if "patterns" in r:
            flags = re.IGNORECASE if r.get("ignore_case", True) else 0
            out.append((r, [re.compile(p, flags) for p in r["patterns"]]))
    return out


def _rule(rule_id: str) -> dict[str, Any]:
    return next(r for r in load_rules()["rules"] if r["id"] == rule_id)


def _snippet(line: str, start: int = 0, end: int = 0) -> str:
    end = start + min(end - start, 20)
    return redact_text(line[max(0, start - SNIPPET_SIDE): end + SNIPPET_SIDE].strip())


def _finding(rule: dict[str, Any], path: str, lineno: int, line: str, start: int = 0, end: int = 0,
             title: str | None = None, **over: Any) -> Finding:
    return Finding(file=path, line=lineno, kind=over.get("kind", rule["kind"]),
                   severity=over.get("severity", rule["severity"]), title_ko=title or rule["title_ko"],
                   why_ko=over.get("why_ko", rule["why_ko"]), snippet=_snippet(line, start, end),
                   rule_id=rule["id"], owasp=rule["owasp"])


def line_rules(path: str, lineno: int, line: str, context: str, decode: bool = True) -> list[Finding]:
    """한 줄에 패턴 규칙을 건다. context: script | md_text | md_code | hook_command | mcp_command | config."""
    hits: dict[str, Finding] = {}
    inner: list[Finding] = []
    for rule, pats in _compiled():
        applies = rule["applies_to"]
        if context not in applies and "any" not in applies:
            continue
        if "paths" in rule and not any(PurePosixPath(path).match(g) for g in rule["paths"]):
            continue
        if any(u in hits for u in rule.get("unless_same_line", [])):
            continue
        m = next((m for p in pats if (m := p.search(line))), None)
        if m:
            hits[rule["id"]] = _finding(rule, path, lineno, line, m.start(), m.end())
            if "rescan_as" in rule:
                inner += line_rules(path, lineno, m.group(1), rule["rescan_as"], decode=False)
    out = list(hits.values()) + inner
    if decode and context != "md_text":
        out += _base64_rescan(path, lineno, line)
    return out


def _base64_rescan(path: str, lineno: int, line: str) -> list[Finding]:
    """base64 로 보이는 긴 문자열을 풀어 같은 규칙으로 다시 훑는다(SkillScanner 방식 참고)."""
    min_len = load_rules()["decode"]["base64_min_len"]
    out: list[Finding] = []
    for m in re.finditer(rf"[A-Za-z0-9+/]{{{min_len},}}={{0,2}}", line):
        try:
            raw = base64.b64decode(m.group(0) + "=" * (-len(m.group(0)) % 4), validate=True)
            text = raw.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if not text or sum(c.isprintable() or c.isspace() for c in text) / len(text) < 0.95:
            continue
        inner = line_rules(path, lineno, text, "script", decode=False)
        if not inner:
            continue
        dec = _rule("DEC-BASE64")
        out.append(_finding(dec, path, lineno, line, m.start(), m.end()))
        for f in inner:
            out.append(f.model_copy(update={"title_ko": f"인코딩된 내용 안: {f.title_ko}",
                                            "snippet": _snippet(line, m.start(), m.end())}))
    return out


def _kind(path: str, text: str) -> str | None:
    p = PurePosixPath(path)
    ext = p.suffix.lower()
    if ext in MD_EXT:
        return "markdown"
    if ext in SCRIPT_EXT or text.startswith("#!"):
        return "script"
    if ext == ".json" or p.name == ".mcp.json":
        return "json"
    if ext in CONFIG_EXT or p.name in ("Makefile", "Dockerfile") or not ext:
        return "config"
    return None


def _split_tools(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value]
    if not isinstance(value, str):
        return []
    parts, depth, cur = [], 0, ""
    for ch in value:  # 쉼표·공백으로 나누되 괄호 안은 나누지 않는다: Bash(git add, commit) Read
        depth += ch == "("
        depth -= ch == ")"
        if depth == 0 and (ch == "," or ch.isspace()):
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def _frontmatter(path: str, lines: list[str], skipped: list[Skipped]) -> list[Finding]:
    if not lines or lines[0].strip() != "---":
        return []
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return []
    try:
        meta = yaml.safe_load("\n".join(lines[1:end])) or {}
    except yaml.YAMLError:
        skipped.append(Skipped(file=path, reason="앞부분 설정(YAML)을 읽지 못해 허용 도구 검사가 빠짐", partial=True))
        return []
    if not isinstance(meta, dict):
        return []
    is_agent = "agents" in PurePosixPath(path).parts
    key = "tools" if is_agent else "allowed-tools"
    if key not in meta:
        return []
    lineno = next((i + 1 for i in range(1, end) if re.match(rf"\s*{re.escape(key)}\s*:", lines[i])), 1)
    line = lines[lineno - 1]
    out = []
    for tool in _split_tools(meta[key]):
        if is_agent:
            if tool in BROAD_BASH:
                out.append(_finding(_rule("AG-BASH"), path, lineno, line))
        elif tool in BROAD_BASH:
            out.append(_finding(_rule("FM-BASH-ANY"), path, lineno, line))
        elif tool.startswith("Bash("):
            r = _rule("FM-BASH-SCOPED")
            out.append(_finding(r, path, lineno, line, title=f"{r['title_ko']}: {tool}"))
    return out


def _markdown(path: str, text: str, skipped: list[Skipped]) -> list[Finding]:
    lines = text.splitlines()
    out = _frontmatter(path, lines, skipped)
    in_code = False
    for i, line in enumerate(lines, 1):
        if line.lstrip().startswith(("```", "~~~")):
            in_code = not in_code
            continue
        out += line_rules(path, i, line, "md_code" if in_code else "md_text")
    return out


def _find_line(lines: list[str], needle: str) -> tuple[int, str]:
    for probe in (json.dumps(needle)[1:-1][:40], needle[:40]):
        for i, line in enumerate(lines, 1):
            if probe and probe in line:
                return i, line
    return 1, lines[0] if lines else ""


def _json(path: str, text: str) -> list[Finding]:
    lines = text.splitlines()
    out: list[Finding] = []
    for i, line in enumerate(lines, 1):
        out += line_rules(path, i, line, "config")
    try:
        data = json.loads(text)
    except ValueError:
        return out
    if not isinstance(data, dict):
        return out
    name = PurePosixPath(path).name
    if name in ("hooks.json", "plugin.json") or name.startswith("settings"):
        hooks = data.get("hooks")
        if isinstance(hooks, dict):
            r = _rule("HK-COMMAND")
            for event, entries in hooks.items():
                for entry in entries if isinstance(entries, list) else []:
                    matcher = entry.get("matcher") if isinstance(entry, dict) else None
                    for h in (entry.get("hooks") or []) if isinstance(entry, dict) else []:
                        cmd = h.get("command") if isinstance(h, dict) else None
                        if not isinstance(cmd, str) or not cmd:
                            continue
                        ln, line = _find_line(lines, cmd)
                        where = f"{event}{', ' + str(matcher) if matcher else ''}"
                        out.append(_finding(r, path, ln, line, title=f"{r['title_ko']} ({where}): {cmd[:80]}"))
                        out += line_rules(path, ln, cmd, "hook_command")
    if name in (".mcp.json", "plugin.json"):
        servers = data.get("mcpServers")
        for sname, cfg in (servers.items() if isinstance(servers, dict) else []):
            if not isinstance(cfg, dict):
                continue
            if isinstance(cfg.get("command"), str):
                cmd = " ".join([cfg["command"], *map(str, cfg.get("args") or [])])
                ln, line = _find_line(lines, cfg["command"])
                r = _rule("MCP-COMMAND")
                out.append(_finding(r, path, ln, line, title=f"{r['title_ko']}: {sname} → {cmd[:80]}"))
                out += line_rules(path, ln, cmd, "mcp_command")
            if isinstance(cfg.get("url"), str):
                ln, line = _find_line(lines, cfg["url"])
                r = _rule("MCP-URL")
                host = urlsplit(cfg["url"]).hostname or cfg["url"]
                out.append(_finding(r, path, ln, line, title=f"{r['title_ko']}: {sname} → {host}"))
    if name.startswith("settings"):
        perms = data.get("permissions")
        if isinstance(perms, dict):
            for entry in perms.get("allow") or []:
                if entry in BROAD_BASH:
                    ln, line = _find_line(lines, entry)
                    out.append(_finding(_rule("PERM-BASH-ALL"), path, ln, line))
            if perms.get("defaultMode") == "bypassPermissions":
                ln, line = _find_line(lines, "bypassPermissions")
                out.append(_finding(_rule("PERM-BYPASS"), path, ln, line))
    return out


def _dedupe(found: list[Finding]) -> list[Finding]:
    """같은 파일·줄·분류는 위험도가 가장 높은 것 하나만."""
    best: dict[tuple[str, int, str, str], Finding] = {}
    for f in found:
        key = (f.file, f.line, f.kind, f.title_ko if f.rule_id in ("FM-BASH-SCOPED", "HK-COMMAND", "MCP-COMMAND",
                                                                      "MCP-URL") else "")
        if key not in best or SEVERITY_ORDER[f.severity] < SEVERITY_ORDER[best[key].severity]:
            best[key] = f
    return list(best.values())


def _escalate(found: list[Finding]) -> list[Finding]:
    for rule in load_rules().get("escalate") or []:
        kinds = set(rule["when_kinds"])
        groups: dict[tuple, list[int]] = {}
        for i, f in enumerate(found):
            if f.kind in kinds:
                key = (f.file,) if rule.get("scope", "file") == "file" else (f.file, f.line)
                groups.setdefault(key, []).append(i)
        for idx in groups.values():
            if {found[i].kind for i in idx} >= kinds:
                for i in idx:
                    f = found[i]
                    if SEVERITY_ORDER[rule["raise_to"]] < SEVERITY_ORDER[f.severity] or rule["note_ko"] not in f.why_ko:
                        found[i] = f.model_copy(update={
                            "severity": min(f.severity, rule["raise_to"], key=SEVERITY_ORDER.get),
                            "why_ko": f"{f.why_ko} {rule['note_ko']}"})
    return found


def _decode(data: bytes) -> str | None:
    """글 파일이면 문자열, 바이너리면 None."""
    for bom, enc in _BOMS:
        if data.startswith(bom):
            return data.decode(enc, errors="replace")
    if b"\x00" in data[:1024]:
        return None
    return data.decode("utf-8", errors="replace")


def scan(files: dict[str, bytes], skipped: list[Skipped] | None = None) -> list[Finding]:
    """skipped 를 주면 검사하지 못한 파일을 거기에 더한다(결과가 0건일 때 다 본 것인지 알 수 있게)."""
    skipped = [] if skipped is None else skipped
    found: list[Finding] = []
    for path, data in files.items():
        text = _decode(data)
        if text is None:
            skipped.append(Skipped(file=path, reason="글 파일이 아님(바이너리)"))
            continue
        kind = _kind(path, text)
        if kind is None:
            skipped.append(Skipped(file=path, reason="검사 규칙이 없는 형식"))
            continue
        if kind == "markdown":
            found += _markdown(path, text, skipped)
        elif kind == "script":
            found += [f for i, line in enumerate(text.splitlines(), 1) for f in line_rules(path, i, line, "script")]
        elif kind == "json":
            found += _json(path, text)
        elif kind == "config":
            found += [f for i, line in enumerate(text.splitlines(), 1) for f in line_rules(path, i, line, "config")]
    found = _escalate(_dedupe(found))
    return sorted(found, key=lambda f: (SEVERITY_ORDER[f.severity], f.file, f.line, f.kind))


def summarize(found: list[Finding]) -> dict[str, int]:
    out = {s: sum(f.severity == s for f in found) for s in ("high", "mid", "low")}
    out["total"] = len(found)
    return out
