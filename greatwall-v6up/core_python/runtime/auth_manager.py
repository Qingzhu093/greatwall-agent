"""GreatWall v0.5 官方合规多 Harness 登录验证与模型实证发现（`runtime/auth_manager.py`）。

深度合规铁律（绝不妥协）：
1. **100% 走原厂官方命令与协议**：严禁逆向、严禁抽提/复制/转发任何 OAuth Token、严禁反代、严禁读取密钥明文；
2. **按需单次调用，绝不后台高频轮询**：仅在用户显式运行 `gw auth status` / `gw doctor` 或人工触发复验时单次执行；
3. **四家真实官方验真路径**：
   - Antigravity (`agy >= 1.5.1`)：官方 `agy login --status`（退出码 0/1 与账号身份）+ 可选 `agy models`；
   - Codex (`codex-cli`)：官方 `codex login status` + 可选单次 `codex app-server` `account/read` / `model/list`（0 Token 协议元查询，识别真实线上套餐 `free/plus/pro` 与实时可用模型，杜绝静态 `config.toml` 残留误导）；
   - OpenCode (`opencode v2.5+`)：只读 `opencode.db` `credential` 表非敏感元数据列（仅 provider/account，严禁碰 secret/token 列）；
   - Claude (`claude` CLI)：严格强制显式 `ANTHROPIC_API_KEY`（M-18 防封底线，绝不蹭个人 Claude Pro/Max 订阅 OAuth）。
4. **交互式官方登录直通**：`run_official_login()` 直接把当前终端前台交给官方原厂命令（`agy login` / `codex login` / `opencode auth login`），登录结束后自动复验一次 `verify_harness_auth()`。
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

from .hardening import redact_sensitive_text
from .sanitizers import (
    SUPPORTED_HARNESSES,
    _decode_win_bytes,
    probe_harness_installation,
    resolve_windows_native_codex,
)


def _run_quick(cmd: list[str], *, timeout: float = 10.0) -> tuple[int, str]:
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        out = _decode_win_bytes(res.stdout) + "\n" + _decode_win_bytes(res.stderr)
        return int(res.returncode), redact_sensitive_text(out).strip()
    except subprocess.TimeoutExpired:
        return -1, f"command timed out after {timeout:.0f}s"
    except Exception as exc:
        return -1, redact_sensitive_text(exc)


def _verify_antigravity(probe: dict[str, Any], *, include_models: bool) -> dict[str, Any]:
    agy_bin = str(probe.get("acp_binary") or probe.get("cli_binary") or "")
    out: dict[str, Any] = {
        "harness": "antigravity",
        "installed": bool(agy_bin),
        "version": probe.get("cli_version") or "",
        "version_ok": bool(probe.get("version_ok")),
        "logged_in": False,
        "compliant_for_automation": False,
        "account_summary": "",
        "login_command": "agy login" if agy_bin else str(probe.get("install_hint") or ""),
        "available_models": [],
    }
    if not agy_bin:
        return out
    rc, txt = _run_quick([agy_bin, "login", "--status"], timeout=10.0)
    first_line = next((ln.strip() for ln in txt.splitlines() if ln.strip()), "")
    out["logged_in"] = rc == 0
    out["account_summary"] = first_line
    out["compliant_for_automation"] = bool(rc == 0 and probe.get("version_ok"))
    if include_models and rc == 0:
        rc_m, txt_m = _run_quick([agy_bin, "models"], timeout=15.0)
        if rc_m == 0:
            models: list[dict[str, str]] = []
            for ln in txt_m.splitlines():
                s = ln.strip()
                if not s or s.lower().startswith("fetching ") or "\t" not in s:
                    continue
                mid, label = s.split("\t", 1)
                models.append({"id": mid.strip(), "label": label.strip()})
            out["available_models"] = models
    return out


def _probe_codex_appserver_meta(cx_bin: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """用官方 `codex app-server` 执行单次 0-Token `account/read` + `model/list` 协议握手。"""
    acc_info: dict[str, Any] = {}
    models: list[dict[str, Any]] = []
    proc = subprocess.Popen(
        [cx_bin, "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None

        def _rpc(mid: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
            proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}) + "\n").encode("utf-8"))
            proc.stdin.flush()
            for _ in range(30):
                raw = proc.stdout.readline()
                if not raw:
                    break
                ln = raw.decode("utf-8", errors="replace").strip()
                if not ln:
                    continue
                try:
                    msg = json.loads(ln)
                except Exception:
                    continue
                if msg.get("id") == mid:
                    return msg
            return {}

        _rpc(1, "initialize", {"clientInfo": {"name": "greatwall-auth-check", "version": "0.5.0"}})
        acc = _rpc(2, "account/read", {})
        if isinstance(acc.get("result"), dict):
            raw_acc = acc["result"].get("account")
            if isinstance(raw_acc, dict):
                acc_info = {
                    "type": raw_acc.get("type"),
                    "email": raw_acc.get("email"),
                    "plan_type": raw_acc.get("planType"),
                }
        ml = _rpc(3, "model/list", {})
        mdata = (ml.get("result") or {}).get("data") if isinstance(ml.get("result"), dict) else None
        if isinstance(mdata, list):
            for item in mdata:
                if isinstance(item, dict):
                    mid = str(item.get("id") or item.get("model") or "").strip()
                    if mid:
                        models.append({"id": mid, "is_default": bool(item.get("isDefault"))})
    except Exception:
        pass
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3.0)
        except Exception:
            proc.kill()
    return acc_info, models


def _verify_codex(probe: dict[str, Any], *, include_models: bool) -> dict[str, Any]:
    raw_bin = str(probe.get("cli_binary") or "")
    cx_bin = resolve_windows_native_codex(raw_bin) or raw_bin
    out: dict[str, Any] = {
        "harness": "codex",
        "installed": bool(cx_bin),
        "version": probe.get("cli_version") or "",
        "logged_in": False,
        "compliant_for_automation": False,
        "account_summary": "",
        "plan_type": "",
        "login_command": "codex login",
        "available_models": [],
    }
    if not cx_bin:
        return out
    rc, txt = _run_quick([cx_bin, "login", "status"], timeout=10.0)
    first_line = next((ln.strip() for ln in txt.splitlines() if ln.strip()), "")
    out["logged_in"] = rc == 0 and ("logged in" in txt.lower() or bool(os.environ.get("OPENAI_API_KEY")))
    out["account_summary"] = first_line
    out["compliant_for_automation"] = bool(out["logged_in"])
    if include_models and out["logged_in"]:
        acc_info, models = _probe_codex_appserver_meta(cx_bin)
        if acc_info:
            out["plan_type"] = str(acc_info.get("plan_type") or "")
            email = str(acc_info.get("email") or "")
            if email or out["plan_type"]:
                out["account_summary"] = f"{first_line} ({email}, plan={out['plan_type'] or 'unknown'})".strip()
        out["available_models"] = models
    return out


def _verify_opencode(probe: dict[str, Any], *, include_models: bool) -> dict[str, Any]:
    oc_bin = str(probe.get("cli_binary") or probe.get("acp_binary") or "")
    out: dict[str, Any] = {
        "harness": "opencode",
        "installed": bool(oc_bin),
        "version": probe.get("cli_version") or "",
        "logged_in": False,
        "compliant_for_automation": False,
        "account_summary": "",
        "providers": [],
        "login_command": "opencode auth login",
        "available_models": [],
    }
    if not oc_bin:
        return out
    # 只读查询 opencode.db 非敏感元数据（严禁碰 token/secret/key 列）
    db = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
    providers: list[dict[str, str]] = []
    recent_models: list[dict[str, str]] = []
    if db.is_file():
        conn = None
        try:
            conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=1.0)
            tbls = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "credential" in tbls:
                cols = [r[1] for r in conn.execute("PRAGMA table_info(credential)").fetchall()]
                # 仅提取非敏感 provider/integration 与 label/account 标识列，绝不读取 secret/token/data 列
                p_col = next((c for c in cols if any(k in c.lower() for k in ("provider", "integration", "service", "source", "kind"))), None)
                l_col = next((c for c in cols if c != p_col and c.lower() in ("label", "name", "account", "email", "display_name", "title")), None)
                if p_col:
                    sel = f"{p_col}, {l_col}" if l_col else p_col
                    for row in conn.execute(f"SELECT {sel} FROM credential").fetchall():
                        providers.append({"provider": str(row[0] or ""), "account": str(row[1] or "") if len(row) > 1 else ""})
            if include_models and "session_message" in tbls:
                seen: set[str] = set()
                for (raw,) in conn.execute(
                    "SELECT data FROM session_message WHERE data LIKE '%\"model\"%' ORDER BY rowid DESC LIMIT 30"
                ).fetchall():
                    try:
                        m = json.loads(raw).get("model")
                        if isinstance(m, dict) and m.get("id"):
                            full_id = f"{m.get('providerID')}/{m.get('id')}" if m.get("providerID") else str(m.get("id"))
                            if full_id not in seen:
                                seen.add(full_id)
                                recent_models.append({"id": full_id, "source": "recent_verified_session"})
                    except Exception:
                        continue
        except Exception:
            pass
        finally:
            if conn is not None:
                conn.close()
    # 声明的模型可供选择，配置文件本身不能证明已登录。
    from .opencode_serve_driver import _load_user_custom_providers

    seen = {m["id"] for m in recent_models}
    configured = set()
    for mapping in _load_user_custom_providers():
        for pid, spec in mapping.items():
            if not isinstance(spec, dict):
                continue
            configured.add(pid)
            if include_models and isinstance(spec.get("models"), dict):
                for mid in spec["models"]:
                    name = f"{pid}/{mid}"
                    if name not in seen:
                        recent_models.append({"id": name, "source": "custom_opencode_config"})
                        seen.add(name)
    out["configured_providers"] = sorted(configured)
    out["providers"] = providers
    out["logged_in"] = bool(providers) or bool(probe.get("auth_present"))
    out["compliant_for_automation"] = bool(out["logged_in"])
    out["account_summary"] = (
        ", ".join(f"{p['provider']}({p['account']})" if p["account"] else p["provider"] for p in providers)
        if providers
        else ("auth_detected" if out["logged_in"] else "未登录任何 Provider")
    )
    out["available_models"] = recent_models
    return out


def _verify_claude(probe: dict[str, Any]) -> dict[str, Any]:
    api_key_set = bool(str(os.environ.get("ANTHROPIC_API_KEY") or "").strip())
    return {
        "harness": "claude",
        "installed": bool(probe.get("cli_binary") or probe.get("acp_binary")),
        "version": probe.get("cli_version") or "",
        "logged_in": api_key_set,
        "compliant_for_automation": bool(api_key_set and (probe.get("cli_binary") or probe.get("acp_binary"))),
        "account_summary": (
            "已配置显式 ANTHROPIC_API_KEY（符合 M-18 合规自动化标准）"
            if api_key_set
            else "未配置 ANTHROPIC_API_KEY（按 M-18 合规红线严禁借用个人 Claude Pro/Max 订阅 OAuth 跑无人值守循环）"
        ),
        "login_command": "请通过 Anthropic Console 申请 API Key 后设置环境变量 ANTHROPIC_API_KEY",
        "available_models": [],
    }


def verify_harness_auth(harness: str, *, include_models: bool = False) -> dict[str, Any]:
    """按官方合规方式单次验证指定 Harness 的真实登录态与可选线上模型清单。"""
    h = str(harness or "").strip().lower()
    if h not in SUPPORTED_HARNESSES:
        raise ValueError(f"不支持的 Harness: {harness!r}")
    probe = probe_harness_installation(h)
    if h == "antigravity":
        return _verify_antigravity(probe, include_models=include_models)
    if h == "codex":
        return _verify_codex(probe, include_models=include_models)
    if h == "opencode":
        return _verify_opencode(probe, include_models=include_models)
    return _verify_claude(probe)


def verify_all_harnesses(*, include_models: bool = False) -> dict[str, dict[str, Any]]:
    """一次性验真全部四家官方登录态与合规就绪状态。"""
    return {h: verify_harness_auth(h, include_models=include_models) for h in ("antigravity", "opencode", "codex", "claude")}


def run_official_login(harness: str, *, no_browser: bool = False) -> dict[str, Any]:
    """前台直通唤起原厂官方交互式登录命令（零拦截、零代理、零 Token 接触），完成后自动复验。"""
    h = str(harness or "").strip().lower()
    if h not in SUPPORTED_HARNESSES:
        raise ValueError(f"不支持的 Harness: {harness!r}")
    if h == "claude":
        return {
            "ok": False,
            "harness": "claude",
            "error": "M-18 合规红线：禁止为自动化编排登录个人 Claude Pro/Max OAuth，请直接配置官方计费环境变量 ANTHROPIC_API_KEY。",
            "status": verify_harness_auth("claude"),
        }
    probe = probe_harness_installation(h)
    if h == "antigravity":
        bin_p = str(probe.get("acp_binary") or probe.get("cli_binary") or "")
        if not bin_p:
            return {"ok": False, "harness": h, "error": f"未安装 agy CLI：{probe.get('install_hint')}"}
        cmd = [bin_p, "login"] + (["--no-browser"] if no_browser else [])
    elif h == "codex":
        raw_bin = str(probe.get("cli_binary") or "")
        bin_p = resolve_windows_native_codex(raw_bin) or raw_bin
        if not bin_p:
            return {"ok": False, "harness": h, "error": "未安装 codex CLI，请先安装 @openai/codex"}
        cmd = [bin_p, "login"] + (["--device-auth"] if no_browser else [])
    else:  # opencode
        bin_p = str(probe.get("cli_binary") or probe.get("acp_binary") or "")
        if not bin_p:
            return {"ok": False, "harness": h, "error": "未安装 opencode CLI"}
        cmd = [bin_p, "auth", "login"]

    # 直接继承当前终端前台交互，完全交给原厂 CLI 处理 OAuth / 浏览器回调
    res = subprocess.run(cmd, check=False)
    after = verify_harness_auth(h, include_models=False)
    return {
        "ok": bool(res.returncode == 0 and after.get("logged_in")),
        "harness": h,
        "exit_code": int(res.returncode),
        "status": after,
    }
