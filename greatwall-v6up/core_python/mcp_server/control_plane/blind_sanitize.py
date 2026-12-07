"""双盲沙箱与论文胶囊超窄精确脱敏引擎（零误杀源码标识符 · 精准堵死真实系统 ID 泄密）。"""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Iterable

# 超窄系统内部 ID 正则：仅匹配真实生成的系统节点/学派/会话/分支标识，绝不误杀 session_exit 等代码标识符
_SENSITIVE_COMMENT_RE = re.compile(
    r"(?:"
    r"\bnode_[a-z0-9]+_[0-9a-f]{8}\b"
    r"|\bfam_[a-zA-Z0-9_-]+\b"
    r"|\bgw-(?:exp|comp|chair|chief|ver|surv|chron|works)-[a-zA-Z0-9_-]+\b"
    r"|\b(?:branch|family)_[a-z0-9]+_[0-9a-f]{6,}\b"
    r"|\b(?:explorer|author)_[a-z0-9]+_[0-9a-f]{6,}\b"
    r")"
)

# 双盲脱敏纯叙述文档（.md / .txt，排除 .sha256）
BLIND_DOC_SANITIZE_EXTS: frozenset[str] = frozenset({".md", ".txt"})

# 双盲脱敏结构化数据文档（.json / .jsonl / .ndjson / .yaml / .yml / .csv）：仅精准脱敏真实系统 ID，严格保持语法与数值完整
# 可执行代码（.py / .lean / .sh 等）与校验文件（.sha256）保持 100% 字节不可变！
BLIND_STRUCTURED_SANITIZE_EXTS: frozenset[str] = frozenset({".json", ".jsonl", ".ndjson", ".yaml", ".yml", ".csv"})


def collect_db_sensitive_ids(conn: sqlite3.Connection | None) -> tuple[str, ...]:
    """收集当前库中真实存在的节点/学派/分支/伴随会话 ID（按长度降序，用于精确脱敏）。"""
    if conn is None:
        return ()
    tokens: set[str] = set()
    try:
        for r in conn.execute("SELECT family_id FROM method_families").fetchall():
            val = str(r["family_id"] or "").strip()
            if len(val) >= 5:
                tokens.add(val)
    except Exception:
        pass
    try:
        for r in conn.execute(
            "SELECT node_id, branch_id, companion_session_id FROM lineage_nodes"
        ).fetchall():
            for col in ("node_id", "branch_id", "companion_session_id"):
                val = str(r[col] or "").strip()
                if len(val) >= 6:
                    tokens.add(val)
    except Exception:
        pass
    try:
        for r in conn.execute(
            "SELECT author_node_id, author_family_id FROM internal_research_ledger"
        ).fetchall():
            for col in ("author_node_id", "author_family_id"):
                val = str(r[col] or "").strip()
                if len(val) >= 5:
                    tokens.add(val)
    except Exception:
        pass
    try:
        for r in conn.execute(
            "SELECT source_node_id, origin_research_node_id FROM review_queue"
        ).fetchall():
            for col in ("source_node_id", "origin_research_node_id"):
                val = str(r[col] or "").strip()
                if len(val) >= 6:
                    tokens.add(val)
    except Exception:
        pass
    return tuple(sorted(tokens, key=len, reverse=True))


def _compile_literal_pattern(ids: Iterable[str]) -> re.Pattern[str] | None:
    clean = [s for s in ids if len(s) >= 5]
    if not clean:
        return None
    escaped = "|".join(re.escape(s) for s in clean)
    return re.compile(rf"(?<![A-Za-z0-9_])(?:{escaped})(?![A-Za-z0-9_])")


def sanitize_blind_text(
    text: str,
    *,
    conn: sqlite3.Connection | None = None,
    extra_ids: Iterable[str] | None = None,
) -> tuple[str, int]:
    """对叙述性文本执行超窄精确系统 ID 脱敏，返回 `(脱敏后文本, 命中替换次数)`。"""
    src = str(text or "")
    if not src:
        return "", 0
    out, hits = _SENSITIVE_COMMENT_RE.subn("<REDACTED_ID>", src)
    ids = tuple(extra_ids) if extra_ids is not None else collect_db_sensitive_ids(conn)
    lit_re = _compile_literal_pattern(ids)
    if lit_re is not None:
        out, lit_hits = lit_re.subn("<REDACTED_ID>", out)
        hits += lit_hits
    return out, hits


def sanitize_blind_str(
    text: str,
    *,
    conn: sqlite3.Connection | None = None,
    extra_ids: Iterable[str] | None = None,
) -> str:
    """快捷返回脱敏字符串。"""
    return sanitize_blind_text(text, conn=conn, extra_ids=extra_ids)[0]


def _sanitize_json_value(obj: Any, *, extra_ids: tuple[str, ...]) -> tuple[Any, int]:
    if isinstance(obj, str):
        return sanitize_blind_text(obj, extra_ids=extra_ids)
    if isinstance(obj, list):
        total = 0
        out_list = []
        for item in obj:
            cleaned, h = _sanitize_json_value(item, extra_ids=extra_ids)
            total += h
            out_list.append(cleaned)
        return out_list, total
    if isinstance(obj, dict):
        total = 0
        out_dict = {}
        for k, v in obj.items():
            ck = k
            if isinstance(k, str):
                ck, kh = sanitize_blind_text(k, extra_ids=extra_ids)
                total += kh
            cv, vh = _sanitize_json_value(v, extra_ids=extra_ids)
            total += vh
            out_dict[ck] = cv
        return out_dict, total
    return obj, 0


def sanitize_blind_structured_text(
    text: str,
    ext: str,
    *,
    conn: sqlite3.Connection | None = None,
    extra_ids: Iterable[str] | None = None,
) -> tuple[str, int]:
    """对 .json / .yaml / .yml / .csv 执行语法安全的精准系统 ID 脱敏。"""
    src = str(text or "")
    if not src:
        return "", 0
    ids = tuple(extra_ids) if extra_ids is not None else collect_db_sensitive_ids(conn)
    ext_l = str(ext or "").lower()
    if ext_l == ".json":
        try:
            parsed = json.loads(src)
            cleaned, hits = _sanitize_json_value(parsed, extra_ids=ids)
            if hits == 0:
                return src, 0
            return json.dumps(cleaned, ensure_ascii=False, indent=2), hits
        except ValueError:
            # 非严格 JSON 时降级为纯文本精准系统 ID 替换
            return sanitize_blind_text(src, extra_ids=ids)
    if ext_l in (".jsonl", ".ndjson"):
        total_hits = 0
        out_lines: list[str] = []
        for raw_line in src.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                out_lines.append(raw_line)
                continue
            try:
                parsed_line = json.loads(stripped)
                cleaned_line, line_hits = _sanitize_json_value(parsed_line, extra_ids=ids)
                total_hits += line_hits
                out_lines.append(json.dumps(cleaned_line, ensure_ascii=False) if line_hits > 0 else raw_line)
            except ValueError:
                cleaned_txt, line_hits = sanitize_blind_text(raw_line, extra_ids=ids)
                total_hits += line_hits
                out_lines.append(cleaned_txt)
        if total_hits == 0:
            return src, 0
        suffix = "\n" if src.endswith("\n") else ""
        return "\n".join(out_lines) + suffix, total_hits
    return sanitize_blind_text(src, extra_ids=ids)
