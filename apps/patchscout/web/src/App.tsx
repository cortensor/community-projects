import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileCode2,
  GitPullRequest,
  Lock,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  Wrench,
} from "lucide-react";
import type { WorkflowArtifact } from "./types";

type TabId = "overview" | "guardrails" | "findings";

const BUILDING_BLOCKS = [
  {
    name: "APIRuntime.from_config_path()",
    area: "Runtime Lifecycle",
    status: "Verified",
    note: "Shared one application-owned runtime cleanly across 5 distinct Agent contexts with deterministic teardown via runtime.close().",
  },
  {
    name: "@tool(min_scope='READ_ONLY', idempotent=True)",
    area: "Tools & Permissions",
    status: "Verified",
    note: "Registered 3 sandboxed read-only tools (inspect_git_diff, scan_hazard_patterns, check_test_pairing) with zero mutating side effects.",
  },
  {
    name: "Agent(forced_tools=[...])",
    area: "Deterministic Execution",
    status: "Verified",
    note: "Guaranteed all 3 read-only audit tools ran before model synthesis, eliminating skipped-tool hallucinations.",
  },
  {
    name: "Agent(output_type=TriageReport)",
    area: "Structured Output",
    status: "Verified",
    note: "Validated strict Pydantic v2 JSON schema (decision, risk_score 0..100, findings[], required_checks[]).",
  },
  {
    name: "Durable session_id + thread_id (Shared vs Isolated)",
    area: "Sessions & Memory",
    status: "Tested (OM-02/03)",
    note: "Verified session_history_available=true on thread_id resume and zero cross-session bleed on isolated control; surfaced multi-turn task_entry regression.",
  },
  {
    name: "Handoff + approval_callback",
    area: "Human-in-the-Loop",
    status: "Verified",
    note: "Tested both deny (blocked before remediation_writer executed) and allow_once (single-use approval token consumed cleanly).",
  },
  {
    name: "subagent(parent, timeout_seconds=90)",
    area: "Bounded Delegation",
    status: "Verified",
    note: "Delegated concise 2-sentence executive merge recommendation under a strict execution timeout.",
  },
  {
    name: "provider_capability_matrix() & doctor",
    area: "Diagnostics & Routing",
    status: "Verified",
    note: "Inspected declared JSON/tools/streaming facts and validated live connectivity with openminion doctor --check-turn.",
  },
];

const SDK_ROUGH_EDGES = [
  {
    id: "OM-01",
    severity: "HIGH",
    title: "Agent(output_type=BaseModel) does not inject JSON schema into prompts",
    detail:
      "In openminion==0.1.24, output_type only runs post-hoc BaseModel.model_validate_json(text) after turn completion. Without explicitly embedding model_json_schema() in instructions, models invent alternate key names and raise AgentOutputValidationError.",
    workaround:
      "Embed json.dumps(TriageReport.model_json_schema()) in Agent instructions; ideally OpenMinion should pass structured output_schema / response_format or append the schema automatically.",
  },
  {
    id: "OM-02",
    severity: "HIGH",
    title: "Shared session_id forks a new thread unless thread_id is explicitly propagated",
    detail:
      "Consecutive Agent.run() calls on the same session_id emit thread_decision_action='fork_thread' (settled_without_resume), starting a new brain_session conversation unless callers pass thread_id=first.thread_id.",
    workaround:
      "Capture shared_thread_id from turn 1 and pass thread_id=shared_thread_id on follow-up turns; ideally Agent should expose resume_last_thread=True.",
  },
  {
    id: "OM-03",
    severity: "HIGH",
    title: "Strict task_entry quote validation discards valid replies with an opaque clarify string",
    detail:
      "In openminion.modules.brain.loop.context.task_entry, resolve_entry_task_update raises ValueError('A condition must quote the latest user input') whenever set_conditions paraphrases user input, replacing the reply with 'I could not safely update the task conditions...' (frequent on Gemini flash-lite and occasional on gpt-4.1-mini).",
    workaround:
      "Preserve the model's answer on read-only respond turns when task_update validation fails, and emit a typed error instead of plain clarify prose when output_type is active.",
  },
  {
    id: "OM-04",
    severity: "MEDIUM",
    title: "Stale Gemini preset default & 8x identical retries on HTTP 404",
    detail:
      "openminion setup recommends gemini-3.6-flash (not live on Google AI Studio), and when the provider returns HTTP 404 Not Found for an unavailable model ID, the retry loop repeats 8 identical failing calls before surfacing ProviderError.",
    workaround:
      "Treat HTTP 404 (unknown/deprecated model) as non-retryable fail-fast and refresh preset defaults.",
  },
  {
    id: "OM-05",
    severity: "MEDIUM",
    title: "Brain orchestrator multiplies per-turn LLM calls (3–7x RPM amplification)",
    detail:
      "Each Agent.run() dispatches entry, freshness_classify, reflect, and act LLM calls (up to 7 calls for a single 3-tool discovery turn), rapidly saturating free-tier 15 RPM endpoints unless callers pace turns.",
    workaround:
      "Added --pause-seconds pacing flag in PatchScout CLI and surfaced per-stage llm_calls telemetry.",
  },
  {
    id: "OM-06",
    severity: "LOW",
    title: "provider_capability_matrix(catalog) docs omit APIRuntime -> LLMCatalogConfig bridge",
    detail:
      "OpenMinionConfig exposes .providers and .agents (not .llm), so callers must manually construct LLMCatalogConfig(profiles=[ProviderProfile(...)]) before calling provider_capability_matrix(catalog).",
    workaround:
      "Implemented inspect_capabilities(runtime) in patchscout/workflow.py to project active OpenMinionConfig providers into ProviderProfile rows.",
  },
];

function parseTab(): TabId {
  const h = window.location.hash.replace(/^#\/?/, "");
  if (h === "guardrails" || h === "findings") return h;
  return "overview";
}

export default function App() {
  const [tab, setTab] = useState<TabId>(() => parseTab());
  const [artifact, setArtifact] = useState<WorkflowArtifact | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const onHash = () => setTab(parseTab());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    fetch("./run-trace.json")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((data: WorkflowArtifact) => setArtifact(data))
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  function navigate(next: TabId) {
    setTab(next);
    window.location.hash = next === "overview" ? "#/" : `#/${next}`;
  }

  const totalMs = artifact?.stages.reduce((s, st) => s + st.duration_ms, 0) ?? 0;
  const memStage = artifact?.stages.find((s) => s.stage.includes("Session Continuity"));
  const handoffStage = artifact?.stages.find((s) => s.stage.includes("Handoff Approval"));

  return (
    <div className="flex min-h-screen flex-col bg-[#FAFAF9] text-[#18181B]">
      <header className="sticky top-0 z-30 border-b border-[#E7E5E4] bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6">
          <button
            type="button"
            onClick={() => navigate("overview")}
            className="flex items-center gap-2.5 text-left"
          >
            <img src="./favicon.svg" alt="PatchScout" className="h-8 w-8 rounded-lg" />
            <div>
              <div className="flex items-center gap-2">
                <span className="text-[15px] font-bold tracking-tight">PatchScout</span>
                <span className="hidden rounded border border-[#E7E5E4] bg-[#F5F5F4] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[#57534E] sm:inline-block">
                  OPENMINION {artifact?.openminion_version ?? "0.1.24"}
                </span>
              </div>
              <div className="hidden font-mono text-[10px] text-[#78716C] sm:block">
                {artifact
                  ? `${artifact.provider_label} · ${artifact.model_label}`
                  : "Loading live run trace…"}
              </div>
            </div>
          </button>

          <nav className="flex items-center gap-1">
            {[
              { id: "overview" as const, label: "Flight Recorder" },
              { id: "guardrails" as const, label: "Sessions & Handoffs" },
              { id: "findings" as const, label: "SDK Findings" },
            ].map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => navigate(item.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors sm:text-[13px] ${
                  tab === item.id
                    ? "bg-[#18181B] text-white"
                    : "text-[#57534E] hover:bg-[#F5F5F4] hover:text-[#18181B]"
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-8">
        {error ? (
          <div className="rounded-xl border border-[#FECACA] bg-white p-8 text-center">
            <AlertTriangle className="mx-auto h-7 w-7 text-[#C2410C]" />
            <h2 className="mt-3 text-base font-bold">Run trace not loaded</h2>
            <p className="mt-1 font-mono text-xs text-[#78716C]">{error}</p>
          </div>
        ) : !artifact ? (
          <div className="h-44 animate-pulse rounded-xl border border-[#E7E5E4] bg-white" />
        ) : (
          <>
            {tab === "overview" && (
              <div className="space-y-6">
                {/* Executive Verdict Hero */}
                <section className="rounded-xl border border-[#E7E5E4] bg-white p-5 sm:p-6">
                  <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-xs font-bold ${
                            artifact.triage_report?.decision === "APPROVE"
                              ? "border-[#BBF7D0] bg-[#F0FDF4] text-[#15803D]"
                              : "border-[#FED7AA] bg-[#FFF7ED] text-[#C2410C]"
                          }`}
                        >
                          {artifact.triage_report?.decision === "APPROVE" ? (
                            <ShieldCheck className="h-3.5 w-3.5" />
                          ) : (
                            <ShieldAlert className="h-3.5 w-3.5" />
                          )}
                          VERDICT: {artifact.triage_report?.decision ?? "COMPLETE"}
                        </span>
                        <span className="font-mono text-xs text-[#78716C]">
                          Target repo: {artifact.target_repo} · {artifact.stages.length} SDK stages
                        </span>
                      </div>
                      <h1 className="text-2xl font-bold tracking-tight sm:text-[28px]">
                        Pre-Merge PR &amp; Dependency Risk Triage
                      </h1>
                      <p className="max-w-2xl text-sm leading-relaxed text-[#57534E]">
                        {artifact.triage_report?.summary ||
                          "Deterministic read-only tools, Pydantic v2 structured verdicts, durable session verification, and operator-approved handoffs built on OpenMinion 0.1.24."}
                      </p>
                    </div>

                    <div className="flex shrink-0 items-center gap-4 rounded-xl border border-[#E7E5E4] bg-[#FAFAF9] px-5 py-3.5">
                      <div>
                        <div className="text-[11px] font-medium text-[#78716C]">Risk Score</div>
                        <div className="font-mono text-3xl font-bold text-[#C2410C] tabular-nums">
                          {artifact.triage_report?.risk_score ?? 0}
                          <span className="text-sm font-normal text-[#78716C]">/100</span>
                        </div>
                      </div>
                      <div className="h-10 w-px bg-[#E7E5E4]" />
                      <div>
                        <div className="text-[11px] font-medium text-[#78716C]">Total Wall Time</div>
                        <div className="font-mono text-xl font-bold text-[#18181B] tabular-nums">
                          {(totalMs / 1000).toFixed(1)}s
                        </div>
                      </div>
                    </div>
                  </div>
                </section>

                {/* 5-Stage OpenMinion Execution Timeline */}
                <section className="rounded-xl border border-[#E7E5E4] bg-white p-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <GitPullRequest className="h-4 w-4 text-[#C2410C]" />
                      <h2 className="text-sm font-bold">
                        Live Model-Backed OpenMinion 0.1.24 Pipeline Trace
                      </h2>
                    </div>
                    <span className="font-mono text-[11px] text-[#78716C]">
                      Provider: {artifact.provider_label} / {artifact.model_label}
                    </span>
                  </div>

                  <div className="mt-4 grid gap-3 md:grid-cols-5">
                    {artifact.stages.map((st) => (
                      <div
                        key={st.stage}
                        className="min-w-0 rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-3.5"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span
                            className={`inline-flex items-center gap-1 font-mono text-[10.5px] font-bold ${
                              st.status === "ok"
                                ? "text-[#15803D]"
                                : st.status === "blocked_as_expected"
                                  ? "text-[#B45309]"
                                  : "text-[#C2410C]"
                            }`}
                          >
                            {st.status === "ok" ? (
                              <CheckCircle2 className="h-3.5 w-3.5" />
                            ) : (
                              <AlertTriangle className="h-3.5 w-3.5" />
                            )}
                            {st.status === "blocked_as_expected"
                              ? "SDK FINDING"
                              : st.status.toUpperCase()}
                          </span>
                          <span className="inline-flex items-center gap-1 font-mono text-[10.5px] text-[#78716C] tabular-nums">
                            <Clock className="h-3 w-3" />
                            {(st.duration_ms / 1000).toFixed(1)}s
                          </span>
                        </div>
                        <div className="mt-2 text-xs font-bold leading-snug text-[#18181B]">
                          {st.stage}
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1">
                          {st.building_blocks.slice(0, 3).map((bb) => (
                            <span
                              key={bb}
                              className="rounded bg-white px-1.5 py-0.5 font-mono text-[9.5px] text-[#57534E] border border-[#E7E5E4]"
                            >
                              {bb}
                            </span>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </section>

                {/* Split: Structured Pydantic Findings + Read-Only Tool Audit Log */}
                <div className="grid gap-6 lg:grid-cols-12">
                  <section className="min-w-0 overflow-hidden rounded-xl border border-[#E7E5E4] bg-white lg:col-span-8">
                    <div className="flex items-center justify-between border-b border-[#E7E5E4] px-5 py-3.5">
                      <div className="flex items-center gap-2">
                        <FileCode2 className="h-4 w-4 text-[#C2410C]" />
                        <h2 className="text-sm font-bold">
                          Structured Pydantic Findings ({artifact.triage_report?.findings.length ?? 0})
                        </h2>
                      </div>
                      <span className="font-mono text-[11px] text-[#78716C]">
                        output_type=TriageReport
                      </span>
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full border-collapse text-left text-xs">
                        <thead>
                          <tr className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[10px] font-semibold uppercase tracking-wider text-[#78716C]">
                            <th className="px-4 py-2.5">Severity</th>
                            <th className="px-4 py-2.5">Location &amp; Category</th>
                            <th className="px-4 py-2.5">Evidence &amp; Fix</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#F5F5F4]">
                          {(artifact.triage_report?.findings ?? []).map((f, idx) => (
                            <tr key={idx} className="hover:bg-[#FAFAF9]">
                              <td className="px-4 py-3 align-top">
                                <span
                                  className={`rounded px-2 py-0.5 font-mono text-[10.5px] font-bold ${
                                    f.severity === "HIGH"
                                      ? "border border-[#FED7AA] bg-[#FFF7ED] text-[#C2410C]"
                                      : "border border-[#E7E5E4] bg-[#F5F5F4] text-[#57534E]"
                                  }`}
                                >
                                  {f.severity}
                                </span>
                              </td>
                              <td className="px-4 py-3 align-top">
                                <div className="font-mono font-semibold text-[#18181B]">
                                  {f.file_path}
                                </div>
                                <div className="mt-0.5 font-mono text-[11px] text-[#78716C]">
                                  {f.category}
                                </div>
                              </td>
                              <td className="px-4 py-3 align-top">
                                <code className="block rounded bg-[#F5F5F4] px-2 py-1 font-mono text-[11px] text-[#18181B]">
                                  {f.evidence}
                                </code>
                                <p className="mt-1 text-[11.5px] text-[#57534E]">
                                  {f.recommendation}
                                </p>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>

                  <section className="min-w-0 space-y-4 lg:col-span-4">
                    <div className="rounded-xl border border-[#E7E5E4] bg-white p-5">
                      <div className="flex items-center gap-2">
                        <Wrench className="h-4 w-4 text-[#18181B]" />
                        <h2 className="text-sm font-bold">
                          Read-Only @tool Invocations ({artifact.tool_invocations.length})
                        </h2>
                      </div>
                      <div className="mt-3 space-y-2.5">
                        {artifact.tool_invocations.map((inv, i) => (
                          <div
                            key={i}
                            className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-3 text-xs"
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-mono font-bold text-[#18181B]">
                                {inv.tool}()
                              </span>
                              <span className="rounded bg-[#F0FDF4] px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-[#15803D]">
                                READ_ONLY
                              </span>
                            </div>
                            <div className="mt-1 font-mono text-[11px] text-[#57534E]">
                              {inv.summary}
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="rounded-xl border border-[#E7E5E4] bg-[#18181B] p-5 text-white">
                      <div className="flex items-center gap-1.5 font-mono text-xs font-semibold text-[#FB923C]">
                        <Terminal className="h-3.5 w-3.5" />
                        Reproduce Locally (Any Provider)
                      </div>
                      <pre className="mt-2.5 overflow-x-auto font-mono text-[11px] leading-relaxed text-[#E7E5E4]">
{`pip install -e .
python -m patchscout demo-fixture
python -m patchscout analyze \\
  --repo /tmp/patchscout-demo-pr`}
                      </pre>
                    </div>
                  </section>
                </div>
              </div>
            )}

            {tab === "guardrails" && (
              <div className="space-y-6">
                <section className="grid gap-6 lg:grid-cols-2">
                  {/* Session Continuity vs Isolation */}
                  <div className="min-w-0 rounded-xl border border-[#E7E5E4] bg-white p-5 sm:p-6">
                    <div className="flex items-center gap-2">
                      <Lock className="h-4 w-4 text-[#15803D]" />
                      <h1 className="text-base font-bold">
                        Durable Session Continuity vs. Isolation
                      </h1>
                    </div>
                    <p className="mt-1 text-xs text-[#57534E]">
                      Verified multi-turn recall on shared <code className="font-mono">session_id</code>{" "}
                      against an isolated control session asking the exact same prompt.
                    </p>
                    <div className="mt-4 space-y-3 text-xs">
                      <div className="rounded-lg border border-[#BBF7D0] bg-[#F0FDF4] p-3.5">
                        <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] font-bold text-[#15803D]">
                          <span>SHARED SESSION ({memStage?.session_id ?? "main"})</span>
                          <span>
                            {memStage?.details?.shared_recalled_code
                              ? "RECALLED ✓"
                              : memStage?.details?.shared_history_available
                                ? "HISTORY LOADED · SDK FINDING OM-03"
                                : "CHECKED"}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap gap-2 font-mono text-[10px] text-[#166534]">
                          {Boolean(memStage?.details?.shared_thread_action) && (
                            <span className="rounded bg-white/80 px-1.5 py-0.5">
                              thread_action={String(memStage?.details?.shared_thread_action)}
                            </span>
                          )}
                          <span className="rounded bg-white/80 px-1.5 py-0.5">
                            session_history_available=
                            {String(Boolean(memStage?.details?.shared_history_available))}
                          </span>
                        </div>
                        <p className="mt-1.5 leading-relaxed text-[#14532D]">
                          {memStage?.output_preview}
                        </p>
                        {Boolean(memStage?.details?.sdk_note) && (
                          <p className="mt-2 rounded bg-white/80 px-2.5 py-1.5 font-mono text-[10.5px] text-[#57534E]">
                            {String(memStage?.details?.sdk_note)}
                          </p>
                        )}
                      </div>

                      <div className="rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-3.5">
                        <div className="flex items-center justify-between font-mono text-[11px] font-bold text-[#57534E]">
                          <span>
                            ISOLATED CONTROL ({String(memStage?.details?.isolated_session_id ?? "isolated")})
                          </span>
                          <span className="text-[#15803D]">
                            {memStage?.details?.isolated_no_leak ? "ZERO LEAK ✓" : "CHECKED"}
                          </span>
                        </div>
                        <p className="mt-1.5 leading-relaxed text-[#57534E]">
                          {String(memStage?.details?.isolated_preview ?? "")}
                        </p>
                      </div>
                    </div>
                  </div>

                  {/* Handoff Approval Gate */}
                  <div className="min-w-0 rounded-xl border border-[#E7E5E4] bg-white p-5 sm:p-6">
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="h-4 w-4 text-[#C2410C]" />
                      <h2 className="text-base font-bold">
                        Handoff Policy Gate (Deny + Allow-Once)
                      </h2>
                    </div>
                    <p className="mt-1 text-xs text-[#57534E]">
                      Peer delegation to <code className="font-mono">remediation_writer</code> is
                      gated by an explicit <code className="font-mono">approval_callback</code>.
                    </p>
                    <div className="mt-4 space-y-3 text-xs">
                      <div className="rounded-lg border border-[#FED7AA] bg-[#FFF7ED] p-3.5">
                        <div className="font-mono text-[11px] font-bold text-[#C2410C]">
                          PASS 1 · OPERATOR DENY → TARGET BLOCKED BEFORE EXECUTION
                        </div>
                        <pre className="mt-1.5 whitespace-pre-wrap break-words font-mono text-[10.5px] text-[#7C2D12]">
                          {JSON.stringify(handoffStage?.details?.deny_decisions ?? [], null, 2)}
                        </pre>
                      </div>
                      <div className="rounded-lg border border-[#BBF7D0] bg-[#F0FDF4] p-3.5">
                        <div className="font-mono text-[11px] font-bold text-[#15803D]">
                          PASS 2 · OPERATOR ALLOW_ONCE → SINGLE-USE HANDOFF GRANTED
                        </div>
                        <pre className="mt-1.5 whitespace-pre-wrap break-words font-mono text-[10.5px] text-[#14532D]">
                          {JSON.stringify(handoffStage?.details?.allow_decisions ?? [], null, 2)}
                        </pre>
                      </div>
                    </div>
                  </div>
                </section>

                {/* Remediation Plan & Executive Summary */}
                <section className="grid gap-6 lg:grid-cols-12">
                  <div className="min-w-0 rounded-xl border border-[#E7E5E4] bg-white p-5 lg:col-span-7">
                    <h2 className="text-sm font-bold">
                      Approved Handoff Output (remediation_writer)
                    </h2>
                    <pre className="mt-3 whitespace-pre-wrap rounded-lg bg-[#FAFAF9] p-4 font-mono text-xs leading-relaxed text-[#18181B]">
                      {artifact.remediation_plan}
                    </pre>
                  </div>
                  <div className="min-w-0 rounded-xl border border-[#E7E5E4] bg-white p-5 lg:col-span-5">
                    <h2 className="text-sm font-bold">
                      Bounded Subagent Executive Review (release_reviewer)
                    </h2>
                    <p className="mt-3 rounded-lg border border-[#E7E5E4] bg-[#FAFAF9] p-4 text-sm leading-relaxed text-[#18181B]">
                      {artifact.executive_summary}
                    </p>
                  </div>
                </section>
              </div>
            )}

            {tab === "findings" && (
              <div className="space-y-6">
                {/* Provider Capability Matrix */}
                <section className="min-w-0 overflow-hidden rounded-xl border border-[#E7E5E4] bg-white">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E5E4] px-5 py-3.5">
                    <h1 className="text-sm font-bold">
                      Live OpenMinion provider_capability_matrix() Diagnostics
                    </h1>
                    <span className="font-mono text-[11px] text-[#78716C]">
                      {artifact.capability_matrix.length} provider profiles inspected
                    </span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[10px] font-semibold uppercase tracking-wider text-[#78716C]">
                          <th className="px-4 py-2.5">Profile</th>
                          <th className="px-4 py-2.5">Provider</th>
                          <th className="px-4 py-2.5">Model</th>
                          <th className="px-4 py-2.5">JSON</th>
                          <th className="px-4 py-2.5">Tools</th>
                          <th className="px-4 py-2.5">Streaming</th>
                          <th className="px-4 py-2.5">Prompt Cache</th>
                          <th className="px-4 py-2.5">Auth</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#F5F5F4] font-mono text-[11.5px]">
                        {artifact.capability_matrix.map((row, idx) => (
                          <tr key={idx} className="hover:bg-[#FAFAF9]">
                            <td className="px-4 py-2.5 font-semibold text-[#18181B]">
                              {String(row.profile_id ?? "-")}
                            </td>
                            <td className="px-4 py-2.5 text-[#57534E]">
                              {String(row.provider ?? "-")}
                            </td>
                            <td className="px-4 py-2.5 text-[#18181B]">
                              {String(row.model ?? "-")}
                            </td>
                            {(["json", "tools", "streaming", "prompt_caching", "auth"] as const).map(
                              (col) => (
                                <td key={col} className="px-4 py-2.5">
                                  <span
                                    className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${
                                      row[col]
                                        ? "bg-[#F0FDF4] text-[#15803D]"
                                        : "bg-[#F5F5F4] text-[#78716C]"
                                    }`}
                                  >
                                    {row[col] ? "YES" : "NO"}
                                  </span>
                                </td>
                              ),
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>

                {/* 8 Building Blocks Tested Scorecard */}
                <section className="min-w-0 overflow-hidden rounded-xl border border-[#E7E5E4] bg-white">
                  <div className="border-b border-[#E7E5E4] px-5 py-3.5">
                    <h2 className="text-sm font-bold">
                      OpenMinion 0.1.24 Building Blocks Tested ({BUILDING_BLOCKS.length}/8)
                    </h2>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-[#E7E5E4] bg-[#FAFAF9] text-[10px] font-semibold uppercase tracking-wider text-[#78716C]">
                          <th className="px-4 py-2.5">SDK Primitive</th>
                          <th className="px-4 py-2.5">Area</th>
                          <th className="px-4 py-2.5">Status</th>
                          <th className="px-4 py-2.5">Observed Behavior</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#F5F5F4]">
                        {BUILDING_BLOCKS.map((b) => (
                          <tr key={b.name} className="hover:bg-[#FAFAF9]">
                            <td className="px-4 py-3 font-mono font-semibold text-[#18181B]">
                              {b.name}
                            </td>
                            <td className="px-4 py-3 text-[#57534E]">{b.area}</td>
                            <td className="px-4 py-3">
                              <span className="rounded border border-[#BBF7D0] bg-[#F0FDF4] px-2 py-0.5 font-mono text-[10.5px] font-semibold text-[#15803D]">
                                {b.status}
                              </span>
                            </td>
                            <td className="px-4 py-3 text-[#57534E]">{b.note}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
                {/* Real SDK Rough Edges & Actionable Feedback */}
                <section className="min-w-0 overflow-hidden rounded-xl border border-[#E7E5E4] bg-white">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E5E4] px-5 py-3.5">
                    <h2 className="text-sm font-bold">
                      Empirical OpenMinion 0.1.24 Rough Edges &amp; Cross-Provider Findings ({SDK_ROUGH_EDGES.length})
                    </h2>
                    <span className="font-mono text-[11px] text-[#78716C]">
                      Tested on OpenAI gpt-4.1-mini &amp; Gemini flash-lite
                    </span>
                  </div>
                  <div className="divide-y divide-[#F5F5F4]">
                    {SDK_ROUGH_EDGES.map((edge) => (
                      <div key={edge.id} className="p-4 sm:px-5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-[11px] font-bold text-[#18181B]">
                            {edge.id}
                          </span>
                          <span
                            className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                              edge.severity === "HIGH"
                                ? "border border-[#FED7AA] bg-[#FFF7ED] text-[#C2410C]"
                                : "border border-[#E7E5E4] bg-[#F5F5F4] text-[#57534E]"
                            }`}
                          >
                            {edge.severity}
                          </span>
                          <span className="text-xs font-bold text-[#18181B]">{edge.title}</span>
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-[#57534E]">
                          {edge.detail}
                        </p>
                        <p className="mt-1.5 rounded bg-[#FAFAF9] px-2.5 py-1.5 font-mono text-[11px] text-[#18181B]">
                          Fix / Suggestion: {edge.workaround}
                        </p>
                      </div>
                    ))}
                  </div>
                </section>
              </div>
            )}
          </>
        )}
      </main>

      <footer className="border-t border-[#E7E5E4] bg-white">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-2 px-4 py-4 text-xs text-[#78716C] sm:flex-row sm:px-6">
          <div>
            <span className="font-semibold text-[#18181B]">PatchScout</span> · Cortensor Hackathon
            #5 · Built with OpenMinion {artifact?.openminion_version ?? "0.1.24"}
          </div>
          <div className="flex items-center gap-4 font-mono text-[11px]">
            <a
              href="https://github.com/cecon123/patchscout"
              target="_blank"
              rel="noreferrer"
              className="hover:text-[#18181B]"
            >
              GitHub
            </a>
            <a
              href="https://github.com/OpenMinion/openminion"
              target="_blank"
              rel="noreferrer"
              className="hover:text-[#18181B]"
            >
              OpenMinion SDK
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
