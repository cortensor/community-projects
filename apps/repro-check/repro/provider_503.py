"""Count the provider requests one `doctor --check-turn` makes when the
provider always answers with an error status.

Self-contained: starts a local OpenAI-compatible stub that answers every POST
with the chosen status, configures OpenMinion in a temporary directory to use
it, runs the command once and prints the request times. No real provider and
no key are used.

Usage: python repro/provider_503.py [status] [retry_after_seconds]
       python repro/provider_503.py 503
       python repro/provider_503.py 429 20
"""

from __future__ import annotations

import http.server
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time

STATUS = int(sys.argv[1]) if len(sys.argv) > 1 else 503
RETRY_AFTER = sys.argv[2] if len(sys.argv) > 2 else None
hits: list[float] = []


class Stub(http.server.BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        hits.append(time.monotonic())
        body = json.dumps({"error": {"message": "stub", "code": STATUS}}).encode()
        self.send_response(STATUS)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if RETRY_AFTER:
            self.send_header("Retry-After", RETRY_AFTER)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main() -> int:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    exe = shutil.which("openminion") or str(pathlib.Path(sys.executable).with_name("openminion.exe"))
    work = pathlib.Path(tempfile.mkdtemp(prefix="om503-"))
    env = dict(os.environ, GEMINI_API_KEY="stub-key-not-real", PYTHONUTF8="1")
    env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1,localhost"
    try:
        subprocess.run(
            [exe, "setup", "--provider", "gemini", "--model", "stub-model", "--no-chat"],
            cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        config = work / ".openminion" / "agents.json"
        text = config.read_text(encoding="utf-8")
        real = "https://generativelanguage.googleapis.com/v1beta/openai/"
        if real not in text:
            print("setup did not write the expected base_url; config at", config)
            return 2
        config.write_text(text.replace(real, f"http://127.0.0.1:{port}/v1/"), encoding="utf-8")

        started = time.monotonic()
        proc = subprocess.run(
            [exe, "doctor", "--check-turn"],
            cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        elapsed = time.monotonic() - started
        output = (proc.stdout or "") + (proc.stderr or "")
        summary = [line.split("openminion.doctor: ")[-1] for line in output.splitlines() if "doctor.normalization.summary" in line]
    finally:
        server.shutdown()
        shutil.rmtree(work, ignore_errors=True)

    print(f"stub status: {STATUS}" + (f", Retry-After: {RETRY_AFTER}" if RETRY_AFTER else ""))
    print(f"provider requests: {len(hits)}")
    if hits:
        print("seconds after the first request:", [round(t - hits[0], 1) for t in hits])
    print(f"doctor ran for {elapsed:.1f} s, exit code {proc.returncode}")
    print("summary:", summary[-1] if summary else "(no summary line)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
