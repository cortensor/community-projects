"""Runtime provider profile helpers for OpenMinion 0.1.27 (OpenRouter live & zero-key local-sim).

- openrouter_config(): points OpenMinion's OpenAI-compatible transport to https://openrouter.ai/api/v1
  using the OPENROUTER_API_KEY environment variable (never written to disk).
- local_sim_config(): spins up a local 127.0.0.1 OpenAI-compatible server for zero-key E2E runs.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Iterator


def _patch_openai_connection(
    cfg: dict[str, Any],
    *,
    base_url: str,
    model: str,
    api_key: str,
    api_key_env: str,
    vendor: str,
    timeout_seconds: int = 90,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    identity = {
        "model_family": "unknown",
        "service_vendor": vendor,
        "transport_adapter": "openai_chat",
        "wire_protocol_family": "openai_chat_completions",
    }
    openai_cfg = cfg.setdefault("providers", {}).setdefault("openai", {})
    openai_cfg["base_url"] = base_url
    openai_cfg["model"] = model
    openai_cfg["api_key"] = api_key
    openai_cfg["api_key_env"] = api_key_env
    openai_cfg["max_tokens"] = max_tokens
    openai_cfg["timeout_seconds"] = timeout_seconds
    openai_cfg["provider_identity"] = identity

    mc = cfg.get("agents", {}).get("openminion", {}).get("model_connections", {}).get("cortensor-portal", {})
    if isinstance(mc, dict):
        mc["models"] = [model]
        ov = mc.setdefault("provider_config_overrides", {})
        ov["base_url"] = base_url
        ov["api_key"] = api_key
        ov["api_key_env"] = api_key_env
        ov["max_tokens"] = max_tokens
        ov["timeout_seconds"] = timeout_seconds
        ov["provider_identity"] = identity
    return cfg


@contextmanager
def openrouter_config(base_config_path: str, *, model: str = "openai/gpt-4.1-mini") -> Iterator[str]:
    """Yield a temporary agents.json routed to OpenRouter via $OPENROUTER_API_KEY (never persisted)."""
    if not os.environ.get("OPENROUTER_API_KEY", "").strip():
        raise RuntimeError(
            "OPENROUTER_API_KEY is not set. Run `$env:OPENROUTER_API_KEY = 'sk-or-...'` in PowerShell first."
        )
    cfg = _load_base_config(base_config_path)
    _patch_openai_connection(
        cfg,
        base_url="https://openrouter.ai/api/v1",
        model=model,
        api_key="",
        api_key_env="OPENROUTER_API_KEY",
        vendor="openrouter",
        timeout_seconds=90,
        max_tokens=2048,
    )
    tmp = tempfile.NamedTemporaryFile("w", suffix=".json", prefix="solguard_or_", delete=False, encoding="utf-8")
    try:
        json.dump(cfg, tmp, indent=2)
        tmp.close()
        yield tmp.name
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _flatten_content(content: Any) -> str:
    if isinstance(content, str):
        s = content.strip()
        if s.startswith("{") and s.endswith("}"):
            try:
                return _flatten_content(json.loads(s))
            except Exception:
                return content
        return content
    if isinstance(content, list):
        return "\n".join(_flatten_content(x) for x in content)
    if isinstance(content, dict):
        if isinstance(content.get("data"), str):
            return content["data"]
        if "outputs" in content:
            return _flatten_content(content["outputs"])
        if isinstance(content.get("text"), str):
            return content["text"]
        return "\n".join(_flatten_content(v) for v in content.values())
    return str(content or "")


def _parse_audit_brief(text: str) -> dict[str, Any]:
    info: dict[str, Any] = {"facts": {}, "name": "Unknown", "symbol": "TOKEN", "mint": "", "guard": "CAUTION", "risk": "?"}
    if m := re.search(r"TOKEN:\s*(.+?)\s*\(([^)]+)\)", text):
        info["name"], info["symbol"] = m.group(1).strip(), m.group(2).strip()
    if m := re.search(r"MINT:\s*([A-Za-z0-9]+)", text):
        info["mint"] = m.group(1).strip()
    if m := re.search(r"RISK_SCORE:\s*([^\n|]+)\|\s*GUARD:\s*([A-Z_]+)", text):
        info["risk"], info["guard"] = m.group(1).strip(), m.group(2).strip()
    for fid, val in re.findall(r"-\s*\[(F\d+)\]\s*[^:]+:\s*(.+)", text):
        info["facts"][fid] = val.strip()
    return info


def _build_grounded_memo(info: dict[str, Any]) -> str:
    facts = info["facts"]

    def _f(fid: str) -> str:
        return f"{facts[fid]} [{fid}]" if fid in facts else "N/A"

    return (
        f"## Bottom Line\n"
        f"{info['name']} ({info['symbol']}) receives pre-trade guard verdict {info['guard']} "
        f"at spot price {_f('F01')} with verified market cap {_f('F03')}.\n\n"
        f"## Market, Liquidity & Holder Analysis\n"
        f"Fully diluted valuation is {_f('F02')} with 24h DEX volume of {_f('F04')}. "
        f"Top 5 pools hold {_f('F10')} combined liquidity, led by the primary pool at {_f('F11')}. "
        f"Onchain distribution spans {_f('F08')} holders with top 10 wallets holding {_f('F09')}.\n\n"
        f"## Context & Recent Signals\n"
        f"GeckoTerminal score is {_f('F06')} and primary pool age is {_f('F14')}, "
        f"with a 24h price change of {_f('F12')}.\n\n"
        f"## Risks and Unknowns\n"
        f"Top 10 holder share sits at {_f('F09')}; review concentration and depth before sizing."
    )


def _decide_sim_response(payload: dict[str, Any], default_token: str) -> dict[str, Any]:
    messages = payload.get("messages") or []
    model = str(payload.get("model") or "local-sim")
    tool_names = {
        str((t.get("function") or {}).get("name") or "")
        for t in (payload.get("tools") or [])
        if isinstance(t, dict)
    }

    user_texts, called_tools, all_tool_texts = [], [], []
    tool_outputs_by_id: dict[str, str] = {}
    call_id_to_name: dict[str, str] = {}

    for msg in messages:
        role = msg.get("role")
        if role == "user":
            user_texts.append(_flatten_content(msg.get("content")))
        elif role == "assistant":
            for tc in msg.get("tool_calls") or []:
                fn = (tc.get("function") or {}).get("name") or ""
                if fn:
                    called_tools.append(fn)
                    if tc.get("id"):
                        call_id_to_name[str(tc["id"])] = fn
        elif role == "tool":
            txt = _flatten_content(msg.get("content"))
            all_tool_texts.append(txt)
            if tcid := str(msg.get("tool_call_id") or ""):
                tool_outputs_by_id[tcid] = txt

    full_user = "\n".join(user_texts)
    wants_swap = "swap link" in full_user.lower() or "jupiter" in full_user.lower()
    m_q = re.search(r"Audit Solana token\s+([A-Za-z0-9_-]+)", full_user, re.IGNORECASE)
    token_query = m_q.group(1).strip() if m_q else default_token

    outputs_by_name: dict[str, str] = {}
    for cid, txt in tool_outputs_by_id.items():
        if name := call_id_to_name.get(cid):
            outputs_by_name[name] = txt
    for txt in all_tool_texts:
        if "FACTS (" in txt:
            outputs_by_name.setdefault("audit_solana_token", txt)
        elif "VERIFIER" in txt.upper() or ".html" in txt.lower():
            outputs_by_name.setdefault("verify_and_render_report", txt)
        elif "jup.ag" in txt or "denied" in txt.lower():
            outputs_by_name.setdefault("issue_jupiter_swap_link", txt)

    def _tool_resp(fn_name: str, args: dict[str, Any], idx: int) -> dict[str, Any]:
        return {
            "id": f"chatcmpl-localsim-{idx}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": f"call_localsim_{fn_name}_{idx}",
                                "type": "function",
                                "function": {"name": fn_name, "arguments": json.dumps(args, ensure_ascii=False)},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 420, "completion_tokens": 48, "total_tokens": 468},
        }

    if "audit_solana_token" not in called_tools and "audit_solana_token" in tool_names:
        return _tool_resp("audit_solana_token", {"token_query": token_query}, 1)

    info = _parse_audit_brief(outputs_by_name.get("audit_solana_token", ""))

    if "verify_and_render_report" not in called_tools and "verify_and_render_report" in tool_names:
        return _tool_resp("verify_and_render_report", {"narrative_markdown": _build_grounded_memo(info)}, 2)

    if (
        wants_swap
        and info["guard"] != "BLOCK"
        and "issue_jupiter_swap_link" not in called_tools
        and "issue_jupiter_swap_link" in tool_names
    ):
        return _tool_resp(
            "issue_jupiter_swap_link",
            {"token_symbol": info["symbol"], "mint_address": info["mint"], "guard_verdict": info["guard"]},
            3,
        )

    ver_out = outputs_by_name.get("verify_and_render_report", "")
    swap_out = outputs_by_name.get("issue_jupiter_swap_link", "")
    swap_url = re.search(r"https://jup\.ag/\S+", swap_out)
    lines = [
        f"### SolGuard Minion Verdict — {info['name']} ({info['symbol']})",
        f"- **Pre-Trade Guard:** {info['guard']} (Risk: {info['risk']})",
        f"- **Verification:** {ver_out.splitlines()[0] if ver_out else 'Completed'}",
    ]
    if wants_swap:
        if swap_url:
            lines.append(f"- **Approved Jupiter Swap Link:** {swap_url.group(0)}")
        elif "issue_jupiter_swap_link" in called_tools:
            lines.append("- **Jupiter Swap Link:** Denied by OpenMinion operator policy gate.")
    return {
        "id": "chatcmpl-localsim-final",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "\n".join(lines)}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 680, "completion_tokens": 95, "total_tokens": 775},
    }



def _default_base_config() -> dict[str, Any]:
    """Return a clean default OpenMinion 0.1.27 config for fresh clones without .openminion/agents.json."""
    state_dir = Path(".openminion/state")
    state_dir.mkdir(parents=True, exist_ok=True)
    return {
        "action_policy": {
            "affirmative_tokens": ["y", "yes"],
            "allow_read_only_without_prompt": True,
            "default_action": "require_confirm",
            "mode": "auto",
            "negative_tokens": ["n", "no"],
            "rules": [],
        },
        "agents": {
            "openminion": {
                "default_channel": "console",
                "model_connections": {
                    "cortensor-portal": {
                        "default": True,
                        "display_name": "Cortensor Portal",
                        "models": ["oss-20b", "gemma4"],
                        "provider": "openai",
                        "provider_config_overrides": {
                            "api_key": "",
                            "api_key_env": "CORTENSOR_API_KEY",
                            "base_url": "https://api.cortensor.app/v1",
                            "provider_identity": {
                                "model_family": "unknown",
                                "service_vendor": "cortensor",
                                "transport_adapter": "openai_chat",
                                "wire_protocol_family": "openai_chat_completions",
                            },
                            "timeout_seconds": 150,
                            "max_tokens": 768,
                        },
                    }
                },
                "name": "openminion",
                "provider": "openai",
                "role": "",
                "system_prompt": "",
                "thinking": "",
            }
        },
        "default_agent": "openminion",
        "enabled_channels": ["console"],
        "enabled_plugins": ["validate"],
        "providers": {
            "openai": {
                "api_key": "",
                "api_key_env": "CORTENSOR_API_KEY",
                "base_url": "https://api.cortensor.app/v1",
                "enable_vision_input": False,
                "http_connection_reuse_enabled": True,
                "max_tokens": 768,
                "model": "gemma4",
                "provider_identity": {
                    "model_family": "unknown",
                    "service_vendor": "cortensor",
                    "transport_adapter": "openai_chat",
                    "wire_protocol_family": "openai_chat_completions",
                },
                "temperature": 0.2,
                "timeout_seconds": 150,
                "tool_call_strategy": "hybrid",
            }
        },
        "runtime": {
            "agent_loop_max_steps": 100,
            "agent_loop_tool_result_max_chars": 4000,
            "brain_turn_timeout_seconds": 210,
            "chat_turn_timeout_seconds": 180.0,
            "memory_enabled": False,
            "process_mode": "daemon",
            "provider_retry_max_attempts": 1,
            "tool_selection": {
                "allow_runtime_direct_fallback": True,
                "enforce_required_tool_call": True,
                "max_tools_per_turn": 6,
                "mode": "typed",
                "schema_exposure": "stub_first",
                "validation_retry_max": 1,
            },
        },
        "security": {
            "tool_policy": {
                "default_required_scopes": ["tool.execute"],
                "internal_actor_scopes": [],
                "max_budget_cost_per_run": 320,
                "max_calls_per_run": 160,
                "max_calls_per_tool": 80,
            }
        },
        "storage": {
            "backend": "sqlite",
            "path": str(state_dir.resolve() / "openminion.db"),
        },
        "system": {"runtime": {}},
    }


def _load_base_config(base_config_path: str) -> dict[str, Any]:
    p = Path(base_config_path)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8-sig"))
    return _default_base_config()


@contextmanager
def local_sim_config(base_config_path: str, *, default_token: str) -> Iterator[str]:
    """Spin up a local 127.0.0.1 OpenAI-compatible server and yield a temp agents.json."""

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8")) if raw else {}
            body = json.dumps(_decide_sim_response(payload, default_token=default_token), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    cfg = _load_base_config(base_config_path)
    _patch_openai_connection(
        cfg,
        base_url=f"http://127.0.0.1:{port}/v1",
        model="local-sim",
        api_key="local-sim-key",
        api_key_env="",
        vendor="local-sim",
        timeout_seconds=30,
        max_tokens=2048,
    )
    tmp = tempfile.NamedTemporaryFile("w", suffix=".json", prefix="solguard_sim_", delete=False, encoding="utf-8")
    try:
        json.dump(cfg, tmp, indent=2)
        tmp.close()
        yield tmp.name
    finally:
        server.shutdown()
        server.server_close()
        Path(tmp.name).unlink(missing_ok=True)
