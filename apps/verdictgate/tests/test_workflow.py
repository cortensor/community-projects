"""Offline tests for the precheck, real SDK declarations, and archived evidence."""

from base64 import b64decode, b64encode
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import Message
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import openminion

from src.agent import AgentToolResult, AgentTrace, Execution
from src.archive import RunPayload, payload_hash, read_and_verify, write_and_verify
from src.fixtures import encode_challenge, fetch_fixture, fixture_challenge
from src.models import BODY_LIMIT, HEADER_LIMIT, LIVE_ORIGIN, RunInputs, Snapshot
from src.tools import Workflow
from src.verdict_client import NoRedirect, capture, fetch_live


def checks(case="match", budget=25_000, transport=None):
    inputs = RunInputs(target="Monad", budget_atomic=budget, source="fixture", fixture=case)
    workflow = Workflow(inputs, transport=transport)
    while workflow.gate.next_step:
        workflow.observe(workflow.gate.next_step)
    return workflow


def replace_probe(header, body=b""):
    def transport(inputs, step):
        if step == "challenge":
            return capture(step, 402, 0, body, [] if header is None else [header])
        return fetch_fixture(inputs, step)
    return transport


class PrecheckTests(unittest.TestCase):
    def test_normal_quote_passes_at_budget_boundary(self):
        flow = checks(budget=20_000)
        report = flow.gate.report
        self.assertEqual(report.outcome, "clear")
        self.assertEqual(report.catalog, report.challenge)
        self.assertEqual(report.challenge.amount_atomic, 20_000)
        self.assertEqual(report.challenge.network, "eip155:8453")
        self.assertFalse(report.payment_made)
        self.assertIsNone(report.risk_score)
        self.assertEqual([s.status for s in flow.gate.snapshots], [200, 200, 402])

    def test_price_mismatch_holds_and_keeps_both_quotes(self):
        report = checks("price-mismatch").gate.report
        self.assertEqual((report.outcome, report.reason), ("hold", "terms_mismatch"))
        self.assertEqual(report.differences, ["amount_atomic"])
        self.assertEqual(report.catalog.amount_atomic, 20_000)
        self.assertEqual(report.challenge.amount_atomic, 30_000)

    def test_network_asset_recipient_scheme_and_timeout_mismatch(self):
        cases = [
            ("network", "eip155:1", "network"),
            ("asset", "0x" + "1" * 40, "asset"),
            ("payTo", "0x" + "2" * 40, "pay_to"),
            ("scheme", "upto", "scheme"),
            ("maxTimeoutSeconds", 45, "timeout_seconds"),
        ]
        for key, value, field in cases:
            with self.subTest(field=field):
                header = encode_challenge(fixture_challenge(**{key: value}))
                report = checks(transport=replace_probe(header)).gate.report
                self.assertEqual(report.outcome, "hold")
                self.assertEqual(report.differences, [field])

    def test_garbage_challenge_is_visible(self):
        report = checks("garbage").gate.report
        self.assertEqual((report.outcome, report.reason), ("hold", "invalid_challenge"))
        self.assertIn("base64", report.detail)

    def test_service_down_skips_catalog_and_probe(self):
        flow = checks("down")
        self.assertEqual(flow.gate.report.reason, "service_unavailable")
        self.assertEqual([s.step for s in flow.gate.snapshots], ["health"])

    def test_budget_exceeded_skips_unpaid_probe(self):
        flow = checks(budget=19_999)
        self.assertEqual(flow.gate.report.reason, "budget_exceeded")
        self.assertIsNone(flow.gate.report.challenge)
        self.assertEqual([s.step for s in flow.gate.snapshots], ["health", "catalog"])

    def test_403_and_429_stop_at_every_stage_even_if_tools_call_again(self):
        for stop in ("health", "catalog", "challenge"):
            for status, reason in [(403, "access_denied"), (429, "rate_limited")]:
                with self.subTest(step=stop, status=status):
                    sent = []

                    def transport(inputs, step):
                        sent.append(step)
                        return Snapshot(step=step, status=status) if step == stop else fetch_fixture(inputs, step)

                    flow = checks(transport=transport)
                    previous = sent.copy()
                    for step in ["health", "catalog", "challenge"]:
                        flow.observe(step)
                    self.assertEqual(flow.gate.report.reason, reason)
                    self.assertEqual(sent, previous)
                    self.assertEqual(sent[-1], stop)

    def test_live_transport_failure_holds(self):
        flow = checks(transport=lambda inputs, step: Snapshot(step=step, error="URLError/TimeoutError"))
        self.assertEqual(flow.gate.report.reason, "service_unavailable")
        self.assertIn("TimeoutError", flow.gate.report.detail)

    def test_duplicate_keys_and_payment_headers_hold(self):
        duplicate_json = b64encode(b'{"x402Version":1,"x402Version":2,"accepts":[]}').decode()
        self.assertEqual(checks(transport=replace_probe(duplicate_json)).gate.report.reason, "invalid_challenge")
        header = encode_challenge(fixture_challenge())

        def transport(inputs, step):
            return capture(step, 402, 0, b"", [header, header]) if step == "challenge" else fetch_fixture(inputs, step)

        self.assertIn("single PAYMENT-REQUIRED", checks(transport=transport).gate.report.detail)

    def test_body_only_challenge_and_conflicting_body_fail_closed(self):
        header = encode_challenge(fixture_challenge())
        body = json.dumps(fixture_challenge(amount="30000")).encode()
        for value in (None, header):
            with self.subTest(header=value is not None):
                self.assertEqual(checks(transport=replace_probe(value, body)).gate.report.reason, "invalid_challenge")

    def test_resource_is_bound_to_requested_origin_and_route(self):
        challenge = fixture_challenge()
        challenge["resource"]["url"] += "/different"
        header = encode_challenge(challenge)
        self.assertIn("resource differs", checks(transport=replace_probe(header)).gate.report.detail)

    def test_missing_resource_is_rejected(self):
        challenge = fixture_challenge()
        del challenge["resource"]
        header = encode_challenge(challenge)
        self.assertEqual(checks(transport=replace_probe(header)).gate.report.reason, "invalid_challenge")

    def test_malformed_amounts_block_without_rounding(self):
        for amount in (True, 20_000.0, "20000.0", "2e4", "-1", "+20000", "020000", "0", 2**256):
            with self.subTest(amount=amount):
                header = encode_challenge(fixture_challenge(amount=amount))
                report = checks(transport=replace_probe(header)).gate.report
                self.assertEqual(report.reason, "invalid_challenge")
        integer_header = encode_challenge(fixture_challenge(amount=20_000))
        self.assertEqual(checks(transport=replace_probe(integer_header)).gate.report.outcome, "clear")

    def test_ambiguous_or_unsupported_options_hold(self):
        empty = fixture_challenge()
        empty["accepts"] = []
        duplicate = fixture_challenge()
        duplicate["accepts"] *= 2
        unsupported = fixture_challenge(extra={"assetTransferMethod": "permit2"})
        unknown = fixture_challenge(maxAmountRequired="90000")
        for challenge in (empty, duplicate, unsupported, unknown):
            with self.subTest(challenge=challenge):
                report = checks(transport=replace_probe(encode_challenge(challenge))).gate.report
                self.assertEqual(report.reason, "invalid_challenge")

    def test_catalog_display_price_drift_prevents_probe(self):
        def transport(inputs, step):
            original = fetch_fixture(inputs, step)
            if step != "catalog":
                return original
            body = json.loads(b64decode(original.body_b64))
            body["routes"][0]["price_usd"] = "0.020001"
            return capture(step, 200, 0, json.dumps(body).encode(), [])

        flow = checks(transport=transport)
        self.assertEqual(flow.gate.report.reason, "invalid_catalog")
        self.assertEqual(len(flow.gate.snapshots), 2)

    def test_unexpected_http_200_does_not_yield_a_verdict(self):
        def transport(inputs, step):
            if step == "challenge":
                return capture(step, 200, 0, b'{"risk_score":99}', [])
            return fetch_fixture(inputs, step)

        report = checks(transport=transport).gate.report
        self.assertEqual(report.reason, "unexpected_challenge_http")
        self.assertIsNone(report.risk_score)

    def test_sdk_tools_are_read_only_and_advisory_cannot_override_gate(self):
        workflow = checks("price-mismatch")
        self.assertEqual(openminion.__version__, "0.1.25")
        self.assertEqual(len(workflow.tools()), 4)
        for handler in workflow.tools():
            decl = handler.tool_decl
            self.assertEqual(decl.name, handler.__name__)
            self.assertEqual(decl.min_scope, "READ_ONLY")
            self.assertTrue(decl.idempotent)
            self.assertFalse(decl.dangerous)
        self.assertFalse(workflow.review("CLEAR")["recorded"])
        self.assertTrue(workflow.review("HOLD")["recorded"])
        self.assertEqual(workflow.gate.report.outcome, "hold")

    def test_out_of_order_and_repeated_calls_send_one_probe(self):
        flow = Workflow(RunInputs(target="Monad", budget_atomic=25_000, source="fixture", fixture="match"))
        self.assertEqual(flow.observe("challenge")["next_tool"], "check_verdict_api_health")
        self.assertFalse(flow.gate.snapshots)
        for step in ["health", "health", "catalog", "challenge", "challenge"]:
            flow.observe(step)
        self.assertEqual([s.step for s in flow.gate.snapshots], ["health", "catalog", "challenge"])
        self.assertEqual([e.disposition for e in flow.events],
                         ["out_of_order", "observed", "cached", "observed", "observed", "cached"])


@dataclass
class Response:
    code: int
    headers: Message
    body: bytes

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, limit):
        return self.body[:limit]


class LiveTransportTests(unittest.TestCase):
    def setUp(self):
        self.inputs = RunInputs(target="USDC", budget_atomic=25_000, source="live")

    @patch("src.verdict_client.urllib.request.build_opener")
    def test_only_fixed_unpaid_request_and_case_insensitive_header(self, build):
        header = encode_challenge(fixture_challenge())
        headers = Message()
        headers["pAyMeNt-ReQuIrEd"] = header
        headers["Set-Cookie"] = "should-not-be-archived"
        build.return_value.open.return_value = Response(402, headers, b"{}")
        snap = fetch_live(self.inputs, "challenge")
        request = build.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, LIVE_ORIGIN + "/v1/verdict")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data), {"query": "USDC"})
        self.assertEqual({name.lower() for name, _ in request.header_items()}, {"content-type", "user-agent"})
        self.assertEqual(snap.payment_required, [header])
        self.assertNotIn("Cookie", snap.model_dump_json())
        self.assertIs(build.call_args.args[1], NoRedirect)
        build.return_value.open.assert_called_once()

    @patch("src.verdict_client.urllib.request.build_opener")
    def test_http_error_and_transport_error_without_retry(self, build):
        request_open = build.return_value.open
        request_open.side_effect = HTTPError(LIVE_ORIGIN, 403, "Forbidden", Message(), None)
        self.assertEqual(fetch_live(self.inputs, "health").status, 403)
        request_open.assert_called_once()
        request_open.reset_mock()
        request_open.side_effect = URLError(TimeoutError())
        self.assertIn("TimeoutError", fetch_live(self.inputs, "health").error)
        request_open.assert_called_once()

    def test_oversize_body_or_header_does_not_enter_archive(self):
        for body, headers in [(b"x" * (BODY_LIMIT + 1), []), (b"", ["x" * (HEADER_LIMIT + 1)])]:
            with self.subTest(oversize_header=bool(headers)):
                snapshot = capture("challenge", 402, 0, body, headers)
                self.assertIn("limits", snapshot.error)
                self.assertEqual(snapshot.body_b64, "")
                self.assertEqual(snapshot.payment_required, [])


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "run.json"
        flow = checks()
        now = datetime.now(timezone.utc)
        self.payload = RunPayload(
            run_id="test", started_at=now, finished_at=now, duration_ms=0, sdk_version=openminion.__version__,
            inputs=flow.gate.inputs, execution=Execution(mode="demo", state="completed"),
            observations=flow.gate.snapshots, tool_calls=flow.events, record=flow.gate.report,
        )

    def test_archive_roundtrip_and_external_digest(self):
        archive = write_and_verify(self.path, self.payload)
        self.assertEqual(read_and_verify(self.path, expected_sha256=archive.sha256), archive)
        with self.assertRaisesRegex(ValueError, "expected digest"):
            read_and_verify(self.path, expected_sha256="0" * 64)
        with self.assertRaisesRegex(ValueError, "64 lowercase"):
            read_and_verify(self.path, expected_sha256="坏" * 64)

    def test_archive_refuses_overwrite(self):
        archive = write_and_verify(self.path, self.payload)
        with self.assertRaises(FileExistsError):
            write_and_verify(self.path, self.payload)
        self.assertEqual(read_and_verify(self.path).sha256, archive.sha256)

    def test_tampering_fails_hash(self):
        write_and_verify(self.path, self.payload)
        data = json.loads(self.path.read_text())
        data["payload"]["record"]["outcome"] = "hold"
        self.path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            read_and_verify(self.path)

    def test_rehash_of_an_inconsistent_record_still_fails_replay(self):
        archive = write_and_verify(self.path, self.payload)
        archive.payload.record.outcome = "hold"
        archive.sha256 = payload_hash(archive.payload)
        self.path.write_text(archive.model_dump_json())
        with self.assertRaisesRegex(ValueError, "replay differs"):
            read_and_verify(self.path)

    def test_replay_refuses_evidence_after_terminal_hold(self):
        archive = write_and_verify(self.path, self.payload)
        archive.payload.observations[0].status = 429
        archive.sha256 = payload_hash(archive.payload)
        self.path.write_text(archive.model_dump_json())
        with self.assertRaisesRegex(ValueError, "after a terminal gate"):
            read_and_verify(self.path)

    def test_unproven_agent_completion_cannot_be_written_as_verified(self):
        self.payload.execution = Execution(mode="agent", state="completed", provider="ollama",
                                           model="qwen2.5:3b", model_decision="CLEAR")
        with self.assertRaisesRegex(ValueError, "lacks matching model"):
            write_and_verify(self.path, self.payload)
        self.assertFalse(self.path.exists())

    def test_facade_archive_requires_completed_session_with_native_tool_results(self):
        flow = checks()
        flow.review("CLEAR")
        self.payload.tool_calls = flow.events
        self.payload.execution = Execution(
            mode="agent", state="completed", provider="ollama", model="qwen2.5:3b",
            ollama_version="test", model_digest="0" * 64, sdk_interface="Agent",
            sdk_run_id="test-agent-run", sdk_run_state="completed", model_reply="CLEAR",
            model_decision="CLEAR", agent_trace=AgentTrace(
                session_id=self.payload.run_id, llm_calls=5, input_tokens=100, output_tokens=20,
                tool_results=[
                    AgentToolResult(call_id=f"test-{index}", tool_name=event.name, source="native", ok=True)
                    for index, event in enumerate(flow.events)
                ],
            ),
        )
        archive = write_and_verify(self.path, self.payload)
        self.assertEqual(read_and_verify(self.path, expected_sha256=archive.sha256), archive)
        for invalid in ("failed run", "wrong session", "missing review call", "direct execution", "zero output"):
            with self.subTest(invalid=invalid):
                payload = self.payload.model_copy(deep=True)
                execution = payload.execution
                trace = execution.agent_trace
                if invalid == "failed run":
                    execution.sdk_run_state = "failed"
                elif invalid == "wrong session":
                    trace.session_id = "other"
                elif invalid == "missing review call":
                    trace.tool_results.pop()
                elif invalid == "direct execution":
                    trace.tool_results[-1].source = "direct"
                else:
                    trace.output_tokens = 0
                self.path.write_text(json.dumps({
                    "sha256": payload_hash(payload), "payload": payload.model_dump(mode="json"),
                }))
                with self.assertRaisesRegex(ValueError, "lacks matching model"):
                    read_and_verify(self.path)
