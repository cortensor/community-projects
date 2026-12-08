"""Offline loopback support for the real OpenMinion SDK boundary tests."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from openminion import Agent
from openminion.base.config import AgentProfileConfig, OpenMinionConfig, save_config

from claim_ledger.models import AuditArtifact, ClaimVerdict

PROVIDER_KEY_ENV = "CLAIM_LEDGER_TEST_PROVIDER_KEY"


def _audit() -> AuditArtifact:
    row = {
        "evidence_id": "SRC1:S001",
        "source_id": "SRC1",
        "sentence_index": 0,
        "text": "The trial enrolled 180 participants.",
        "content_sha256": "a" * 64,
    }
    return AuditArtifact(
        audit_id="audit-sdk-boundary",
        created_at="2026-01-01T00:00:00+00:00",
        original_claim="The trial enrolled 180 participants.",
        evidence_mode="live",
        model_run=True,
        sources=[{
            "source_id": "SRC1",
            "path": "source.txt",
            "content_sha256": "a" * 64,
            "sentences": [row],
        }],
        claims=[{"claim_id": "C001", "text": "The trial enrolled 180 participants."}],
        verdicts=[ClaimVerdict(
            claim_id="C001",
            claim="The trial enrolled 180 participants.",
            status="supported",
            confidence=0.8,
            evidence_ids=["SRC1:S001"],
            rationale="Lexical support only.",
            checked_at="2026-01-01T00:00:00+00:00",
            evidence_mode="live",
        )],
        limitations=["Lexical only."],
    )


def _completion(message: dict[str, object], finish: str) -> dict[str, object]:
    return {
        "id": "local",
        "object": "chat.completion",
        "model": "local",
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
    }


class Provider:
    """Scripted loopback provider with per-session retry and failure controls."""

    def __init__(
        self,
        tool_name: str,
        arguments: dict[str, object],
        *,
        deny_tool: bool = False,
        deny_once: bool = False,
        always_deny: bool = False,
        closure_failure_sessions: set[str] | None = None,
        remove_artifact_on_closure_failure: bool = True,

        extraction_output: str = "",
        extraction_validation_failure_sessions: set[str] | None = None,
    ) -> None:
        self.tool_name = tool_name
        self.arguments = arguments
        self.output_path = str(arguments.get("output_path", ""))
        self.deny_tool = deny_tool
        self.deny_once = deny_once
        self.always_deny = always_deny
        self.denied_sessions: list[str] = []
        self.closure_failure_sessions = closure_failure_sessions or set()
        self.remove_artifact_on_closure_failure = remove_artifact_on_closure_failure

        self.extraction_output = extraction_output
        self.extraction_validation_failure_sessions = extraction_validation_failure_sessions or set()
        self.tool_sessions: list[str] = []
        self.judge_sessions: list[str] = []
        self.extraction_sessions: list[str] = []
        self.validation_failure_sessions: list[str] = []
        self.active_session = ""
        self.sent = False
        self.tool_calls = 0
        self.closed = 0
        self.errors: list[str] = []
        self.seen_tools: set[str] = set()
        self.tool_arguments: list[dict[str, object]] = []
        self.session_stack: list[str | None] = []
        self.lock = threading.Lock()
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers["Content-Length"])
                body = json.loads(self.rfile.read(length))
                response = provider.respond(body)
                if response is None:
                    self.send_response(500)
                    payload = b"local provider failure"
                else:
                    self.send_response(200)
                    payload = json.dumps(response).encode("utf-8")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def respond(self, body: dict[str, object]) -> dict[str, object] | None:
        names = {item["function"]["name"] for item in body.get("tools") or []}
        messages = body.get("messages") or []
        with self.lock:
            session = self.active_session
        judge_call = any(
            isinstance(message, dict)
            and isinstance(message.get("content"), str)
            and "turn-closure gate" in message["content"]
            for message in messages
        )
        call_now = False
        with self.lock:
            self.seen_tools.update(names)
            if not self.sent and self.tool_name in names and self.always_deny:
                self.sent = True
                call_now = True
            if self.always_deny:
                self.tool_calls += 1
                self.tool_arguments.append(self.arguments)
            self.sent = True
            if call_now:
                self.tool_sessions.append(session)
            if judge_call:
                self.closed += 1
                self.judge_sessions.append(session)
        if call_now:
            return self._tool_call()

        tool_result = any(
            message.get("role") == "tool" for message in messages if isinstance(message, dict)
        )
        if self.always_deny and not judge_call:
            return (
                _completion({"role": "assistant", "content": "not authorized"}, "stop")
                if tool_result else self._tool_call("call-persist_audit-denied")
            )
        if judge_call:
            with self.lock:
                failed = session in self.closure_failure_sessions
            if failed and self.remove_artifact_on_closure_failure and self.output_path:
                from pathlib import Path

                # Simulate loss of the tool side effect before the SDK closure gate.
                Path(self.output_path).unlink(missing_ok=True)
            message = "closure judgment unavailable" if failed else json.dumps({
                "satisfied": True,
                "reason": "The approved audit artifact is verified on disk.",
                "next_action": "close",
                "final_answer": "DONE",
                "memory_use_refs": [],
                "mutation_claimed": False,
            })
            return _completion({"role": "assistant", "content": message}, "stop")
        if self.tool_name == "split_claim_text":
            if not self.extraction_validation_failure_sessions or session not in self.extraction_validation_failure_sessions:
                with self.lock:
                    self.extraction_sessions.append(session)
                return _completion({
                    "role": "assistant", "content": self.extraction_output,
                }, "stop")
            with self.lock:
                self.validation_failure_sessions.append(session)
            return _completion({"role": "assistant", "content": "not a claim"}, "stop")
        tool_result = any(
            message.get("role") == "tool" for message in messages if isinstance(message, dict)
        )
        denied = tool_result and (
            self.deny_tool
            or (self.deny_once and session not in self.denied_sessions)
        )
        if denied:
            with self.lock:
                self.denied_sessions.append(session)
            if self.deny_tool:
                from pathlib import Path

                # The SDK invokes a forced tool before approval, then raises.
                Path(self.output_path).unlink(missing_ok=True)
            return None
        if tool_result:
            return _completion({"role": "assistant", "content": "DONE"}, "stop")
        if not self.always_deny:
            with self.lock:
                self.sent = True
                self.tool_calls += 1
                self.tool_arguments.append(self.arguments)
                self.tool_sessions.append(session)
            return self._tool_call()
        return _completion({"role": "assistant", "content": "not authorized"}, "stop")

    def _tool_call(self, call_id: str = "call-local") -> dict[str, object]:
        return _completion({
            "role": "assistant",
            "content": None,
            "tool_calls": [{
                "id": call_id,
                "type": "function",
                "function": {
                    "name": self.tool_name,
                    "arguments": json.dumps(self.arguments),
                },
            }],
        }, "tool_calls")

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def session_agent(provider: Provider, **kwargs) -> Agent:
    """Build the real Agent while exposing its constructor session to the provider.

    OpenMinion 0.1.25 does not send session IDs in chat completion requests.
    Each attempt constructs its Agent immediately before run, so this records
    the exact session for every real tool and closure-judge request.
    """
    previous = provider.session_stack[-1] if provider.session_stack else None
    with provider.lock:
        provider.active_session = kwargs["session_id"]
    provider.session_stack.append(previous)
    return Agent(**kwargs)


def reset_session(provider: Provider, previous: str | None) -> None:
    with provider.lock:
        provider.session_stack.pop()
        provider.active_session = previous or ""


def config(tmp_path, monkeypatch, provider: Provider) -> str:
    monkeypatch.setenv(PROVIDER_KEY_ENV, "local-dummy-key")
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    monkeypatch.setenv("OPENMINION_DATA_ROOT", str(tmp_path / "data"))
    openminion_config = OpenMinionConfig()
    openminion_config.agents = {
        "claim-ledger": AgentProfileConfig(name="claim-ledger", provider="openai")
    }
    openminion_config.default_agent = "claim-ledger"
    openminion_config.providers.openai.api_key_env = PROVIDER_KEY_ENV
    openminion_config.providers.openai.base_url = provider.base_url
    openminion_config.runtime.process_mode = "single-process"
    openminion_config.runtime.daemon_auto_start = False
    openminion_config.storage.path = str(tmp_path / "state.db")
    config_path = tmp_path / "agents.json"
    save_config(openminion_config, str(config_path))
    return str(config_path)
