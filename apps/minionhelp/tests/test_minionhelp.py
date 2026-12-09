"""Tests for MinionHelp that need no model key."""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from minionhelp import auth  # noqa: E402
from minionhelp.agent import Answer, Citation, ensure_config, make_tools  # noqa: E402
from minionhelp.approval import parse_approval_decision  # noqa: E402
from minionhelp.docs_store import DocsStore  # noqa: E402


# --- auth: proxy sanitiser -------------------------------------------------

def test_sanitize_proxy_drops_bracketed_ipv6(monkeypatch):
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1,[::1],*[::1],198.19.0.1,fd8b:4f84:7d32:99::1")
    monkeypatch.setenv("NO_PROXY", "localhost,[::1]")
    applied = auth.sanitize_proxy_env()
    assert applied["no_proxy"] == "localhost,127.0.0.1,198.19.0.1,fd8b:4f84:7d32:99::1"
    assert applied["NO_PROXY"] == "localhost"
    # bare IPv6 addresses survive; bracketed/wildcarded ones do not
    assert "::1" in applied["no_proxy"]
    assert "[::1]" not in applied["no_proxy"]
    assert "*[::1]" not in applied["no_proxy"]


def test_sanitize_proxy_empty_is_noop(monkeypatch):
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    assert auth.sanitize_proxy_env() == {}


def test_get_surrogate_parses_access_token(monkeypatch):
    payload = json.dumps({"credentials": [
        {"name": "other", "surrogate": "hsurr:xxx"},
        {"name": "access_token", "surrogate": "hsurr:abc123"},
    ]}).encode()
    response = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(payload) + payload

    class FakeSocket:
        def __init__(self, *a, **k):
            self._buf = response
        def settimeout(self, t): pass
        def connect(self, path): self._path = path
        def sendall(self, data): pass
        def recv(self, n):
            chunk, self._buf = self._buf[:n], self._buf[n:]
            return chunk
        def close(self): pass

    monkeypatch.setattr("socket.socket", FakeSocket)
    assert auth.get_surrogate("custom.groq") == "hsurr:abc123"


def test_get_surrogate_rejects_missing_token(monkeypatch):
    payload = json.dumps({"credentials": []}).encode()
    response = b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n" % len(payload) + payload

    class FakeSocket:
        def __init__(self, *a, **k):
            self._buf = response
        def settimeout(self, t): pass
        def connect(self, path): pass
        def sendall(self, data): pass
        def recv(self, n):
            chunk, self._buf = self._buf[:n], self._buf[n:]
            return chunk
        def close(self): pass

    monkeypatch.setattr("socket.socket", FakeSocket)
    with pytest.raises(RuntimeError, match="no usable surrogate"):
        auth.get_surrogate("custom.groq")


# --- approval decisions ----------------------------------------------------

@pytest.mark.parametrize("text,expected", [
    ("yes", True), ("YES", True), (" y ", True), ("proceed", True),
    ("go", True), ("confirm", True), ("sure", True),
    ("no", False), ("n", False), ("", False), ("maybe", False),
    (None, False), ("stop", False),
])
def test_parse_approval_decision(text, expected):
    assert parse_approval_decision(text) is expected


# --- docs store ------------------------------------------------------------

@pytest.fixture(scope="module")
def store():
    return DocsStore()


def test_search_finds_cortensor_provider_page(store):
    hits = store.search("configure Cortensor provider API key")
    assert hits, "expected at least one hit"
    assert any("cortensor" in h["url"] for h in hits)
    assert all(h["score"] > 0 for h in hits)
    assert all(h["snippet"] for h in hits)


def test_search_finds_quickstart(store):
    hits = store.search("quickstart tool using agent")
    assert hits
    assert any("quickstart" in h["id"] for h in hits)


def test_search_empty_query(store):
    assert store.search("") == []
    assert store.search("the and of") == []


def test_search_results_ranked(store):
    hits = store.search("openminion agent session memory")
    scores = [h["score"] for h in hits]
    assert scores == sorted(scores, reverse=True)


def test_versions_mentioned_includes_installed(store):
    versions = store.versions_mentioned()
    assert "0.1.25" in versions


def test_snapshot_has_manifest_pages(store):
    pages = store._load()
    assert len(pages) >= 40
    assert all(p["url"].startswith("http") for p in pages)


# --- Answer model ----------------------------------------------------------

def test_answer_model_valid():
    ans = Answer(
        answer="Use openminion config init.",
        citations=[Citation(url="https://example.com/docs", quote="run config init")],
        confidence=0.9,
        open_questions=["Is Portal required?"],
    )
    assert ans.confidence == 0.9
    assert ans.citations[0].verified is False


def test_answer_model_rejects_bad_confidence():
    with pytest.raises(Exception):
        Answer(answer="x", confidence=1.5)


def test_answer_model_defaults():
    ans = Answer(answer="x")
    assert ans.citations == []
    assert ans.open_questions == []
    assert ans.confidence == 0.0


# --- tools (no model) ------------------------------------------------------

@pytest.fixture(scope="module")
def tools(tmp_path_factory):
    store = DocsStore()
    return make_tools(store, Path("/tmp/minionhelp-test-config.json"))


def test_search_docs_tool_returns_json(tools):
    import json as _json
    out = _json.loads(tools["search_docs"]("configure Groq provider"))
    assert out["hits"], "expected hits for a Groq config question"
    assert out["hits"][0]["url"].startswith("http")


def test_check_version_tool_reports_installed(tools):
    import json as _json
    out = _json.loads(tools["check_version"]())
    assert out["installed"] == "0.1.25"
    assert "0.1.25" in out["versions_mentioned_in_docs"]


def test_check_config_never_prints_key_values(tools, monkeypatch):
    import json as _json
    monkeypatch.setenv("GROQ_API_KEY", "sk-SECRET-VALUE-12345")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-SECRET-67890")
    out = _json.loads(tools["check_config"]())
    text = _json.dumps(out)
    assert "sk-SECRET-VALUE-12345" not in text
    assert "sk-or-SECRET-67890" not in text
    assert out["keys"]["GROQ_API_KEY"] == "set"
    assert out["keys"]["OPENROUTER_API_KEY"] == "set"
    assert out["keys"]["CORTENSOR_API_KEY"] == "unset"


def test_draft_issue_tool_is_draft_only(tools):
    out = tools["draft_issue"]("Probe title", "Probe body")
    assert "DRAFT" in out and "NOT FILED" in out
    assert "Probe title" in out and "Probe body" in out


# --- config ensure ---------------------------------------------------------

def test_ensure_config_creates_project_config(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENMINION_HOME", raising=False)
    config_path = ensure_config("groq", project_root=tmp_path)
    assert config_path.exists()
    data = json.loads(config_path.read_text())
    assert data["agents"]["openminion"]["provider"] == "groq"
    # The config names the env var (api_key_env) but holds no key value.
    assert data["providers"]["groq"]["api_key"] == ""
    assert data["providers"]["groq"]["api_key_env"] == "GROQ_API_KEY"


def test_ensure_config_patches_provider_and_model(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENMINION_HOME", raising=False)
    config_path = ensure_config("groq", "openai/gpt-oss-120b", project_root=tmp_path)
    data = json.loads(config_path.read_text())
    assert data["agents"]["openminion"]["provider"] == "groq"
    assert data["providers"]["groq"]["model"] == "openai/gpt-oss-120b"
    # The brain's own turn clock (default 300s) must follow the timeout
    # the operator asked for, or it kills the turn first.
    assert data["runtime"]["brain_turn_timeout_seconds"] == 300
    config_path = ensure_config("groq", "openai/gpt-oss-120b", 600,
                                project_root=tmp_path)
    data = json.loads(config_path.read_text())
    assert data["runtime"]["brain_turn_timeout_seconds"] == 600
    # Switching provider patches the same config (SDK reads the provider
    # from the default agent entry, not from Agent(model=...)).
    config_path = ensure_config(
        "openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free",
        project_root=tmp_path,
    )
    data = json.loads(config_path.read_text())
    assert data["agents"]["openminion"]["provider"] == "openrouter"
    assert data["providers"]["openrouter"]["model"] == (
        "nvidia/nemotron-3-ultra-550b-a55b:free"
    )


def test_ensure_config_sandbase_patches_custom_endpoint(tmp_path, monkeypatch):
    # Switching to sandbase must point the config at the custom
    # OpenAI-compatible endpoint (adapter "openai", SandBase base URL),
    # not at a provider id the SDK does not know.
    monkeypatch.delenv("OPENMINION_HOME", raising=False)
    config_path = ensure_config("groq", project_root=tmp_path)
    config_path = ensure_config(
        "sandbase", "deepseek/deepseek-v4.1-flash:free",
        project_root=tmp_path,
    )
    data = json.loads(config_path.read_text())
    assert data["agents"]["openminion"]["provider"] == "openai"
    prov = data["providers"]["openai"]
    assert prov["base_url"] == "https://api.sandbase.ai/v1"
    assert prov["api_key_env"] == "OPENAI_COMPATIBLE_API_KEY"
    assert prov["model"] == "deepseek/deepseek-v4.1-flash:free"
    assert prov["api_key"] == "", "config must hold no key value"
    conn = data["agents"]["openminion"]["model_connections"][
        "custom-openai-compatible"]
    assert conn["default"] is True
    assert conn["provider"] == "openai"
    assert conn["models"] == ["deepseek/deepseek-v4.1-flash:free"]
    assert conn["provider_config_overrides"]["base_url"] == (
        "https://api.sandbase.ai/v1")
    # Switching back to groq restores the native provider.
    config_path = ensure_config("groq", project_root=tmp_path)
    data = json.loads(config_path.read_text())
    assert data["agents"]["openminion"]["provider"] == "groq"


# --- markdown fallback -----------------------------------------------------

def test_is_canned_clarify():
    from minionhelp.agent import CANNED_CLARIFY, is_canned_clarify
    assert is_canned_clarify(CANNED_CLARIFY)
    assert is_canned_clarify("openminion: " + CANNED_CLARIFY)
    assert not is_canned_clarify("Use `openminion config init` to fix it.")
    assert not is_canned_clarify("")


def test_answer_from_markdown_builds_citations_from_call_log():
    from minionhelp.agent import answer_from_markdown
    log = [
        {"tool": "fetch_doc", "url": "https://example.com/a",
         "text": "Cortensor provider setup uses CORTENSOR_API_KEY."},
        {"tool": "search_docs", "query": "cortensor",
         "hits": [{"url": "https://example.com/b", "snippet": "Providers page"}]},
        {"tool": "fetch_doc", "url": "https://example.com/a",
         "text": "duplicate url, must dedupe"},
    ]
    ans = answer_from_markdown(
        "openminion: # Setup\nUse the Cortensor provider.", log)
    assert ans is not None
    assert ans.answer.startswith("# Setup")
    assert "openminion:" not in ans.answer
    assert len(ans.citations) == 2
    assert ans.citations[0].url == "https://example.com/a"
    assert ans.confidence == 0.5
    assert any("fell back" in q for q in ans.open_questions)


def test_answer_from_markdown_returns_none_for_canned():
    from minionhelp.agent import CANNED_CLARIFY, answer_from_markdown
    assert answer_from_markdown(CANNED_CLARIFY, []) is None
    assert answer_from_markdown("openminion: " + CANNED_CLARIFY, []) is None
    assert answer_from_markdown("", []) is None
    # A brain stop notice is not an answer either.
    assert answer_from_markdown(
        "Stopped: turn time limit reached (300s/300s). Continue in a new "
        "turn to resume, or narrow the scope.", []) is None


def test_answer_from_markdown_prefers_fetch_quotes_and_caps_at_three():
    from minionhelp.agent import answer_from_markdown
    log = [
        {"tool": "search_docs", "query": "x",
         "hits": [{"url": f"https://example.com/s{i}",
                   "snippet": f"search snippet {i}"} for i in range(5)]},
        {"tool": "fetch_doc", "url": "https://example.com/f",
         "text": "Source: https://example.com/f\nReal fetched content here."},
    ]
    ans = answer_from_markdown("Some markdown answer.", log)
    assert ans is not None
    assert len(ans.citations) == 3
    # fetch_doc quote first, with the Source: header line stripped.
    assert ans.citations[0].url == "https://example.com/f"
    assert ans.citations[0].quote.startswith("Real fetched content")
    assert "Source:" not in ans.citations[0].quote


def test_call_log_records_search_and_fetch(tools):
    from minionhelp.agent import CALL_LOG, clear_call_log
    clear_call_log()
    tools["search_docs"]("configure Groq provider")
    assert CALL_LOG and CALL_LOG[-1]["tool"] == "search_docs"
    assert CALL_LOG[-1]["hits"], "search log must carry the hits"


# --- approval prompt -------------------------------------------------------

def _load_cli():
    """Load the minionhelp.py CLI script by path (the minionhelp/ package
    shadows it under a plain import)."""
    import importlib.util
    path = Path(__file__).resolve().parent.parent / "minionhelp.py"
    spec = importlib.util.spec_from_file_location("minionhelp_cli", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_approval_auto_approves_handoff_delegates(monkeypatch):
    cli = _load_cli()
    # The brain names the delegate tool after the Handoff ("citation_checker"),
    # not "transfer_to_...". Both shapes auto-approve without touching stdin.
    calls = []
    monkeypatch.setattr("builtins.input", lambda _: calls.append(1) or "no")
    assert cli._approval_prompt("citation_checker", {}, "id-1") is True
    assert cli._approval_prompt("transfer_to_citation_checker", {}, "id-2") is True
    assert calls == [], "delegate approval must not prompt the operator"


def test_approval_prompts_and_denies_on_no(monkeypatch):
    cli = _load_cli()
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert cli._approval_prompt("draft_issue", {"title": "x"}, "id-3") is False


def test_ask_attempt_users_gives_two_retries():
    cli = _load_cli()
    assert cli.ask_attempt_users("demo-q1") == (
        "demo-q1", "demo-q1-r1", "demo-q1-r2")


# --- task_update entry contract (WHAT_WE_LEARNED #8) -------------------------
# The brain's canned clarify ("I could not safely update the task
# conditions...") fires when the entry response carries a MALFORMED
# task_update patch. On a fresh session omitting the patch is SAFE: the
# brain auto-creates a verbatim task. These tests pin that contract
# against the real SDK validation (openminion 0.1.25) so a prompt change
# can never silently re-break it. No model key needed.

from types import SimpleNamespace  # noqa: E402


def _fresh_state():
    return SimpleNamespace(
        resolved_task_context=None,
        task_context_needs_update=False,
        pending_jobs=None,
        task_backed_task_id=None,
        pending_llm_clarify_context=None,
        trace_id="test",
    )


class _Call:
    def __init__(self, name, args):
        self.name = name
        self.arguments = dict(args)
        self.raw_arguments = None


class _Response:
    def __init__(self, calls):
        self.tool_calls = calls
        self.context = {}
        self.text = None
        self.last_detection = None
        self.is_empty = False


_Q1 = "How do I configure the Cortensor provider in OpenMinion?"


def _resolve(args):
    from openminion.modules.brain.loop.context.task_context import (
        resolve_entry_task_update,
    )

    return resolve_entry_task_update(
        _fresh_state(),
        _Response([_Call("search_docs", dict(args))]),
        user_input=_Q1,
        clarify=False,
    )


def test_entry_no_task_update_auto_creates_verbatim_task():
    out = _resolve({"query": "cortensor provider"})
    assert out.revision == 1
    assert out.objective_kind == "verbatim"
    assert out.objective == _Q1


def test_entry_exact_step0_patch_passes():
    out = _resolve({
        "query": "cortensor provider",
        "task_update": {
            "operation": "start",
            "expected_revision": 0,
            "user_quote": _Q1,
            "objective": "Configure the Cortensor provider in OpenMinion.",
        },
    })
    assert out.revision == 1
    assert out.objective.startswith("Configure the Cortensor provider")


@pytest.mark.parametrize("patch", [
    # operation "update" on an absent task
    {"operation": "update", "expected_revision": 0,
     "user_quote": _Q1, "objective": "Configure the Cortensor provider."},
    # wrong revision
    {"operation": "start", "expected_revision": 1,
     "user_quote": _Q1, "objective": "Configure the Cortensor provider."},
    # paraphrased quote (must be a verbatim substring of the user input)
    {"operation": "start", "expected_revision": 0,
     "user_quote": "How to set up Cortensor provider",
     "objective": "Configure the Cortensor provider."},
    # missing objective on a new task
    {"operation": "start", "expected_revision": 0, "user_quote": _Q1},
    # any extra field is forbidden (strict schema)
    {"operation": "start", "expected_revision": 0, "user_quote": _Q1,
     "objective": "Configure the Cortensor provider.", "reason": "new task"},
    # strict types: revision must be an int, not the string "0"
    {"operation": "start", "expected_revision": "0",
     "user_quote": _Q1, "objective": "Configure the Cortensor provider."},
    # cancel plus a tool call is rejected
    {"operation": "cancel", "expected_revision": 0, "user_quote": _Q1},
])
def test_entry_malformed_task_update_raises(patch):
    with pytest.raises((ValueError, Exception)):
        _resolve({"query": "cortensor provider", "task_update": patch})


def test_main_instructions_tell_model_to_omit_task_update_first_turn():
    from minionhelp.agent import MAIN_INSTRUCTIONS

    assert "Do NOT add a task_update argument" in MAIN_INSTRUCTIONS
    assert '"operation": "start", "expected_revision": 0' in MAIN_INSTRUCTIONS


# --- token-budget failure (WHAT_WE_LEARNED #15) ---------------------------
# The 5 Dec Q1 docs turn died with "The task, messages and tool schemas
# exceed the remaining token budget" after 16 LLM calls / 23 tool calls:
# every live fetch failed with IncompleteRead, so the model re-searched
# and re-fetched the same pages and the history compounded to 92,319 of
# the 100,000-token turn budget. These tests pin the three fixes, all
# offline (no model key, no network).

def test_fetch_doc_live_uses_partial_on_incomplete_read(monkeypatch):
    import http.client
    from minionhelp import docs_store

    body = ("<html><body><article>" + "<p>Real page text.</p>" * 200
            + "</article></body></html>").encode()
    partial = body[:5000]

    class FakeResp:
        def read(self):
            raise http.client.IncompleteRead(partial, len(body))
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(docs_store, "build_opener",
                        lambda *a, **k: FakeRespOpener(FakeResp()))
    text = docs_store.fetch_doc_live("https://www.openminion.com/docs/x/")
    assert "Real page text." in text
    assert len(text) > 500


class FakeRespOpener:
    def __init__(self, resp):
        self._resp = resp
    def open(self, req, timeout=None):
        return self._resp


def test_fetch_doc_live_short_partial_still_raises(monkeypatch):
    import http.client
    from minionhelp import docs_store

    class FakeResp:
        def read(self):
            raise http.client.IncompleteRead(b"tiny", 60000)
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    monkeypatch.setattr(docs_store, "build_opener",
                        lambda *a, **k: FakeRespOpener(FakeResp()))
    with pytest.raises(http.client.IncompleteRead):
        docs_store.fetch_doc_live("https://www.openminion.com/docs/x/")


def test_page_text_by_url_matches_with_or_without_trailing_slash(store):
    text = store.page_text_by_url(
        "https://www.openminion.com/docs/concepts/providers")
    assert text is not None and "provider" in text.lower()
    assert store.page_text_by_url("https://example.com/not-in-snapshot/") is None


def test_fetch_doc_falls_back_to_snapshot_when_live_fetch_fails(monkeypatch):
    from minionhelp import docs_store
    from minionhelp.agent import clear_call_log, make_tools

    store = DocsStore()
    tools = make_tools(store, Path("/tmp/minionhelp-test-config.json"))
    monkeypatch.setattr(
        docs_store, "fetch_doc_live",
        lambda url, timeout=30.0: (_ for _ in ()).throw(RuntimeError("boom")))
    # The module imported fetch_doc_live by name into agent.py, so patch there too.
    import minionhelp.agent as agent_mod
    monkeypatch.setattr(
        agent_mod, "fetch_doc_live",
        lambda url, timeout=30.0: (_ for _ in ()).throw(RuntimeError("boom")))
    clear_call_log()
    out = tools["fetch_doc"](
        "https://www.openminion.com/docs/concepts/providers/")
    assert "snapshot" in out.lower()
    assert "provider" in out.lower()
    assert not out.startswith("fetch failed for")


def test_fetch_doc_reports_failure_when_url_not_in_snapshot(monkeypatch):
    from minionhelp.agent import clear_call_log, make_tools
    import minionhelp.agent as agent_mod

    store = DocsStore()
    tools = make_tools(store, Path("/tmp/minionhelp-test-config.json"))
    monkeypatch.setattr(
        agent_mod, "fetch_doc_live",
        lambda url, timeout=30.0: (_ for _ in ()).throw(RuntimeError("boom")))
    clear_call_log()
    out = tools["fetch_doc"]("https://docs-v2.cortensor.network/nope/")
    assert out.startswith("fetch failed for https://docs-v2.cortensor.network/nope/")


def test_answer_from_markdown_returns_none_for_budget_error():
    from minionhelp.agent import answer_from_markdown
    body = ("The task, messages and tool schemas exceed the remaining "
            "token budget. Split the task or increase its budget before "
            "continuing.")
    assert answer_from_markdown(body, []) is None
    assert answer_from_markdown("openminion: " + body, []) is None
    # A real markdown answer still falls back as before.
    assert answer_from_markdown("Use `openminion config init`.", []) is not None


def test_apply_brain_budget_default_sets_200k_when_unset(monkeypatch):
    cli = _load_cli()
    monkeypatch.delenv("OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS", raising=False)
    cli.apply_brain_budget_default()
    assert os.environ["OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS"] == "200000"


def test_apply_brain_budget_default_never_overrides(monkeypatch):
    cli = _load_cli()
    monkeypatch.setenv("OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS", "50000")
    cli.apply_brain_budget_default()
    assert os.environ["OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS"] == "50000"


def test_is_closure_unverified():
    from minionhelp.agent import is_closure_unverified
    notice = ("[act] closure judgment unavailable; turn marked unverified "
              "and stopped. Inspect the closure judge before retrying; "
              "earlier tool side effects may exist.")
    assert is_closure_unverified(notice)
    assert is_closure_unverified("openminion: " + notice)
    assert not is_closure_unverified("Use `openminion config init`.")
    assert not is_closure_unverified("")


def test_answer_from_markdown_returns_none_for_closure_notice():
    from minionhelp.agent import answer_from_markdown, is_closure_unverified
    notice = ("[act] closure judgment unavailable; turn marked unverified "
              "and stopped. Inspect the closure judge before retrying; "
              "earlier tool side effects may exist.")
    assert is_closure_unverified(notice)
    assert answer_from_markdown(notice, []) is None
    assert answer_from_markdown("openminion: " + notice, []) is None


def test_is_brain_stop_notice_covers_all_notice_shapes():
    from minionhelp.agent import CANNED_CLARIFY, is_brain_stop_notice
    assert is_brain_stop_notice(CANNED_CLARIFY)
    assert is_brain_stop_notice(
        "Stopped: turn time limit reached (300s/300s). Continue in a new turn.")
    assert is_brain_stop_notice(
        "The task, messages and tool schemas exceed the remaining token budget.")
    assert is_brain_stop_notice("[act] closure judgment unavailable; turn stopped.")
    assert not is_brain_stop_notice("Use `openminion config init` to fix it.")
    assert not is_brain_stop_notice("")


# --- docs-exploration cap (WHAT_WE_LEARNED #16) ---------------------------

def _fresh_tools():
    from minionhelp.agent import make_tools
    return make_tools(DocsStore(), Path("/tmp/minionhelp-test-config.json"))


def test_docs_cap_nudges_after_eight_calls():
    # Evidence: the good Q1 turn used exactly 8 docs calls (3 search + 5
    # fetch); the spin turn used 34. The 9th call gets the nudge, not
    # new material. Each test builds its own tools: the cap counter is
    # per agent instance, and the shared module fixture must not be
    # polluted by other tests' calls.
    from minionhelp.agent import DOCS_CALL_CAP, DOCS_CAP_NUDGE, clear_call_log

    assert DOCS_CALL_CAP == 8
    tools = _fresh_tools()
    clear_call_log()
    for i in range(8):
        out = tools["search_docs"](f"configure provider {i}")
        assert DOCS_CAP_NUDGE not in out
        assert "hits" in out
    assert tools["search_docs"]("one more query") == DOCS_CAP_NUDGE
    assert tools["fetch_doc"](
        "https://www.openminion.com/docs/concepts/providers/") == DOCS_CAP_NUDGE


def test_docs_cap_does_not_fire_below_threshold():
    from minionhelp.agent import DOCS_CAP_NUDGE

    tools = _fresh_tools()
    for i in range(7):
        out = tools["search_docs"](f"configure provider {i}")
        assert DOCS_CAP_NUDGE not in out
    # The 8th call is still a real lookup.
    out = tools["search_docs"]("configure provider final")
    assert DOCS_CAP_NUDGE not in out
    assert "hits" in out


def test_docs_cap_counts_search_and_fetch_together(monkeypatch):
    # Mixed exploration counts against one cap: 5 searches + 3 fetches
    # exhaust it, so the next fetch is nudged even though only 3 fetches
    # ran. fetch_doc_live is stubbed so no network is hit.
    import minionhelp.agent as agent_mod
    from minionhelp.agent import DOCS_CAP_NUDGE, clear_call_log

    monkeypatch.setattr(
        agent_mod, "fetch_doc_live",
        lambda url, timeout=30.0: "Providers page text.")
    tools = _fresh_tools()
    clear_call_log()
    for i in range(5):
        tools["search_docs"](f"configure provider {i}")
    for _ in range(3):
        tools["fetch_doc"](
            "https://www.openminion.com/docs/concepts/providers/")
    assert tools["fetch_doc"](
        "https://www.openminion.com/docs/getting-started/configuration/"
    ) == DOCS_CAP_NUDGE
    assert tools["search_docs"]("another query") == DOCS_CAP_NUDGE


def test_docs_cap_ignores_non_docs_tools():
    # check_version / check_config / draft_issue are not exploration and
    # must not consume the cap: 5 of each, then 8 docs calls still work.
    from minionhelp.agent import DOCS_CAP_NUDGE

    tools = _fresh_tools()
    for _ in range(5):
        tools["check_version"]()
        tools["check_config"]()
        tools["draft_issue"]("t", "b")
    for i in range(8):
        out = tools["search_docs"](f"configure provider {i}")
        assert DOCS_CAP_NUDGE not in out


def test_docs_cap_capped_calls_are_not_logged():
    # A capped call is a control signal, not a retrieval: it must not
    # append to CALL_LOG, or the nudge text could leak into citations
    # as a "quote" via answer_from_markdown.
    from minionhelp.agent import CALL_LOG, DOCS_CAP_NUDGE, clear_call_log

    tools = _fresh_tools()
    clear_call_log()
    for i in range(8):
        tools["search_docs"](f"configure provider {i}")
    logged = len(CALL_LOG)
    assert logged == 8
    assert tools["search_docs"]("one more query") == DOCS_CAP_NUDGE
    assert tools["fetch_doc"](
        "https://www.openminion.com/docs/concepts/providers/") == DOCS_CAP_NUDGE
    assert len(CALL_LOG) == logged


def test_main_instructions_mention_docs_call_cap():
    from minionhelp.agent import MAIN_INSTRUCTIONS

    assert "at most 8 search/fetch calls" in MAIN_INSTRUCTIONS


# --- clarify-answer fix (WHAT_WE_LEARNED #17) ------------------------------
# The canned clarify is the SDK asking the user to restate the task; the
# SDK stores the clarify context and designs the NEXT turn of the SAME
# session to answer it. The CLI must answer in-session once before
# falling back to a fresh session. These tests pin that with fake agents
# (no model key needed).


def test_build_clarify_restatement_quotes_question_verbatim():
    from minionhelp.agent import build_clarify_restatement

    restated = build_clarify_restatement(_Q1)
    assert _Q1 in restated
    assert "The current task is:" in restated
    assert "Required conditions:" in restated
    assert "cited" in restated and "JSON object" in restated


class _FakeRunResult:
    def __init__(self, output):
        self.output = output
        self.text = ""
        self.run_state = "completed"
        self.session_id = "minionhelp-test"
        self.thread_id = None


class _FakeAgent:
    """Scripted agent: each run_stream pops ("clarify",) or ("answer", ans)."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run_stream(self, message, **kwargs):
        from openminion import AgentOutputValidationError

        from minionhelp.agent import CANNED_CLARIFY

        self.calls.append(message)
        kind, payload = self.script.pop(0)
        if kind == "clarify":
            raise AgentOutputValidationError(
                "Reply did not validate", raw_text=CANNED_CLARIFY)
        return _FakeRunResult(payload)

    def run(self, *a, **k):
        raise AssertionError("no approval resume expected in these tests")

    def close(self):
        self.closed = True


def _fake_ask_args():
    import argparse

    return argparse.Namespace(
        provider="groq", model="openai/gpt-oss-120b", user="demo-q1",
        timeout=300.0, verify=0, question=_Q1)


def _patch_ask_deps(monkeypatch, cli, agents):
    """Point cmd_ask at scripted fake agents; no keys, no disk, no network."""
    from pathlib import Path

    built = []

    def fake_build_agent(**kwargs):
        agent = agents.pop(0)
        built.append(agent)
        return agent

    monkeypatch.setattr(cli, "build_agent", fake_build_agent)
    monkeypatch.setattr(cli, "ensure_config", lambda *a, **k: Path("/tmp/fake"))
    monkeypatch.setattr(cli, "verify_citations", lambda *a, **k: [])
    monkeypatch.setattr(cli, "DocsStore", lambda: object())
    monkeypatch.setattr(cli.auth, "ensure_provider_key",
                        lambda provider: "surrogate")
    return built


def _good_answer():
    return Answer(answer="Use openminion config init.",
                  citations=[], confidence=0.9, open_questions=[])


def test_cmd_ask_answers_clarify_in_session(monkeypatch, capsys):
    cli = _load_cli()
    agent = _FakeAgent([("clarify", None), ("answer", _good_answer())])
    built = _patch_ask_deps(monkeypatch, cli, [agent])

    assert cli.cmd_ask(_fake_ask_args()) == 0
    # One agent, two turns in the SAME session: question, then restatement.
    assert built == [agent]
    assert len(agent.calls) == 2
    assert agent.calls[0] == _Q1
    from minionhelp.agent import build_clarify_restatement

    assert agent.calls[1] == build_clarify_restatement(_Q1)
    assert "Use openminion config init." in capsys.readouterr().out


def test_cmd_ask_second_clarify_goes_to_fresh_session(monkeypatch):
    cli = _load_cli()
    first = _FakeAgent([("clarify", None), ("clarify", None)])
    second = _FakeAgent([("answer", _good_answer())])
    built = _patch_ask_deps(monkeypatch, cli, [first, second])

    assert cli.cmd_ask(_fake_ask_args()) == 0
    assert built == [first, second]
    # First session tried the question AND the in-session restatement,
    # then the CLI moved on; the fresh session got the original question.
    assert len(first.calls) == 2
    assert first.calls[0] == _Q1
    assert second.calls == [_Q1]


def test_cmd_ask_clarify_everywhere_fails(monkeypatch):
    cli = _load_cli()
    agents = [_FakeAgent([("clarify", None), ("clarify", None)])
              for _ in range(3)]
    built = _patch_ask_deps(monkeypatch, cli, list(agents))

    assert cli.cmd_ask(_fake_ask_args()) == 1
    assert built == agents
    # Every session got exactly two turns: the question + one restatement.
    assert all(len(agent.calls) == 2 for agent in agents)
