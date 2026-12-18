from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import httpx


USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SPL_TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"


def fetch_solana_mint_security(mint_address: str) -> dict[str, Any]:
    rpc_url = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com").strip()
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getAccountInfo",
        "params": [mint_address, {"encoding": "jsonParsed"}],
    }
    try:
        resp = httpx.post(rpc_url, json=payload, timeout=15.0)
        resp.raise_for_status()
        body = resp.json()
        val = (body.get("result") or {}).get("value")
        if not val:
            return {"ok": False, "error": "Mint account not found on Solana RPC", "fetched_at": fetched_at}

        owner = val.get("owner", "")
        parsed = (val.get("data") or {}).get("parsed") or {}
        info = parsed.get("info") or {}
        if not info:
            return {"ok": False, "error": "Account data is not a jsonParsed SPL mint", "fetched_at": fetched_at}

        if owner == TOKEN_2022_PROGRAM:
            standard = "SPL Token-2022"
        elif owner == SPL_TOKEN_PROGRAM:
            standard = "SPL Token"
        else:
            standard = owner

        mint_auth = info.get("mintAuthority")
        freeze_auth = info.get("freezeAuthority")
        decimals = info.get("decimals")
        supply_raw = info.get("supply")
        extensions = [
            e.get("extension") for e in (info.get("extensions") or []) if isinstance(e, dict) and e.get("extension")
        ]

        return {
            "ok": True,
            "rpc_url": rpc_url,
            "fetched_at": fetched_at,
            "token_standard": standard,
            "decimals": int(decimals) if decimals is not None else None,
            "supply_raw": supply_raw,
            "mint_authority": mint_auth,
            "mint_authority_active": bool(mint_auth),
            "freeze_authority": freeze_auth,
            "freeze_authority_active": bool(freeze_auth),
            "extensions": extensions,
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc), "fetched_at": fetched_at}


def fetch_jupiter_swap_quote(
    output_mint: str,
    input_usdc: float = 1000.0,
) -> dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    if output_mint == USDC_MINT:
        return {"ok": False, "skipped": True, "error": "Token is USDC (quote base asset)", "fetched_at": fetched_at}

    amount_raw = str(int(round(input_usdc * 1_000_000)))  # USDC has 6 decimals
    jup_key = os.getenv("JUPITER_API_KEY", "").strip()
    headers = {"accept": "application/json", "User-Agent": "DanaAgent/1.0"}
    if jup_key and not jup_key.startswith("your_"):
        headers["x-api-key"] = jup_key

    candidates = [
        (
            "https://api.jup.ag/swap/v2/order",
            {"inputMint": USDC_MINT, "outputMint": output_mint, "amount": amount_raw},
            "GET https://api.jup.ag/swap/v2/order",
        ),
        (
            "https://lite-api.jup.ag/swap/v1/quote",
            {"inputMint": USDC_MINT, "outputMint": output_mint, "amount": amount_raw, "slippageBps": "50"},
            "GET https://lite-api.jup.ag/swap/v1/quote",
        ),
    ]

    last_err = "Unknown error"
    for url, params, label in candidates:
        try:
            resp = httpx.get(url, params=params, headers=headers, timeout=15.0)
            if resp.status_code != 200:
                last_err = f"{label} -> HTTP {resp.status_code}: {resp.text[:140]}"
                continue
            data = resp.json()
            out_amount = data.get("outAmount")
            if not out_amount:
                last_err = f"{label} -> missing outAmount"
                continue

            pi_raw = data.get("priceImpactPct")
            if pi_raw is None:
                pi_raw = data.get("priceImpact")
            price_impact_pct = float(pi_raw) if pi_raw not in (None, "") else None

            return {
                "ok": True,
                "fetched_at": fetched_at,
                "source": label,
                "input_usdc": input_usdc,
                "out_amount_raw": int(out_amount),
                "router": data.get("router") or "metis",
                "fee_bps": data.get("feeBps"),
                "price_impact_pct": price_impact_pct,
                "swap_url": f"https://jup.ag/swap?sell=EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v&buy={output_mint}",
            }
        except Exception as exc:
            last_err = f"{label} -> {exc}"

    return {"ok": False, "skipped": False, "error": last_err, "fetched_at": fetched_at}
