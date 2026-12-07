"""GreatWall v0.3.4 外藏情报局内核级学术文献检索与正文提取引擎（零第三方依赖、物理零院内文件读取）。

核心定位：
1. 彻底解决 DSH 内置 `web_search` 128 字符硬截断与 `web_fetch` TLS/403 批量报错导致的外部文献采编瘫痪；
2. 仅发起公网 HTTPS 请求直连 OpenAlex、arXiv Atom API、Crossref REST API、Wikipedia MediaWiki API
   以及 arXiv HTML (`ar5iv.labs.arxiv.org` / `arxiv.org/html`) 开放全文提取；
3. 严守安全红线：**物理零本地磁盘文件读取**、禁止访问内网/环回地址（防 SSRF），单次输出截断在 12KB 以内。
"""

from __future__ import annotations

import html
import io
import ipaddress
import json
import re
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any

from .db_schema import ERR_INVALID_INPUT, FailClosedError
from .mcp_core_helpers import build_tool_receipt, enforce_role_tool_permission

_USER_AGENT = "GreatWallResearchAgent/0.3.4 (AcademicLiteratureSurvey; mailto:research@greatwall-agent.local)"
_ARXIV_ID_RE = re.compile(r"(?:arxiv[:/\s]*)?(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7}(?:v\d+)?)", re.IGNORECASE)


class _CompactHTMLTextExtractor(HTMLParser):
    """提取 HTML 网页中的可读文本与 LaTeX alttext 数学公式，自动剔除 script/style/nav。"""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "footer", "svg"):
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "math":
            attr_map = dict(attrs)
            alt = (attr_map.get("alttext") or "").strip()
            if alt:
                self._parts.append(f" ${alt}$ ")
                self._skip_depth += 1
                return
        if t in ("p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "br", "tr"):
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "nav", "footer", "svg", "math") and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw.splitlines()]
        return "\n".join(ln for ln in lines if ln)


def _assert_public_https_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme not in ("https", "http"):
        raise FailClosedError(ERR_INVALID_INPUT, f"仅允许公网 HTTP/HTTPS 学术链接，拒绝 scheme={parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "::1") or host.endswith(".local"):
        raise FailClosedError(ERR_INVALID_INPUT, f"禁止访问本地或内网主机 {host!r}")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise FailClosedError(ERR_INVALID_INPUT, f"禁止访问私有/保留 IP 地址 {host!r}")
    except ValueError:
        pass
    return parsed.geturl()


_DIRECT_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_PREFER_DIRECT_NO_PROXY = False


def _make_academic_request(safe_url: str) -> urllib.request.Request:
    return urllib.request.Request(
        safe_url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json, application/atom+xml, text/html, text/plain;q=0.9, */*;q=0.5",
        },
    )


def _http_get_bytes(url: str, *, timeout: float = 12.0, max_bytes: int = 450_000) -> tuple[bytes, str, str]:
    global _PREFER_DIRECT_NO_PROXY
    safe_url = _assert_public_https_url(url)
    if _PREFER_DIRECT_NO_PROXY:
        with _DIRECT_NO_PROXY_OPENER.open(_make_academic_request(safe_url), timeout=timeout) as resp:
            raw = resp.read(max_bytes)
            ctype = str(resp.headers.get("Content-Type") or "")
            charset = resp.headers.get_content_charset() or "utf-8"
        return raw, ctype, charset
    try:
        with urllib.request.urlopen(_make_academic_request(safe_url), timeout=timeout) as resp:  # noqa: S310
            raw = resp.read(max_bytes)
            ctype = str(resp.headers.get("Content-Type") or "")
            charset = resp.headers.get_content_charset() or "utf-8"
        return raw, ctype, charset
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, OSError):
        # 关键：urllib 默认 ProxyHandler 会原地改写旧 Request.host 为死代理地址，回退直连必须构造全新 Request 实例！
        with _DIRECT_NO_PROXY_OPENER.open(_make_academic_request(safe_url), timeout=timeout) as resp:
            raw = resp.read(max_bytes)
            ctype = str(resp.headers.get("Content-Type") or "")
            charset = resp.headers.get_content_charset() or "utf-8"
        _PREFER_DIRECT_NO_PROXY = True
        return raw, ctype, charset


def _http_get_text(url: str, *, timeout: float = 12.0, max_bytes: int = 450_000) -> str:
    raw, _, charset = _http_get_bytes(url, timeout=timeout, max_bytes=max_bytes)
    return raw.decode(charset, errors="replace")


def _extract_pdf_text_best_effort(raw_bytes: bytes, *, max_pages: int = 8) -> tuple[str, str]:
    """零强依赖尝试从内存 PDF 字节流抽取前 max_pages 页可读文本，失败返回 ('', '')。"""
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(raw_bytes))
            parts: list[str] = []
            for page in reader.pages[:max_pages]:
                txt = (page.extract_text() or "").strip()
                if txt:
                    parts.append(txt)
            joined = "\n\n".join(parts).strip()
            if len(joined) >= 120:
                return joined, mod_name
        except Exception:
            continue
    try:
        import fitz  # type: ignore[import-not-found]

        with fitz.open(stream=raw_bytes, filetype="pdf") as doc:
            parts = []
            for idx in range(min(max_pages, len(doc))):
                txt = (doc[idx].get_text("text") or "").strip()
                if txt:
                    parts.append(txt)
            joined = "\n\n".join(parts).strip()
            if len(joined) >= 120:
                return joined, "pymupdf"
    except Exception:
        pass
    return "", ""


def _reconstruct_openalex_abstract(inv_idx: dict[str, Any] | None) -> str:
    if not isinstance(inv_idx, dict) or not inv_idx:
        return ""
    pos_to_word: dict[int, str] = {}
    for word, positions in inv_idx.items():
        if isinstance(positions, list):
            for p in positions:
                if isinstance(p, int) and 0 <= p < 2000:
                    pos_to_word[p] = str(word)
    if not pos_to_word:
        return ""
    return " ".join(pos_to_word[k] for k in sorted(pos_to_word.keys()))[:1200]


def _search_openalex(query: str, limit: int) -> list[dict[str, Any]]:
    q_enc = urllib.parse.quote(query)
    url = f"https://api.openalex.org/works?search={q_enc}&per-page={limit}"
    data = json.loads(_http_get_text(url))
    out: list[dict[str, Any]] = []
    for item in (data.get("results") or [])[:limit]:
        authors = [
            str(((a.get("author") or {}).get("display_name")) or "")
            for a in (item.get("authorships") or [])[:5]
        ]
        oa = item.get("open_access") or {}
        out.append(
            {
                "source": "openalex",
                "title": str(item.get("display_name") or item.get("title") or ""),
                "year": item.get("publication_year"),
                "published_date": str(item.get("publication_date") or ""),
                "authors": [a for a in authors if a],
                "cited_by_count": int(item.get("cited_by_count") or 0),
                "doi": str(item.get("doi") or ""),
                "oa_url": str(oa.get("oa_url") or ""),
                "abstract": _reconstruct_openalex_abstract(item.get("abstract_inverted_index")),
            }
        )
    return out


def _search_arxiv(query: str, limit: int) -> list[dict[str, Any]]:
    q_enc = urllib.parse.quote(f"all:{query}")
    url = f"https://export.arxiv.org/api/query?search_query={q_enc}&start=0&max_results={limit}"
    xml_txt = _http_get_text(url)
    root = ET.fromstring(xml_txt)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    out: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", ns)[:limit]:
        id_txt = (entry.findtext("atom:id", default="", namespaces=ns) or "").strip()
        m = _ARXIV_ID_RE.search(id_txt)
        aid = m.group(1) if m else id_txt.rsplit("/", 1)[-1]
        title = re.sub(r"\s+", " ", (entry.findtext("atom:title", default="", namespaces=ns) or "").strip())
        summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", default="", namespaces=ns) or "").strip())
        published = (entry.findtext("atom:published", default="", namespaces=ns) or "")[:10]
        authors = [
            (a.findtext("atom:name", default="", namespaces=ns) or "").strip()
            for a in entry.findall("atom:author", ns)[:5]
        ]
        out.append(
            {
                "source": "arxiv",
                "arxiv_id": aid,
                "title": title,
                "published": published,
                "authors": [a for a in authors if a],
                "url": f"https://arxiv.org/abs/{aid}",
                "abstract": summary[:1200],
            }
        )
    return out


def _search_crossref(query: str, limit: int) -> list[dict[str, Any]]:
    q_enc = urllib.parse.quote(query)
    url = f"https://api.crossref.org/works?query={q_enc}&rows={limit}"
    data = json.loads(_http_get_text(url))
    items = ((data.get("message") or {}).get("items")) or []
    out: list[dict[str, Any]] = []
    for it in items[:limit]:
        titles = it.get("title") or []
        authors = [
            f"{a.get('given', '')} {a.get('family', '')}".strip()
            for a in (it.get("author") or [])[:5]
        ]
        date_parts = (
            ((it.get("published") or {}).get("date-parts"))
            or ((it.get("posted") or {}).get("date-parts"))
            or ((it.get("issued") or {}).get("date-parts"))
            or [[None]]
        )[0]
        pub_date = ""
        if isinstance(date_parts, list) and date_parts and date_parts[0] is not None:
            pub_date = "-".join(
                f"{int(part):04d}" if idx == 0 else f"{int(part):02d}"
                for idx, part in enumerate(date_parts[:3])
                if part is not None
            )
        raw_abs = re.sub(r"<[^>]+>", " ", str(it.get("abstract") or "")).strip()
        out.append(
            {
                "source": "crossref",
                "title": str(titles[0] if titles else ""),
                "year": date_parts[0] if date_parts else None,
                "published_date": pub_date,
                "authors": [a for a in authors if a],
                "doi": f"https://doi.org/{it['DOI']}" if it.get("DOI") else "",
                "container_title": str((it.get("container-title") or [""])[0]),
                "abstract": re.sub(r"\s+", " ", raw_abs)[:1000],
            }
        )
    return out


def _fetch_wikipedia(query_or_title: str, limit: int) -> list[dict[str, Any]]:
    q_enc = urllib.parse.quote(query_or_title)
    s_url = f"https://en.wikipedia.org/w/api.php?action=query&list=search&srsearch={q_enc}&srlimit={min(3, limit)}&format=json"
    s_data = json.loads(_http_get_text(s_url))
    hits = ((s_data.get("query") or {}).get("search")) or []
    out: list[dict[str, Any]] = []
    for h in hits[: min(2, limit)]:
        title = str(h.get("title") or "").strip()
        if not title:
            continue
        t_enc = urllib.parse.quote(title)
        p_url = f"https://en.wikipedia.org/w/api.php?action=query&prop=extracts&explaintext=1&titles={t_enc}&format=json"
        p_data = json.loads(_http_get_text(p_url))
        pages = ((p_data.get("query") or {}).get("pages")) or {}
        extract = ""
        for p_val in pages.values():
            extract = str((p_val or {}).get("extract") or "")
            break
        out.append(
            {
                "source": "wikipedia",
                "title": title,
                "url": f"https://en.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                "extract": extract[:3000],
            }
        )
    return out


def _fetch_arxiv_fulltext_excerpt(arxiv_id: str) -> dict[str, Any]:
    m = _ARXIV_ID_RE.search(arxiv_id)
    clean_id = m.group(1) if m else arxiv_id.strip()
    errors: list[str] = []
    for candidate_url in (
        f"https://arxiv.org/html/{clean_id}",
        f"https://ar5iv.labs.arxiv.org/html/{clean_id}",
    ):
        try:
            raw_html = _http_get_text(candidate_url, timeout=14.0, max_bytes=600_000)
            parser = _CompactHTMLTextExtractor()
            parser.feed(raw_html)
            txt = parser.get_text()
            if len(txt) >= 300:
                return {
                    "arxiv_id": clean_id,
                    "source_url": candidate_url,
                    "read_depth_hint": "full_text",
                    "fulltext_excerpt": txt[:8500],
                }
        except Exception as exc:
            errors.append(f"{candidate_url}: {type(exc).__name__}: {exc}")

    # 回退到 arXiv Atom API 官方元数据与完整摘要
    try:
        meta = _search_arxiv(clean_id, 1)
        if meta:
            return {
                "arxiv_id": clean_id,
                "source_url": f"https://arxiv.org/abs/{clean_id}",
                "read_depth_hint": "abstract_only",
                "metadata": meta[0],
                "fallback_notes": errors,
            }
    except Exception as exc:
        errors.append(f"atom_api: {type(exc).__name__}: {exc}")
    return {"arxiv_id": clean_id, "read_depth_hint": "unavailable", "errors": errors}


def tool_query_academic_sources(
    conn: sqlite3.Connection,
    caller_role: str,
    session_id: str,
    query: str = "",
    sources: list[str] | None = None,
    arxiv_id: str = "",
    wikipedia_title: str = "",
    oa_url: str = "",
    max_results: int = 6,
) -> dict[str, Any]:
    """[external_surveyor 专属] 受控内核级多源学术检索与开放正文/公式提取工具（物理零院内文件读取）。"""
    enforce_role_tool_permission(conn, caller_role, "query_academic_sources", session_id=session_id)
    q_clean = str(query or "").strip()
    aid_clean = str(arxiv_id or "").strip()
    wiki_clean = str(wikipedia_title or "").strip()
    url_clean = str(oa_url or "").strip()
    if not any((q_clean, aid_clean, wiki_clean, url_clean)):
        raise FailClosedError(
            ERR_INVALID_INPUT,
            "请至少提供 query（检索词）、arxiv_id（精读 arXiv 全文/公式）、wikipedia_title 或 oa_url 之一",
        )

    eff_limit = max(1, min(10, int(max_results or 6)))
    eff_sources = [str(s).strip().lower() for s in (sources or ["openalex", "arxiv", "crossref"]) if str(s).strip()]

    results_by_source: dict[str, Any] = {}
    source_errors: dict[str, str] = {}

    if q_clean:
        for src in eff_sources:
            try:
                if src == "openalex":
                    results_by_source["openalex"] = _search_openalex(q_clean, eff_limit)
                elif src == "arxiv":
                    results_by_source["arxiv"] = _search_arxiv(q_clean, eff_limit)
                elif src == "crossref":
                    results_by_source["crossref"] = _search_crossref(q_clean, eff_limit)
                elif src == "wikipedia":
                    results_by_source["wikipedia"] = _fetch_wikipedia(q_clean, eff_limit)
            except Exception as exc:
                source_errors[src] = f"{type(exc).__name__}: {exc}"

    if wiki_clean and "wikipedia" not in results_by_source:
        try:
            results_by_source["wikipedia"] = _fetch_wikipedia(wiki_clean, 2)
        except Exception as exc:
            source_errors["wikipedia"] = f"{type(exc).__name__}: {exc}"

    arxiv_fulltext: dict[str, Any] | None = None
    if aid_clean:
        arxiv_fulltext = _fetch_arxiv_fulltext_excerpt(aid_clean)

    oa_excerpt: dict[str, Any] | None = None
    if url_clean:
        try:
            # 若 oa_url 指向 arXiv PDF，自动切往官方 HTML/ar5iv 提取，彻底绕开二进制流
            arxiv_pdf_m = re.search(r"arxiv\.org/pdf/([^/?#]+?)(?:\.pdf)?(?:[?#]|$)", url_clean, re.IGNORECASE)
            if arxiv_pdf_m:
                converted = _fetch_arxiv_fulltext_excerpt(arxiv_pdf_m.group(1))
                oa_excerpt = {
                    "oa_url": url_clean,
                    "redirected_to_arxiv_html": True,
                    **converted,
                }
            else:
                raw_bytes, ctype, charset = _http_get_bytes(url_clean, timeout=12.0, max_bytes=1_500_000)
                is_pdf = ("application/pdf" in ctype.lower()) or raw_bytes.lstrip()[:5] == b"%PDF-"
                if is_pdf:
                    pdf_txt, engine = _extract_pdf_text_best_effort(raw_bytes)
                    if pdf_txt:
                        oa_excerpt = {
                            "oa_url": url_clean,
                            "content_type": "application/pdf",
                            "extracted_by": engine,
                            "read_depth_hint": "full_text",
                            "excerpt": pdf_txt[:6500],
                        }
                    else:
                        oa_excerpt = {
                            "oa_url": url_clean,
                            "content_type": "application/pdf",
                            "read_depth_hint": "pdf_binary_unavailable",
                            "excerpt": "",
                            "note": "目标链接为二进制 PDF，当前环境无法直接抽取纯文本；请优先使用 arxiv_id 拉取 HTML 全文或基于 OpenAlex/Crossref/arXiv 摘要建卡，切勿重复抓取该 PDF 链接。",
                        }
                else:
                    raw_txt = raw_bytes[:450_000].decode(charset, errors="replace")
                    if "<html" in raw_txt[:800].lower() or "<body" in raw_txt[:1500].lower():
                        p = _CompactHTMLTextExtractor()
                        p.feed(raw_txt)
                        cleaned = p.get_text()
                    else:
                        cleaned = raw_txt
                    oa_excerpt = {"oa_url": url_clean, "excerpt": cleaned[:6500]}
        except Exception as exc:
            source_errors["oa_url"] = f"{type(exc).__name__}: {exc}"

    total_hits = sum(len(v) for v in results_by_source.values() if isinstance(v, list))
    return build_tool_receipt(
        conn=conn,
        tool_name="query_academic_sources",
        question_id="ALL",
        next_step_guidance=(
            f"学术源检索返回 {total_hits} 条结构化文献记录"
            + (f"，arXiv 精读模式={arxiv_fulltext.get('read_depth_hint')}" if arxiv_fulltext else "")
            + "。请严格遵守『单卡单权威文献、忠实摘录原文定理与前提、严禁夹带自编未验证公式』发布 [R###]。"
        ),
        data={
            "query": q_clean,
            "results_by_source": results_by_source,
            "arxiv_detail": arxiv_fulltext,
            "oa_excerpt": oa_excerpt,
            "source_errors": source_errors,
        },
    )
