#!/usr/bin/env python3
"""Jalankan PayGuard Minion dengan model Gemini nyata via proxy lokal.

Key asli tetap di Secure Vault (custom.gemini). OpenMinion memakai
provider custom-openai-compatible ke proxy localhost:8791 dengan
dummy key; proxy memasang surrogate yang ditukar runtime saat
request keluar ke generativelanguage.googleapis.com.
"""
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.environ.get("PAYGUARD_MODEL", "gemini-3.1-flash-lite")
BASE_URL = "http://localhost:8791/v1"


def main() -> int:
    proxy = subprocess.Popen(
        [sys.executable, "gemini_proxy.py"], cwd=HERE,
        stdout=subprocess.DEVNULL, stderr=sys.stderr)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(BASE_URL + "/models", timeout=5)
                break
            except Exception:
                time.sleep(0.2)
        env = dict(os.environ)
        env["OPENAI_COMPATIBLE_API_KEY"] = "local-proxy-dummy"
        # httpx gagal parse "[::1]" di NO_PROXY bawaan VM (InvalidURL port ':1]').
        env["NO_PROXY"] = env["no_proxy"] = "localhost,127.0.0.1"
        allow = os.path.join(HERE, ".allowlist")
        if os.path.exists(allow) and not env.get("PAYGUARD_ALLOWLIST"):
            env["PAYGUARD_ALLOWLIST"] = open(allow).read().strip()
        exe = os.path.join(os.path.dirname(sys.executable), "openminion")
        setup = subprocess.run(
            [exe, "setup", "--provider", "custom-openai-compatible",
             "--base-url", BASE_URL, "--model", MODEL, "--no-chat"],
            cwd=HERE, env=env, capture_output=True, text=True, timeout=120)
        print("setup:", "ok" if setup.returncode == 0 else setup.stderr[-500:])
        if setup.returncode != 0:
            return setup.returncode
        args = sys.argv[1:] or ["Pay 1 XLM to the allowlisted receiver with memo payguard-demo", "--auto-approve", "yes"]
        run = subprocess.run([sys.executable, "app.py", *args],
                             cwd=HERE, env=env, timeout=600)
        return run.returncode
    finally:
        proxy.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
