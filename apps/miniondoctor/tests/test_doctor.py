from contextlib import redirect_stdout, redirect_stderr
import io
import os
from types import SimpleNamespace
from unittest.mock import patch
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import yaml

from openminion.base.config.paths import resolve_data_root, resolve_home_root

from doctor import agent_roots, classify_failure, interpret_turn, main, prepare_agent_config, sanitize_url

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
SECRET = "test-secret-value-12345"
INLINE = "sk-test-inline-secret-9876"


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path != "/v1/chat/completions":
            return self.send_error(404)
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append(body)
        mode = self.server.mode
        if mode in ("swap_symlink", "swap_hardlink", "swap_fifo") and len(self.server.calls) == 1:
            self.server.report.unlink(missing_ok=True)
            if mode == "swap_symlink":
                self.server.report.symlink_to(self.server.config)
            elif mode == "swap_fifo":
                os.mkfifo(self.server.report)
            else:
                self.server.report.hardlink_to(self.server.config)
        if mode == "replace_config" and len(self.server.calls) == 1:
            replacement = self.server.config.with_suffix(".new")
            data = yaml.safe_load(self.server.config.read_text())
            data["agents"]["openminion"]["default_model"] = "changed-model"
            replacement.write_text(yaml.safe_dump(data))
            replacement.replace(self.server.config)
        if mode == "change_config" and len(self.server.calls) == 2:
            with self.server.config.open("a") as config:
                config.write("# concurrent edit\n")
        if mode == "reject_retry" and len(self.server.calls) == 2:
            return self.reply(400, (FIXTURES / "unknown-400.json").read_bytes())
        if mode == "auth" and self.headers.get("Authorization") != "Bearer good-test-key":
            return self.reply(401, (FIXTURES / "auth-401.json").read_bytes())
        if mode == "already_set" and len(self.server.calls) == 1:
            return self.reply(400, json.dumps({"error": {
                "message": "temperature must be 0.2.", "param": "temperature",
                "code": "unsupported_value", "type": "invalid_request_error"}}).encode())
        if mode == "limit":
            return self.reply(400, json.dumps({"error": {
                "message": "max_output_tokens must be 32.", "param": "max_output_tokens",
                "code": "unsupported_value", "type": "invalid_request_error"}}).encode())
        if mode == "unknown400":
            return self.reply(400, (FIXTURES / "unknown-400.json").read_bytes())
        if mode == "slow":
            time.sleep(3)
        elif body.get("temperature", 1) != 1:
            return self.reply(400, (FIXTURES / "temperature-400.json").read_bytes())
        content = self.headers["Authorization"] if mode == "echo" else "PONG"
        if mode == "echo_aliases":
            content = self.server.aliases
        if mode == "echo_token":
            content = "echo " + self.headers["Authorization"].removeprefix("Bearer ")
        completion = {
            "id": "chatcmpl-test", "object": "chat.completion", "created": 1800000000,
            "model": "different-model" if mode == "model_mismatch" else body["model"],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content},
                         "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 6, "completion_tokens": 1, "total_tokens": 7},
        }
        self.reply(200, json.dumps(completion).encode())

    def reply(self, status, data):
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


class DoctorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        cls.addClassCleanup(cls.server.server_close)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.shutdown)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.path = self.directory / "config.yaml"
        self.report = self.directory / "report.json"
        self.server.calls = []
        self.server.mode = "normal"
        self.cfg = yaml.safe_load((ROOT / "examples/llmctl.savant.yaml").read_text())
        self.cfg["providers"]["openai"].update(
            base_url=f"http://127.0.0.1:{self.server.server_port}/v1", api_key_env="MD_TEST_KEY")
        self.cfg["llmctl"].update(timeouts={"request_timeout_sec": 1},
                                  retries={"max_retries": 0, "backoff_ms": 1})

    def invoke(self, *options, key=SECRET, command="diagnose", extra_env=None):
        env = {"HOME": str(self.directory), "TMPDIR": str(self.directory),
               "PYTHONDONTWRITEBYTECODE": "1", "NO_PROXY": "*"}
        if key:
            env["MD_TEST_KEY"] = key
        if extra_env:
            env.update(extra_env)
        return subprocess.run([sys.executable, str(ROOT / "doctor.py"), command,
                               "--config", self.path.name, *options], cwd=self.directory,
                              env=env, text=True, capture_output=True, timeout=12)

    def check_run(self, expected, *options, key=SECRET):
        before = yaml.safe_dump(self.cfg).encode()
        self.path.write_bytes(before)
        proc = self.invoke("--json", self.report.name, *options, key=key)
        self.assertEqual(proc.returncode, expected, proc.stdout + proc.stderr)
        self.assertTrue(self.report.is_file())
        raw = self.report.read_text()
        for secret in (SECRET, INLINE):
            self.assertNotIn(secret, raw + proc.stdout + proc.stderr)
        report = json.loads(raw)
        self.assertEqual(report["config"]["path"], self.path.name)
        self.assertEqual(report["config"]["sha256"], hashlib.sha256(before).hexdigest())
        self.assertEqual(before, self.path.read_bytes())
        return report, proc.stdout

    def test_classify_real_temperature_fixture(self):
        error = json.loads((FIXTURES / "temperature-400-sdk.json").read_text())
        d = classify_failure(dict(ok=False, error=error, generation_defaults={"temperature": 0.2}))
        self.assertEqual(d["class"], "parameter_constraint")
        self.assertEqual(d["parameter"], "temperature")
        self.assertEqual(d["required"], 1.0)
        self.assertEqual(d["observed"], 0.2)
        self.assertIn("temperature", d["summary"])

    def test_classify_auth_timeout_unknown_400_ok(self):
        for status, kind in [(401, "auth_error"), (504, "timeout"), (400, "unknown_400"),
                             (404, "model_not_found"), (500, "provider_error")]:
            result = {"error": {"details": {"status_code": status}}}
            self.assertEqual(classify_failure(result)["class"], kind)
        self.assertEqual(classify_failure({"ok": True})["class"], "ok")

    def test_constraints_require_a_single_value(self):
        details = {"upstream_param": "top_p", "status_code": 400}
        for msg in ("must be 1 or 2", "must be 0.1-0.9", "must be 1e3", "must be 1 to 5",
                    "must be 1 or must be 2"):
            self.assertEqual(classify_failure({"error": dict(message=msg, details=details)})["class"],
                             "unknown_400")
        for field, number in [("top_p", "0.8"), ("max_output_tokens", "32")]:
            details["upstream_param"] = field
            error = dict(message=f"Only supports {number}.", details=details)
            self.assertEqual(classify_failure({"error": error})["required"], float(number))

    def test_end_to_end_temperature_fix_with_fake_provider(self):
        report, _ = self.check_run(0)
        self.assertFalse(report["baseline"]["ok"])
        self.assertEqual(report["diagnosis"]["class"], "parameter_constraint")
        self.assertEqual(report["diagnosis"]["required"], 1.0)
        fix = report["remediation"]
        self.assertTrue(fix["verified"])
        self.assertTrue(fix["retry"]["ok"])
        self.assertIn("PONG", fix["retry"]["response_excerpt"])
        self.assertTrue(fix["original_config_unchanged"])
        first, second = self.server.calls
        self.assertEqual(first["temperature"], 0.2)
        self.assertEqual(second, {**first, "temperature": 1.0})

    def test_auth_failure_is_classified_without_fix(self):
        self.server.mode = "auth"
        report, _ = self.check_run(1)
        self.assertEqual(report["diagnosis"]["class"], "auth_error")
        self.assertIsNone(report["remediation"])

    def test_timeout_is_classified(self):
        self.server.mode = "slow"
        report, _ = self.check_run(1)
        self.assertEqual(report["diagnosis"]["class"], "timeout")
        self.assertTrue(report["diagnosis"]["retryable"])
        self.assertEqual(len(self.server.calls), 1)

    def test_unknown_400_is_not_auto_fixed(self):
        self.server.mode = "unknown400"
        report, _ = self.check_run(1)
        self.assertEqual(report["diagnosis"]["class"], "unknown_400")
        self.assertIsNone(report["remediation"])

    def test_ok_path_exits_zero(self):
        self.cfg["llmctl"]["generation_defaults"]["temperature"] = 1.0
        report, stdout = self.check_run(0)
        self.assertEqual(report["status"], "ok")
        self.assertTrue(report["baseline"]["ok"])
        self.assertIn("No incompatibility detected", stdout)

    def test_redaction_strips_api_key_from_config(self):
        self.server.mode = "echo"
        provider = self.cfg["providers"]["openai"]
        del provider["api_key_env"]
        provider["api_key"] = INLINE
        report, stdout = self.check_run(0, key=None)
        self.assertIn("[REDACTED]", stdout)
        self.assertIn("[REDACTED]", report["remediation"]["retry"]["response_excerpt"])

    def test_missing_config_file_exits_2_and_invalid_yaml_exits_2(self):
        for data in (None, "providers: ["):
            if data:
                self.path.write_text(data)
            proc = self.invoke()
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(len(proc.stderr.splitlines()), 1)
            self.assertNotIn("Traceback", proc.stderr)

    def test_config_hash_unchanged_and_temp_dir_not_left_behind(self):
        self.cfg["agents"]["openminion"]["generation_defaults"] = {"temperature": 0.5}
        report, _ = self.check_run(0)
        self.assertEqual(report["diagnosis"]["observed"], 0.5)
        self.assertEqual(len(report["remediation"]["changed"]), 2)
        self.assertEqual(set(self.directory.iterdir()), {self.path, self.report})

    def test_no_fix_quiet(self):
        report, stdout = self.check_run(1, "--no-fix", "--quiet")
        self.assertEqual(stdout, "unresolved\n")
        self.assertIsNone(report["remediation"])
        self.assertEqual(len(self.server.calls), 1)

    def test_failed_retry_is_unresolved(self):
        self.server.mode = "reject_retry"
        report, _ = self.check_run(1)
        self.assertEqual(report["status"], "unresolved")
        self.assertFalse(report["remediation"]["verified"])
        self.assertEqual(len(self.server.calls), 2)

    def test_concurrent_edit_prevents_verification(self):
        self.server.mode = "change_config"
        self.server.config = self.path
        self.path.write_text(yaml.safe_dump(self.cfg))
        proc = self.invoke("--json", self.report.name)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("WARNING", proc.stderr)
        report = json.loads(self.report.read_text())
        self.assertEqual(report["status"], "unresolved")
        self.assertTrue(report["remediation"]["retry"]["ok"])
        self.assertFalse(report["remediation"]["verified"])
        self.assertFalse(report["remediation"]["original_config_unchanged"])

    def test_missing_key_unknown_agent_and_config_as_report(self):
        before = yaml.safe_dump(self.cfg)
        self.path.write_text(before)
        for options in [(), ("--agent", "bad"), ("--json", self.path.name)]:
            proc = self.invoke(*options, key=None)
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(len(proc.stderr.splitlines()), 1)
        self.assertEqual(self.path.read_text(), before)
        self.assertFalse(self.server.calls)

    def test_constraint_belongs_to_structured_parameter(self):
        for param, message, expected in [
            ("temperature", "temperature is invalid when top_p is set. top_p must be 1.", None),
            ("temperature", "TOP_K conflicts with temperature. Only supports 0.2.", None),
            ("temperature", "With seed enabled temperature must be 1.", None),
            ("temperature", "temperature must be 1. Temperature must be 2.", None),
            ("temperature", "Top_p is unset. TEMPERATURE must be 0.2.", None),
            ("top_p", "top_p must be 1.", 1.0),
            ("top_p", "Only supports 0.8.", 0.8),
        ]:
            with self.subTest(message=message):
                details = dict(status_code=400, upstream_param=param, upstream_message=message)
                d = classify_failure({"error": dict(message=message, details=details)})
                if expected is None:
                    self.assertEqual(d["class"], "unknown_400")
                    self.assertFalse(d["remediable"])
                else:
                    self.assertEqual(d["class"], "parameter_constraint")
                    self.assertEqual(d["parameter"], param)
                    self.assertEqual(d["required"], expected)
                    self.assertTrue(d["remediable"])

    def test_sdk_auth_error(self):
        err = dict(code="AUTH_ERROR", message="invalid key", details={})
        self.assertEqual(classify_failure({"error": err})["class"], "auth_error")

    def test_sanitize_url(self):
        self.assertEqual(sanitize_url("https://a:b@[::1]:123/v1?token=x#frag"),
                         "https://[::1]:123/v1")

    def test_reject_url_credentials_before_probe(self):
        self.cfg["providers"]["openai"]["base_url"] = (
            f"https://user:DUMMY_PASSWORD@127.0.0.1:{self.server.server_port}/v1")
        self.path.write_text(yaml.safe_dump(self.cfg))
        proc = self.invoke("--json", self.report.name)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("base_url must be an http(s) URL without embedded credentials", proc.stderr)
        self.assertNotIn("DUMMY_PASSWORD", proc.stdout + proc.stderr)
        self.assertNotIn("user:", proc.stdout + proc.stderr)
        self.assertFalse(self.report.exists())
        self.assertFalse(self.server.calls)

    def test_routing_rejected_before_probe(self):
        for block, field in [(self.cfg["llmctl"], "routing_defaults"),
                             (self.cfg["agents"]["openminion"], "routing")]:
            block[field] = {"primary": {"provider": "openai", "model": "other"}}
            self.path.write_text(yaml.safe_dump(self.cfg))
            proc = self.invoke()
            self.assertEqual(proc.returncode, 2)
            self.assertIn("Routing is not supported", proc.stderr)
            self.assertFalse(self.server.calls)
            del block[field]

    def test_token_override_prevents_remediation(self):
        self.server.mode = "limit"
        report, stdout = self.check_run(1)
        self.assertEqual(report["diagnosis"]["class"], "parameter_constraint")
        self.assertEqual(report["diagnosis"]["required"], 32.0)
        self.assertEqual(report["diagnosis"]["observed"], 64)
        self.assertEqual(report["config"]["effective_max_output_tokens"], 64)
        self.assertEqual(self.server.calls[0]["max_tokens"], 64)
        self.assertFalse(report["diagnosis"]["remediable"])
        self.assertIsNone(report["remediation"])
        self.assertEqual(report["status"], "unresolved")
        self.assertIn("not auto-remediated", stdout)
        self.assertEqual(len(self.server.calls), 1)

    def test_response_identity_and_demo_retries(self):
        example = yaml.safe_load((ROOT / "examples/llmctl.savant.yaml").read_text())
        self.assertEqual(example["llmctl"]["retries"], {"max_retries": 0, "backoff_ms": 1})
        report, _ = self.check_run(0)
        for response in (report["baseline"], report["remediation"]["retry"]):
            self.assertEqual(response["model"], "subq-savant-1.4")
            self.assertEqual(response["provider"], "openai")
        self.assertNotIn("warning", report["diagnosis"])

    def test_sdk_destination_mismatch_warns_and_url_is_sanitized(self):
        self.path.write_text(yaml.safe_dump(self.cfg))
        response = SimpleNamespace(ok=False, latency_ms=10, output_text="", provider="proxy",
                                   model="alias", error=SimpleNamespace(
                                       code="AUTH_ERROR", message="Denied",
                                       details={"url": "https://u:pass@example.org/v1?q=123#token"}))
        argv = ["doctor", "diagnose", "--config", str(self.path), "--json", str(self.report)]
        with patch.dict(os.environ, {"MD_TEST_KEY": SECRET}, clear=True), patch.object(
                sys, "argv", argv), patch("doctor.LLMCTL.from_config") as sdk, redirect_stdout(io.StringIO()):
            sdk.return_value.client.return_value.complete.return_value = response
            self.assertEqual(main(), 1)
        report = json.loads(self.report.read_text())
        self.assertIn("warning", report["diagnosis"])
        self.assertEqual(report["baseline"]["error"]["details"]["url"], "https://example.org/v1")

    def test_agent_config_copy(self):
        source = self.directory / "agents.json"
        data = {"agents": {"openminion": {}}, "storage": {"path": "/original/db"},
                "runtime": {"ipc_port": 4567, "memory_root_path": "/prior/memory"}, "gateway": {"port": 2345}}
        original = json.dumps(data).encode()
        source.write_bytes(original)
        temp = self.directory / "copy"
        copied = prepare_agent_config(original, temp, "openminion", set())
        self.assertEqual(copied, temp / ".openminion/agents.json")
        data["runtime"].update(memory_root_path="", session_archive_root_path="")
        data["identity"] = {"db_path": "", "bundle_root": "", "root": ""}
        data["storage"].update(backend="sqlite", postgres_url="", path=str(copied.parent / "state/openminion.db"))
        self.assertTrue((copied.parent / "state").is_dir())
        self.assertEqual(json.loads(copied.read_text()), data)
        self.assertEqual(source.read_bytes(), original)

    def test_agent_config_errors(self):
        self.path.write_text(yaml.safe_dump(self.cfg))
        source = self.directory / "agents.json"
        for data, expected in [(None, "not found"), ("{", "Expecting"), ('{"agents":{}}', "Unknown agent")]:
            if data:
                source.write_text(data)
            proc = self.invoke("--agent-config", source.name, command="agent")
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(len(proc.stderr.splitlines()), 1)
            self.assertIn(expected, proc.stderr)
        self.assertFalse(self.server.calls)

    def test_agent_calls_decorated_probe_and_redacts_reply(self):
        source = self.directory / "agents.json"
        original = json.dumps({"agents": {"openminion": {}}, "api_key": INLINE}).encode()
        source.write_bytes(original)
        self.path.write_text(yaml.safe_dump(self.cfg))
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--prompt", "Be brief.", "--json", str(self.report)]
        stdout = io.StringIO()
        with patch.dict(os.environ, {"MD_TEST_KEY": SECRET, "NO_PROXY": "*"}, clear=True), \
                patch.object(sys, "argv", argv), patch("openminion.Agent") as agent, redirect_stdout(stdout):
            def run(message, *, timeout_seconds):
                self.assertEqual(timeout_seconds, 240)
                self.assertIn(str(self.path), message)
                self.assertTrue(message.endswith("Be brief."))
                probe = agent.call_args.kwargs["tools"][0]
                self.assertEqual(probe.tool_decl.name, "miniondoctor_probe")
                with self.assertRaises(ValueError):
                    probe(str(source))
                raw = probe(str(self.path))
                self.assertEqual(json.loads(raw)["status"], "remediated")
                self.assertEqual(probe(str(self.path)), raw)
                return SimpleNamespace(text=f"fixed {SECRET} {INLINE}", session_id="session",
                                       run_state="completed", metadata={"tool_calls": [{}]})

            agent.return_value.__enter__.return_value.run.side_effect = run
            self.assertEqual(main(), 0)
            self.assertFalse(Path(agent.call_args.kwargs["config_path"]).exists())
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(len(self.server.calls), 2)
        self.assertIn("Original agent config unchanged", stdout.getvalue())
        self.assertIn("parameter_constraint", stdout.getvalue())
        raw = self.report.read_text()
        for secret in (INLINE, SECRET):
            self.assertNotIn(secret, stdout.getvalue() + raw)
        self.assertEqual(json.loads(raw)["agent_turn"], {"ok": True, "session_id": "session",
                         "run_state": "completed",
                         "tool_calls": 1, "reply_excerpt": "fixed [REDACTED] [REDACTED]"})

    def test_agent_missing_tool_and_failed_reply(self):
        source = self.directory / "agents.json"
        source.write_text('{"agents":{"openminion":{}}}')
        self.path.write_text(yaml.safe_dump(self.cfg))
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {"MD_TEST_KEY": SECRET, "NO_PROXY": "*"}, clear=True), \
                patch.object(sys, "argv", argv), patch("openminion.Agent") as agent, \
                redirect_stdout(stdout), redirect_stderr(stderr):
            run = agent.return_value.__enter__.return_value.run
            run.return_value = SimpleNamespace(text="Skipped")
            self.assertEqual(main(), 1)
            self.assertFalse(self.report.exists())
            self.assertFalse(self.server.calls)
            self.assertIn("No miniondoctor_probe report", stderr.getvalue())

            def fail_after_probe(message, *, timeout_seconds):
                agent.call_args.kwargs["tools"][0](str(self.path))
                raise RuntimeError(SECRET)

            run.side_effect = fail_after_probe
            self.assertEqual(main(), 1)
        report = json.loads(self.report.read_text())
        self.assertEqual(report["status"], "remediated")
        self.assertFalse(report["agent_turn"]["ok"])
        self.assertNotIn(SECRET, stdout.getvalue() + stderr.getvalue() + self.report.read_text())

    def test_ambiguous_and_unnamed_constraints_are_rejected(self):
        for message in (
            "temperature is invalid when top-p is set. top-p must be 1.",
            "temperature is invalid when max_completion_tokens is set. max_completion_tokens must be 100.",
            "max_completion_tokens must be 100.",
            "With logprobs enabled temperature must be 1.",
            "With vendor-option enabled temperature must be 1.",
            "When custom_setting is active temperature must be 1.",
            "temperature is invalid. Must be 1.",
            "This service only supports 0.8.",
        ):
            with self.subTest(message=message):
                details = dict(status_code=400, upstream_param="temperature", upstream_message=message)
                d = classify_failure({"error": {"details": details}})
                self.assertEqual(d["class"], "unknown_400")
                self.assertFalse(d["remediable"])

    def test_constraint_prefers_upstream_over_sdk_wrapper(self):
        for param, message, value in [
            ("temperature", "temperature must be 1", 1.0),
            ("temperature", "temperature must be 1.", 1.0),
            ("temperature", "must be 1", 1.0),
            ("top_p", "Only supports 0.8.", 0.8),
            ("top_p", "TOP-P must be 0.8!", 0.8),
        ]:
            with self.subTest(message=message):
                details = dict(status_code=400, upstream_param=param, upstream_message=message)
                wrapper = f"openai request failed with HTTP 400: Unsupported value: {message}"
                d = classify_failure({"error": dict(message=wrapper, details=details)})
                self.assertEqual(d["class"], "parameter_constraint")
                self.assertEqual(d["required"], value)
        details = dict(status_code=400, upstream_param="temperature", upstream_message="  ")
        error = dict(message="temperature must be 1", details=details)
        self.assertEqual(classify_failure({"error": error})["required"], 1.0)

    def test_block_scalar_key_echo_is_redacted(self):
        self.server.mode = "echo"
        yaml_text = yaml.safe_dump(self.cfg).replace("api_key_env: MD_TEST_KEY",
                                                    f"api_key: |\n      {INLINE}")
        self.assertEqual(yaml.safe_load(yaml_text)["providers"]["openai"]["api_key"], INLINE + "\n")
        self.path.write_text(yaml_text)
        proc = self.invoke("--json", self.report.name, key=None)
        self.assertEqual(proc.returncode, 0)
        report = self.report.read_text()
        self.assertNotIn(INLINE, proc.stdout + proc.stderr + report)
        self.assertIn("[REDACTED]", proc.stdout)
        self.assertIn("[REDACTED]", report)

    def test_raw_and_trimmed_credentials_collected(self):
        from doctor import collect_secrets
        secrets = set()
        with patch.dict(os.environ, {"MD_TEST_KEY": f" {SECRET} "}, clear=True):
            collect_secrets({"api_key": INLINE + "\n", "api_key_env": "MD_TEST_KEY"}, secrets)
        self.assertEqual(secrets, {INLINE, INLINE + "\n", SECRET, f" {SECRET} "})

    def test_malformed_base_urls_rejected_without_disclosure(self):
        for url in ("user:DUMMY-PWD@provider.invalid/v1", "https:/user:DUMMY-PWD@provider.invalid/v1",
                    "https://user:DUMMY-PWD#more@host.invalid/v1",
                    "https://user:DUMMY-PWD?x=1@host.invalid/v1",
                    "https://host.invalid:DUMMY-PWD/v1", "https://host.invalid:65536/v1",
                    "https://user:123#more@host.invalid/v1", "https://host.invalid/v1?a=@x",
                    "https://user@foo@host.invalid/v1",
                    "https://user:DUMMY-PWD@provider.invalid/v1", "ftp://provider.invalid/v1",
                    "https://provider.invalid/user:DUMMY-PWD@host", "https://bad host/v1",
                    "https://:8000/v1", "https://[DUMMY-PWD]/v1"):
            with self.subTest(url=url):
                self.cfg["providers"]["openai"]["base_url"] = url
                self.path.write_text(yaml.safe_dump(self.cfg))
                proc = self.invoke("--json", self.report.name)
                self.assertEqual(proc.returncode, 2)
                self.assertIn("base_url must be an http(s) URL without embedded credentials", proc.stderr)
                self.assertNotIn("DUMMY-PWD", proc.stdout + proc.stderr)
                self.assertFalse(self.report.exists())
                self.assertFalse(self.server.calls)

    def test_token_limit_observed_after_agent_budget(self):
        self.server.mode = "limit"
        self.cfg["llmctl"]["generation_defaults"]["max_output_tokens"] = 128
        self.cfg["agents"]["openminion"]["budgets"] = {"max_output_tokens": 48}
        for requested, effective in [(64, 48), (24, 24)]:
            report, _ = self.check_run(1, "--max-output-tokens", str(requested))
            self.assertEqual(report["diagnosis"]["observed"], effective)
            self.assertEqual(report["config"]["effective_max_output_tokens"], effective)
            self.assertEqual(self.server.calls[-1]["max_tokens"], effective)
            self.assertIsNone(report["remediation"])
        self.assertEqual(len(self.server.calls), 2)

    def test_provider_model_alone_is_insufficient(self):
        del self.cfg["agents"]["openminion"]["default_model"]
        del self.cfg["llmctl"]["default_model"]
        self.assertTrue(self.cfg["providers"]["openai"]["model"])
        self.path.write_text(yaml.safe_dump(self.cfg))
        proc = self.invoke()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Missing model: set llmctl.default_model or agents.openminion.default_model",
                      proc.stderr)
        self.assertFalse(self.server.calls)

    def test_only_completed_turn_with_report_and_reply_passes(self):
        report = {"status": "remediated"}
        for state in ("completed", "cancelled", "failed", None):
            result = SimpleNamespace(run_state=state, text="reply", raw={"ok": True})
            turn = interpret_turn(result, report)
            self.assertEqual(turn["run_state"], state)
            self.assertEqual(turn["ok"], state == "completed")
            self.assertFalse(interpret_turn(result, None)["ok"])
        for result in (None, SimpleNamespace(text="reply"),
                       SimpleNamespace(run_state="completed", text="  ")):
            self.assertFalse(interpret_turn(result, report)["ok"])

    def test_agent_failures_before_and_after_probe(self):
        source = self.directory / "agents.json"
        source.write_text('{"agents":{"openminion":{}}}')
        self.path.write_text(yaml.safe_dump(self.cfg))
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {"MD_TEST_KEY": SECRET, "NO_PROXY": "*"}, clear=True), \
                patch.object(sys, "argv", argv), patch("openminion.Agent") as agent, \
                redirect_stdout(stdout), redirect_stderr(stderr):
            agent.side_effect = RuntimeError(SECRET)
            self.assertEqual(main(), 1)
            agent.side_effect = None
            run = agent.return_value.__enter__.return_value.run
            run.side_effect = TimeoutError(SECRET)
            self.assertEqual(main(), 1)
            self.assertFalse(self.server.calls)
            self.assertFalse(self.report.exists())
            self.assertIn("Agent reply failed (TimeoutError).", stderr.getvalue())
            self.assertNotIn(SECRET, stderr.getvalue())

            def failed_turn(message, *, timeout_seconds):
                agent.call_args.kwargs["tools"][0](str(self.path))
                return SimpleNamespace(run_state="failed", text="Turn failed", raw={})

            run.side_effect = failed_turn
            self.assertEqual(main(), 1)
        report = json.loads(self.report.read_text())
        self.assertEqual(report["status"], "remediated")
        self.assertEqual(report["agent_turn"]["run_state"], "failed")
        self.assertFalse(report["agent_turn"]["ok"])
        self.assertIn("run_state", stdout.getvalue())
        self.assertNotIn("turn      PASS", stdout.getvalue())

    def test_subject_must_match_parameter(self):
        for param, message, value in [
            ("temperature", "temperature is invalid; topP must be 0.8.", None),
            ("temperature", "With temperature enabled, max completion tokens must be 100.", None),
            ("temperature", "top-p must be 1.", None),
            ("temperature", "temperature must be 1. temperature must be 2.", None),
            ("temperature", "temperature must be 1. 'temperature' must be 1.", None),
            ("temperature", "'temperature' must be 1", 1.0),
            ("temperature", '"temperature" must be 1.', 1.0),
            ("top_p", "topP only supports 0.8.", 0.8),
            ("max_output_tokens", '"maxOutputTokens" must be 100.', 100.0),
            ("temperature", "temperature must be 1 or 2", None),
        ]:
            with self.subTest(message=message):
                details = dict(status_code=400, upstream_param=param, upstream_message=message)
                d = classify_failure({"error": {"details": details}})
                self.assertEqual(d["class"], "unknown_400" if value is None else "parameter_constraint")
                self.assertEqual(d["required"], value)

    def test_sanitize_url_rejects_malformed_authorities(self):
        for url in ("https://user:DUMMY-PWD#more@host.invalid/v1",
                    "https://user:DUMMY-PWD?x=1@host.invalid/v1",
                    "https://user:DUMMY-PWD/v1", "https://user:123#more@host.invalid/v1",
                    "https://user@other@host.invalid", "https://host.invalid/v1?a=@x",
                    "https://host.invalid/user@x", "https://[bad]/", "ftp://host.invalid",
                    "https:/user:DUMMY-PWD@host.invalid", "user:DUMMY-PWD@host.invalid"):
            self.assertEqual(sanitize_url(url), "[invalid url]")

    def test_replacement_during_baseline_uses_original_snapshot_for_retry(self):
        self.server.mode = "replace_config"
        self.server.config = self.path
        before = yaml.safe_dump(self.cfg).encode()
        self.path.write_bytes(before)
        proc = self.invoke("--json", self.report.name)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("WARNING", proc.stderr)
        self.assertIn("changed-model", self.path.read_text())
        first, second = self.server.calls
        self.assertEqual(first["model"], "subq-savant-1.4")
        self.assertEqual(second, {**first, "temperature": 1.0})
        report = json.loads(self.report.read_text())
        self.assertEqual(report["config"]["path"], self.path.name)
        self.assertEqual(report["config"]["sha256"], hashlib.sha256(before).hexdigest())
        self.assertEqual(report["status"], "unresolved")
        self.assertFalse(report["remediation"]["original_config_unchanged"])
        self.assertFalse(report["remediation"]["verified"])

    def test_nonpositive_agent_budgets_rejected(self):
        for budget in (0, -1):
            self.cfg["agents"]["openminion"]["budgets"] = {"max_output_tokens": budget}
            self.path.write_text(yaml.safe_dump(self.cfg))
            proc = self.invoke()
            self.assertEqual(proc.returncode, 2)
            self.assertEqual(len(proc.stderr.splitlines()), 1)
            self.assertIn("agents.openminion.budgets.max_output_tokens must be positive", proc.stderr)
            self.assertFalse(self.server.calls)

    def test_any_conditional_or_ambiguous_match_vetoes_remediation(self):
        first = "temperature must be 1."
        mixed = first + " When top_p is set, temperature must be 0.5."
        for message, defaults in [
            (mixed, {}),
            (mixed, {"temperature": 0.2, "top_p": 0.8}),
            (first + " With top_p enabled, temperature must be 1.", {}),
            (first + " temperature must be 2.", {}),
            ("temperature must be 1 if streaming is enabled.", {}),
            *[(f"{cue} streaming, temperature must be 1.", {})
              for cue in ("IF", "When", "unless", "while", "except")],
        ]:
            with self.subTest(message=message, defaults=defaults):
                details = dict(status_code=400, upstream_param="temperature", upstream_message=message)
                d = classify_failure({"error": {"details": details}, "generation_defaults": defaults})
                self.assertEqual(d["class"], "unknown_400")
                self.assertFalse(d["remediable"])
        details = dict(status_code=400, upstream_param="temperature", upstream_message=f"{first} {first}")
        d = classify_failure({"error": {"details": details}})
        self.assertEqual(d["class"], "unknown_400")
        self.assertFalse(d["remediable"])

    def test_agent_runtime_env_redaction_and_single_snapshot(self):
        runtime_key = "sk-runtime-secret-12345"
        source = self.directory / "agents.json"
        data = {"agents": {"openminion": {}},
                "providers": {"openai": {"api_key_env": "OPENAI_COMPATIBLE_API_KEY"}},
                "runtime": {"env": {"OPENAI_COMPATIBLE_API_KEY": f" {runtime_key}\n",
                                    "OTHER_TOKEN": "another-sensitive-value"}}}
        original = json.dumps(data).encode()
        source.write_bytes(original)
        self.path.write_text(yaml.safe_dump(self.cfg))
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, {"MD_TEST_KEY": SECRET, "NO_PROXY": "*"}, clear=True), \
                patch.object(sys, "argv", argv), patch("openminion.Agent") as agent, \
                patch.object(Path, "read_bytes", autospec=True, side_effect=Path.read_bytes) as reads, \
                redirect_stdout(stdout), redirect_stderr(stderr):
            def run(message, *, timeout_seconds):
                probe = agent.call_args.kwargs["tools"][0]
                probe(str(self.path))
                return SimpleNamespace(run_state="completed", text=f"{runtime_key} another-sensitive-value")

            agent.return_value.__enter__.return_value.run.side_effect = run
            self.assertEqual(main(), 0)
            self.assertEqual(sum(call.args == (source,) for call in reads.call_args_list), 2)
        self.assertEqual(source.read_bytes(), original)
        raw = self.report.read_text()
        for secret in (runtime_key, "another-sensitive-value"):
            self.assertNotIn(secret, stdout.getvalue() + stderr.getvalue() + raw)
        self.assertIn("[REDACTED]", stdout.getvalue())
        self.assertEqual(json.loads(raw)["agent_turn"]["reply_excerpt"], "[REDACTED] [REDACTED]")

    def test_already_configured_value_is_not_retried(self):
        self.server.mode = "already_set"
        report, stdout = self.check_run(1)
        self.assertEqual(report["status"], "unresolved")
        self.assertIsNone(report["remediation"])
        diagnosis = report["diagnosis"]
        self.assertEqual(diagnosis["class"], "parameter_constraint")
        self.assertFalse(diagnosis["remediable"])
        self.assertIn("configuration already sets temperature = 0.2", diagnosis["summary"])
        self.assertIn("not auto-remediated: configured temperature already equals the required value", stdout)
        self.assertEqual(len(self.server.calls), 1)

    def test_base_url_query_and_fragment_rejected(self):
        for suffix in ("?api-version=2025", "#frag", "?", "#"):
            self.cfg["providers"]["openai"]["base_url"] = "https://host.invalid/v1" + suffix
            self.path.write_text(yaml.safe_dump(self.cfg))
            proc = self.invoke("--json", self.report.name)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("base_url must not contain a query or fragment", proc.stderr)
            self.assertFalse(self.report.exists())
            self.assertFalse(self.server.calls)

    def test_only_whole_message_constraints_qualify(self):
        for message, expected in [
            ("temperature must be 1. When top_p is set, temperature must be omitted.", None),
            ("With streaming enabled, temperature must be 1.", None),
            ("temperature must be 1 when top_p is set.", None),
            ("temperature is invalid: temperature must be 1.", None),
            ("Using a preset, temperature must be 1.", None),
            ("With temperature must be 1.", None),
            ("Unsupported value: 'temperature' must be 1.", 1.0),
            ("openai request failed with HTTP 400: Unsupported value: temperature must be 1", 1.0),
            ('Bad parameter: "temperature" only supports 0.8!', None),
            ('Invalid value: "temperature" only supports 0.8!', 0.8),
            ("temperature must be 1", 1.0),
            ("Only supports 0.8.", 0.8),
        ]:
            with self.subTest(message=message):
                details = dict(status_code=400, upstream_param="temperature", upstream_message=message)
                d = classify_failure({"error": {"details": details},
                                      "generation_defaults": {"temperature": 0.2, "top_p": 0.8}})
                self.assertEqual(d["class"], "unknown_400" if expected is None else "parameter_constraint")
                self.assertEqual(d["required"], expected)
                self.assertEqual(d["remediable"], expected is not None)

    def test_runtime_secrets_follow_names_and_minimum_length(self):
        from doctor import collect_secrets
        secrets = set()
        data = {"runtime": {"env": {"MODE": "unresolved", "OPENMINION_TRACE_REQUESTS": "1",
                                   "api_KEY": "short", "servicePassword": "long-password",
                                   "CUSTOM": "special-value", "other": "ordinary-value"}},
                "providers": {"openai": {"api_key_env": "CUSTOM"}}}
        with patch.dict(os.environ, {"GEMINI_API_KEY": " trimmed-value\n"}, clear=True):
            collect_secrets(data, secrets)
        self.assertEqual(secrets, {"long-password", "special-value", " trimmed-value\n", "trimmed-value"})

    def test_implicit_key_and_runtime_env_preserve_failed_status(self):
        implicit = "sk-implicit-openai-123"
        runtime = "sk-runtime-test-456"
        custom = "sk-custom-runtime-789"
        self.cfg["providers"]["openai"]["api_key_env"] = "CUSTOM_PROVIDER_AUTH"
        self.server.mode = "auth"
        self.path.write_text(yaml.safe_dump(self.cfg))
        digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        source = self.directory / "agents.json"
        data = {"agents": {"openminion": {"provider": "openai"}},
                "runtime": {"env": {"MODE": "unresolved", "OPENMINION_TRACE_REQUESTS": "1",
                                    "SERVICE_SECRET": runtime, "CUSTOM_PROVIDER_AUTH": custom,
                                    "HASH_TOKEN": digest[:12],
                                    "OTHER_KEY": "unresolved"}}}
        source.write_text(json.dumps(data))
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        stdout, stderr = io.StringIO(), io.StringIO()
        env = {"CUSTOM_PROVIDER_AUTH": SECRET, "OPENAI_API_KEY": implicit, "NO_PROXY": "*"}
        tool_reports = []
        with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", argv), \
                patch("openminion.Agent") as agent, redirect_stdout(stdout), redirect_stderr(stderr):
            def run(message, *, timeout_seconds):
                tool_reports.append(json.loads(agent.call_args.kwargs["tools"][0](str(self.path))))
                return SimpleNamespace(run_state="completed", text=f"{implicit} {runtime} {custom}")

            agent.return_value.__enter__.return_value.run.side_effect = run
            self.assertEqual(main(), 1)
        raw = self.report.read_text()
        for key in (implicit, runtime, custom):
            self.assertNotIn(key, stdout.getvalue() + stderr.getvalue() + raw)
        self.assertIn("[REDACTED] [REDACTED]", stdout.getvalue())
        self.assertIn(digest[:12], stdout.getvalue())
        report = json.loads(raw)
        self.assertTrue(report["agent_turn"]["ok"])
        self.assertEqual(report["agent_turn"]["reply_excerpt"], "[REDACTED] [REDACTED] [REDACTED]")
        for result in (report, tool_reports[0]):
            self.assertEqual(result["status"], "unresolved")
            self.assertEqual(result["config"]["model"], "subq-savant-1.4")
            self.assertEqual(result["config"]["sha256"], digest)

    def test_agent_rejects_non_sqlite_storage_before_turn(self):
        source = self.directory / "agents.json"
        self.path.write_text(yaml.safe_dump(self.cfg))
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source)]
        url = "postgresql://dummy:private@localhost/test"
        for storage, env, expected in [
            ({"postgres_url": url}, {}, "storage.postgres_url is set"),
            ({"backend": "postgres"}, {}, "only the sqlite storage backend"),
            ({}, {"OPENMINION_STORAGE_BACKEND": "postgres"}, "only the sqlite storage backend"),
            ({}, {"OPENMINION_STORAGE_POSTGRES_URL": url}, "storage.postgres_url is set"),
            ({}, {" OPENMINION_STORAGE_BACKEND ": " postgres "}, "only the sqlite storage backend"),
            ({}, {" OPENMINION_STORAGE_POSTGRES_URL ": url}, "storage.postgres_url is set"),
        ]:
            source.write_text(json.dumps({"agents": {"openminion": {}}, "storage": storage}))
            stderr = io.StringIO()
            with patch.dict(os.environ, {"MD_TEST_KEY": SECRET, **env}, clear=True), \
                    patch.object(sys, "argv", argv), patch("openminion.Agent") as agent, redirect_stderr(stderr):
                self.assertEqual(main(), 2)
                agent.assert_not_called()
            self.assertIn(expected, stderr.getvalue())
            self.assertNotIn("private", stderr.getvalue())
        self.assertFalse(self.server.calls)

    def test_readme_setup_and_agent_share_home(self):
        section = (ROOT / "README.md").read_text().split("### Prepare a config")[1]
        commands = section.split("```sh")
        setup = shlex.split(commands[1].split("```")[0], comments=True)
        agent = shlex.split(commands[2].split("```")[0])
        home = setup[setup.index("--home-root") + 1]
        self.assertEqual(home, "$HOME")
        path = agent[agent.index("--agent-config") + 1]
        self.assertEqual(Path(path).expanduser(), Path(os.path.expandvars(home)) / ".openminion/agents.json")
        self.assertIn("openminion --home-root <dir> setup", section)
        self.assertIn("--agent-config <dir>/.openminion/agents.json", section)

    def test_constraint_templates_and_truncation(self):
        for message, expected in [
            ("For HTTP/2, temperature must be 1.", None),
            ("For API 2, temperature must be 1.", None),
            ("topP must be 0.8.", None),
            ("Invalid value: `temperature` must be 1.", 1.0),
            ("other_sdk request failed with HTTP 400: 'temperature' only supports 0.8", 0.8),
            ("openai request failed with HTTP 400: Only supports 0.8.", 0.8),
            ("openai request failed with HTTP 400: openai request failed with HTTP 400: must be 1", None),
            ("temperature must be 1.".ljust(512), None),
            ("temperature".ljust(502) + "must be 1", 1.0),
            ("temperature".ljust(503) + "must be 1", None),
        ]:
            for use_upstream in (True, False):
                with self.subTest(message=message, upstream=use_upstream):
                    details = dict(status_code=400, upstream_param="temperature")
                    if use_upstream:
                        details["upstream_message"] = message
                    error = dict(message="temperature must be 1" if use_upstream else message, details=details)
                    diagnosis = classify_failure({"error": error})
                    self.assertEqual(diagnosis["class"], "unknown_400" if expected is None else "parameter_constraint")
                    self.assertEqual(diagnosis["required"], expected)

    def test_temporary_agent_roots_restore_on_failure_and_success(self):
        data = self.directory / ".openminion"
        previous = {"OPENMINION_HOME": "/prior", "OPENMINION_DATA_ROOT": "/prior/data"}
        with patch.dict(os.environ, previous, clear=True):
            with self.assertRaises(TimeoutError):
                with agent_roots(data):
                    home = resolve_home_root(config_path=str(data / "agents.json"))
                    self.assertEqual(home, self.directory)
                    self.assertEqual(resolve_data_root(home), data)
                    raise TimeoutError()
            self.assertEqual(dict(os.environ), previous)
        with patch.dict(os.environ, {}, clear=True):
            with agent_roots(data):
                self.assertEqual(resolve_home_root(), self.directory)
                self.assertEqual(resolve_data_root(self.directory), data)
            self.assertNotIn("OPENMINION_HOME", os.environ)
            self.assertNotIn("OPENMINION_DATA_ROOT", os.environ)

    def test_numeric_inline_and_padded_env_credentials_on_all_outputs(self):
        self.server.mode = "echo_token"
        source = self.directory / "agents.json"
        source.write_text('{"agents":{"openminion":{}},"runtime":{"memory_root_path":"/prior/memory"}}')
        provider = self.cfg["providers"]["openai"]
        del provider["api_key_env"]
        self.cfg["llmctl"]["generation_defaults"]["temperature"] = 1.0
        for field, value, key in [("api_key", 123456789012345, None),
                                  ("api_key_env", " MD_TEST_KEY ", SECRET)]:
            with self.subTest(field=field):
                provider[field] = value
                self.path.write_text(yaml.safe_dump(self.cfg))
                del provider[field]
                secret = key or str(value)
                proc = self.invoke("--json", self.report.name, key=key)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("echo [REDACTED]", proc.stdout)
                self.assertNotIn(secret, proc.stdout + proc.stderr + self.report.read_text())
                if key:
                    self.assertIn("MD_TEST_KEY = set", proc.stdout)
                reports = [json.loads(self.report.read_text())]
                argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                        "--json", str(self.report)]
                env = {"NO_PROXY": "*", "OPENMINION_HOME": "/prior", "OPENMINION_DATA_ROOT": "/prior/data"}
                if key:
                    env["MD_TEST_KEY"] = key
                stdout, stderr = io.StringIO(), io.StringIO()
                with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", argv), \
                        patch("openminion.Agent") as agent, redirect_stdout(stdout), redirect_stderr(stderr):
                    def run(message, *, timeout_seconds):
                        data = Path(agent.call_args.kwargs["config_path"]).parent
                        self.assertEqual(resolve_home_root(), data.parent)
                        self.assertEqual(resolve_data_root(data.parent), data)
                        self.assertEqual(json.loads((data / "agents.json").read_text())["runtime"]["memory_root_path"], "")
                        reports.append(json.loads(agent.call_args.kwargs["tools"][0](str(self.path))))
                        return SimpleNamespace(run_state="completed", text=secret)

                    agent.return_value.__enter__.return_value.run.side_effect = run
                    self.assertEqual(main(), 0)
                    self.assertEqual(os.environ["OPENMINION_HOME"], "/prior")
                    self.assertEqual(os.environ["OPENMINION_DATA_ROOT"], "/prior/data")
                reports.append(json.loads(self.report.read_text()))
                self.assertEqual(len(reports), 3)
                self.assertNotIn(secret, stdout.getvalue() + stderr.getvalue() + json.dumps(reports))
                self.assertEqual(reports[-1]["agent_turn"]["reply_excerpt"], "[REDACTED]")
                for report in reports:
                    self.assertEqual(report["baseline"]["response_excerpt"], "echo [REDACTED]")
                    if key:
                        self.assertEqual(report["config"]["api_key_env"], "MD_TEST_KEY")

    def test_runtime_env_padded_names_mask_tool_and_agent_output(self):
        source = self.directory / "agents.json"
        custom = "sk-padded-runtime-12345"
        numeric = 123456789012345
        data = {"agents": {"openminion": {}}, "providers": {"openai": {"api_key_env": "CUSTOM_AUTH"}},
                "runtime": {"env": {" CUSTOM_AUTH ": f" {custom} ", " SERVICE_TOKEN ": numeric}}}
        source.write_text(json.dumps(data))
        self.cfg["providers"]["openai"]["api_key_env"] = "CUSTOM_AUTH"
        self.cfg["llmctl"]["generation_defaults"]["temperature"] = 1.0
        self.path.write_text(yaml.safe_dump(self.cfg))
        self.server.mode = "echo_token"
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        stdout, stderr = io.StringIO(), io.StringIO()
        tool_reports = []
        env = {"CUSTOM_AUTH": SECRET, "NO_PROXY": "*"}
        with patch.dict(os.environ, env, clear=True), patch.object(sys, "argv", argv), \
                patch("openminion.Agent") as agent, redirect_stdout(stdout), redirect_stderr(stderr):
            def run(message, *, timeout_seconds):
                # Simulate SDK runtime.env taking precedence after secret collection.
                with patch.dict(os.environ, {"CUSTOM_AUTH": custom}):
                    tool_reports.append(agent.call_args.kwargs["tools"][0](str(self.path)))
                return SimpleNamespace(run_state="completed", text=f"{custom} {numeric}")

            agent.return_value.__enter__.return_value.run.side_effect = run
            self.assertEqual(main(), 0)
        raw = self.report.read_text()
        for secret in (custom, str(numeric)):
            self.assertNotIn(secret, stdout.getvalue() + stderr.getvalue() + raw + tool_reports[0])
        self.assertIn("echo [REDACTED]", stdout.getvalue())
        self.assertEqual(json.loads(tool_reports[0])["baseline"]["response_excerpt"], "echo [REDACTED]")
        self.assertEqual(json.loads(raw)["agent_turn"]["reply_excerpt"], "[REDACTED] [REDACTED]")

    def test_sdk_memory_and_archive_roots_ignore_both_runtime_overrides(self):
        from openminion.base.config.io import load_config
        from openminion.services.agent.memory.capsule import resolve_memory_root
        from openminion.services.context.session import resolve_session_archive_root

        runtime = {"memory_root_path": "/prior/memory", "session_archive_root_path": "/prior/archive"}
        data = {"agents": {"openminion": {}}, "runtime": runtime, "system": {"runtime": runtime}}
        copied = prepare_agent_config(json.dumps(data).encode(), self.directory, "openminion", set())
        prepared = json.loads(copied.read_text())
        for section in (prepared["runtime"], prepared["system"]["runtime"]):
            self.assertEqual(section["memory_root_path"], "")
            self.assertEqual(section["session_archive_root_path"], "")
        with agent_roots(copied.parent):
            cfg = load_config(str(copied))
            root = resolve_data_root(resolve_home_root())
            self.assertEqual(root, copied.parent)
            for resolver in (resolve_memory_root, resolve_session_archive_root):
                path = resolver(config=cfg, config_path=copied, storage_path=Path(cfg.storage.path),
                                data_root=root)
                self.assertTrue(path.is_relative_to(root), path)

    def test_yaml_edit_after_tool_invalidates_agent_verification(self):
        source = self.directory / "agents.json"
        source.write_text('{"agents":{"openminion":{}}}')
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        for temperature in (0.2, 1.0):
            self.cfg["llmctl"]["generation_defaults"]["temperature"] = temperature
            self.path.write_text(yaml.safe_dump(self.cfg))
            stdout, stderr = io.StringIO(), io.StringIO()
            tool_reports = []
            with patch.dict(os.environ, {"MD_TEST_KEY": SECRET, "NO_PROXY": "*"}, clear=True), \
                    patch.object(sys, "argv", argv), patch("openminion.Agent") as agent, \
                    redirect_stdout(stdout), redirect_stderr(stderr):
                def run(message, *, timeout_seconds):
                    tool_reports.append(json.loads(agent.call_args.kwargs["tools"][0](str(self.path))))
                    with self.path.open("a") as stream:
                        stream.write("# concurrent edit after probe\n")
                    return SimpleNamespace(run_state="completed", text="Finished")

                agent.return_value.__enter__.return_value.run.side_effect = run
                self.assertEqual(main(), 1)
            self.assertIn("WARNING", stderr.getvalue())
            self.assertNotIn("Original configuration unchanged", stdout.getvalue())
            report = json.loads(self.report.read_text())
            self.assertTrue(report["agent_turn"]["ok"])
            self.assertEqual(report["status"], "unresolved")
            self.assertIn("configuration changed", report["diagnosis"]["warning"])
            if temperature == 0.2:
                self.assertTrue(tool_reports[0]["remediation"]["verified"])
                self.assertFalse(report["remediation"]["verified"])
                self.assertFalse(report["remediation"]["original_config_unchanged"])
            else:
                self.assertEqual(tool_reports[0]["status"], "ok")
                self.assertIsNone(report["remediation"])

    def test_process_credential_aliases_and_padded_name_only(self):
        self.cfg["providers"]["openai"]["api_key_env"] = "CUSTOM_AUTH"
        self.cfg["llmctl"]["generation_defaults"]["temperature"] = 1.0
        self.path.write_text(yaml.safe_dump(self.cfg))
        padded = "dummy-padded-credential"
        for env in ({"CUSTOM_AUTH": SECRET, " CUSTOM_AUTH ": padded},
                    {" CUSTOM_AUTH ": padded}):
            self.server.mode = "echo_aliases"
            self.server.aliases = " / ".join(env.values())
            proc = self.invoke("--json", self.report.name, key=None, extra_env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            raw = self.report.read_text()
            report = json.loads(raw)
            self.assertTrue(report["config"]["api_key_present"])
            self.assertIn("CUSTOM_AUTH = set", proc.stdout)
            expected = " / ".join(["[REDACTED]"] * len(env))
            self.assertEqual(report["baseline"]["response_excerpt"], expected)
            self.assertIn(expected, proc.stdout)
            for value in env.values():
                self.assertNotIn(value, proc.stdout + proc.stderr + raw)
        self.assertEqual(len(self.server.calls), 2)

    def test_all_sdk_setup_credentials_and_runtime_aliases_are_masked(self):
        from openminion.modules.llm.setup_catalog import list_setup_presets
        from doctor import SDK_KEY_ENVS, collect_secrets

        names = {preset.credential_env for preset in list_setup_presets() if preset.credential_env}
        self.assertIn("ANTHROPIC_COMPATIBLE_API_KEY", names)
        self.assertTrue(names.issubset(SDK_KEY_ENVS))
        env = {f" {name} ": f" dummy-value-{name} " for name in names}
        env[" SERVICE_TOKEN "] = " process-dummy-value "
        secrets = set()
        with patch.dict(os.environ, env, clear=True):
            collect_secrets({"runtime": {"env": {"SERVICE_TOKEN": "runtime-dummy-value"}}}, secrets)
        for value in env.values():
            self.assertIn(value, secrets)
            self.assertIn(value.strip(), secrets)
        self.assertIn("runtime-dummy-value", secrets)

    def test_identity_resolvers_and_env_restoration(self):
        from openminion.base.config.io import load_config
        from openminion.base.config.runtime.identity import (
            resolve_identity_db_from_env, resolve_identity_root_from_env,
        )

        identity = {"db_path": "/prior/identity.db", "bundle_root": "/old/bundle", "root": "/old/root"}
        original = json.dumps({"agents": {"openminion": {}}, "identity": identity}).encode()
        copied = prepare_agent_config(original, self.directory, "openminion", set())
        self.assertEqual(json.loads(copied.read_text())["identity"], dict.fromkeys(identity, ""))
        expected = copied.parent / "identity"
        previous = {"OPENMINION_IDENTITY_DB": "/prior/from-env.db",
                    "OPENMINION_IDENTITY_ROOT": "/prior/from-env"}
        for env in (previous, {}):
            with patch.dict(os.environ, env, clear=True):
                with agent_roots(copied.parent):
                    cfg = load_config(str(copied))
                    self.assertEqual(Path(os.environ["OPENMINION_IDENTITY_ROOT"]), expected)
                    self.assertEqual(Path(os.environ["OPENMINION_IDENTITY_DB"]), expected / "identity.db")
                    self.assertEqual(resolve_identity_root_from_env(configured_root=cfg.identity.bundle_root),
                                     expected)
                    self.assertEqual(resolve_identity_db_from_env(configured_db=cfg.identity.db_path,
                                                                  configured_root=cfg.identity.bundle_root),
                                     expected / "identity.db")
                self.assertEqual(dict(os.environ), env)

    def test_report_alias_swap_preserves_input_and_removes_staging_file(self):
        before = yaml.safe_dump(self.cfg).encode()
        self.path.write_bytes(before)
        self.server.config = self.path
        self.server.report = self.report
        for mode in ("swap_symlink", "swap_hardlink"):
            self.server.mode = mode
            self.server.calls = []
            self.report.write_text("previous report")
            proc = self.invoke("--json", self.report.name)
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertIn("Report path", proc.stderr)
            self.assertTrue(self.server.calls)
            self.assertEqual(self.path.read_bytes(), before)
            self.assertTrue(self.report.samefile(self.path))
            self.assertEqual(self.report.is_symlink(), mode == "swap_symlink")
            self.assertEqual(set(self.directory.iterdir()), {self.path, self.report})
            self.report.unlink()

    def test_report_refuses_dangling_symlink_before_probe(self):
        self.path.write_text(yaml.safe_dump(self.cfg))
        target = self.directory / "absent"
        self.report.symlink_to(target)
        proc = self.invoke("--json", self.report.name)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("symlink", proc.stderr)
        self.assertFalse(target.exists())
        self.assertFalse(self.server.calls)

    def test_report_replaces_existing_file_without_truncating_other_links(self):
        self.report.write_text("old contents")
        other = self.directory / "previous"
        other.hardlink_to(self.report)
        report, _ = self.check_run(0)
        self.assertEqual(report["status"], "remediated")
        self.assertEqual(other.read_text(), "old contents")
        self.assertFalse(other.samefile(self.report))

    def test_agent_roots_remove_and_restore_padded_aliases(self):
        from openminion.base.config.runtime.identity import resolve_identity_db_from_env

        data = self.directory / ".openminion"
        previous = {}
        for name in ("OPENMINION_HOME", "OPENMINION_DATA_ROOT", "OPENMINION_IDENTITY_ROOT",
                     "OPENMINION_IDENTITY_DB"):
            previous[name] = "/prior/canonical"
            previous[f" {name} "] = "/old/id.db"
        with patch.dict(os.environ, previous, clear=True):
            with agent_roots(data):
                self.assertTrue(all(k == k.strip() for k in os.environ))
                self.assertEqual(resolve_identity_db_from_env(), data / "identity/identity.db")
                self.assertEqual(resolve_home_root(), self.directory)
                self.assertEqual(resolve_data_root(self.directory), data)
            self.assertEqual(dict(os.environ), previous)

    def test_agent_storage_checks_normalized_runtime_env(self):
        with patch.dict(os.environ, {}, clear=True):
            for section in ({"runtime": {"env": {" OPENMINION_STORAGE_BACKEND ": "postgres"}}},
                            {"system": {"runtime": {"env": {" OPENMINION_STORAGE_POSTGRES_URL ": "private"}}}}):
                data = {"agents": {"openminion": {}}, **section}
                with self.assertRaisesRegex(ValueError, "only.*sqlite"):
                    prepare_agent_config(json.dumps(data).encode(), self.directory, "openminion", set())

    def test_agent_notes_follow_temp_database(self):
        from openminion.base.config.io import load_config
        from openminion.modules.brain.runtime.improvement.notes import SelfImprovementEngine

        source = {"agents": {"openminion": {}},
                  "self_improvement": {"enabled": True, "notes_path": "/prior/notes"}}
        copied = prepare_agent_config(json.dumps(source).encode(), self.directory, "openminion", set())
        self.assertEqual(json.loads(copied.read_text())["self_improvement"], {"enabled": True, "notes_path": ""})
        with agent_roots(copied.parent):
            engine = SelfImprovementEngine.from_config(load_config(str(copied)))
            self.assertEqual(engine.notes_root, copied.parent / "state/notes")

    def test_retry_model_mismatch_is_unresolved(self):
        self.server.mode = "model_mismatch"
        report, stdout = self.check_run(1)
        self.assertEqual(report["status"], "unresolved")
        self.assertIn("warning", report["diagnosis"])
        fix = report["remediation"]
        self.assertTrue(fix["retry"]["ok"])
        self.assertEqual(fix["retry"]["model"], "different-model")
        self.assertTrue(fix["original_config_unchanged"])
        self.assertFalse(fix["verified"])
        self.assertIn("verified  no", stdout)

    def test_successful_baseline_model_mismatch_is_unresolved(self):
        self.server.mode = "model_mismatch"
        self.cfg["llmctl"]["generation_defaults"]["temperature"] = 1.0
        report, stdout = self.check_run(1)
        self.assertNotIn("No incompatibility detected", stdout)
        self.assertTrue(report["baseline"]["ok"])
        self.assertIn("warning", report["diagnosis"])
        self.assertEqual(report["status"], "unresolved")

    def test_report_fifo_rejected_before_probe_and_publication(self):
        self.path.write_text(yaml.safe_dump(self.cfg))
        self.server.report = self.report
        os.mkfifo(self.report)
        for mode in ("normal", "swap_fifo"):
            self.server.mode = mode
            proc = self.invoke("--json", self.report.name)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("regular file", proc.stderr)
            self.assertTrue(self.report.is_fifo())
            self.assertEqual(bool(self.server.calls), mode == "swap_fifo")
            self.assertEqual(set(self.directory.iterdir()), {self.report, self.path})
            self.report.unlink()

    def test_structured_auth_precedes_timeout_text(self):
        for details in ({"status_code": 401, "upstream_code": "invalid_api_key"},
                        {"status_code": 403}, {"upstream_code": "authentication_error"}, {}):
            error = dict(message="Session timeout", details=details,
                         code="PROVIDER_ERROR" if details else "AUTH_ERROR")
            diagnosis = classify_failure({"error": error})
            self.assertEqual(diagnosis["class"], "auth_error")
            self.assertFalse(diagnosis["retryable"])

    def test_blank_padded_credential_overrides_nonempty_alias(self):
        self.path.write_text(yaml.safe_dump(self.cfg))
        proc = self.invoke("--json", self.report.name, extra_env={" MD_TEST_KEY ": "  "})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("provider credential missing: set MD_TEST_KEY", proc.stderr)
        self.assertNotIn(SECRET, proc.stdout + proc.stderr)
        self.assertFalse(self.report.exists())
        self.assertFalse(self.server.calls)

    def test_runtime_only_credential_reaches_probe(self):
        source = self.directory / "agents.json"
        source.write_text(json.dumps({"agents": {"openminion": {}},
                                      "runtime": {"env": {" MD_TEST_KEY ": f" {SECRET} "}}}))
        self.path.write_text(yaml.safe_dump(self.cfg))
        self.server.mode = "echo_token"
        argv = ["doctor", "agent", "--config", str(self.path), "--agent-config", str(source),
                "--json", str(self.report)]
        stdout = io.StringIO()
        with patch.dict(os.environ, {"NO_PROXY": "*"}, clear=True), patch.object(sys, "argv", argv), \
                patch("openminion.Agent") as agent, redirect_stdout(stdout):
            def run(message, *, timeout_seconds):
                agent.call_args.kwargs["tools"][0](str(self.path))
                return SimpleNamespace(run_state="completed", text="Finished")

            agent.return_value.__enter__.return_value.run.side_effect = run
            self.assertEqual(main(), 0)
            self.assertNotIn("MD_TEST_KEY", os.environ)
        raw = self.report.read_text()
        self.assertNotIn(SECRET, stdout.getvalue() + raw)
        report = json.loads(raw)
        self.assertTrue(report["config"]["api_key_present"])
        self.assertIn("MD_TEST_KEY = set", stdout.getvalue())
        self.assertEqual(report["remediation"]["retry"]["response_excerpt"], "echo [REDACTED]")
