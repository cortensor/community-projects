"""Symptoms FlakeScope knows how to explain, with the upstream report if one exists."""

from __future__ import annotations

KNOWN: dict[str, dict[str, str]] = {
    "closure_output_invalid": {
        "issue": "https://github.com/openminion/openminion/issues/925",
        "explain": "The closure judge returned a valid verdict, but an advisory "
        "post_completion_critique field broke its length cap, so the whole judgment "
        "was rejected. On 0.1.24 this is silent (closure fails open); on dev after "
        "#906 the turn stops as 'closure judgment unavailable'.",
    },
    "closure_gate_failed": {
        "issue": "https://github.com/openminion/openminion/issues/925",
        "explain": "The closure gate did not produce a judgment for this turn.",
    },
    "turn_unverified": {
        "issue": "https://github.com/openminion/openminion/issues/925",
        "explain": "The user got 'closure judgment unavailable' instead of an answer.",
    },
    "closure_call_untracked": {
        "issue": "https://github.com/openminion/openminion/issues/926",
        "explain": "The closure judge's LLM call is not registered with the call-order "
        "tracker, so each closure logs context.manifest.validation_failed with the "
        "full manifest. Telemetry noise, not a user-facing failure.",
    },
    "question_quote_on_new_task": {
        "issue": "https://github.com/openminion/openminion/issues/927",
        "explain": "The model filled task_update question_quote with no pending "
        "clarification; the runtime always rejects that.",
    },
    "task_context_rejected": {
        "issue": "https://github.com/openminion/openminion/issues/927",
        "explain": "The entry task_update was rejected, so the user got the canned "
        "'restate the current task' message.",
    },
    "task_update_refused": {
        "issue": "https://github.com/openminion/openminion/issues/927",
        "explain": "The user got 'I could not safely update the task conditions'.",
    },
    "signal_markup_leak": {
        "issue": "https://github.com/openminion/openminion/issues/928",
        "explain": "Runtime signal trailers such as <confident_complete> or "
        "<session_work_summary> were left in the user-visible reply: a trailer that "
        "is not last, or whose payload does not validate, is neither parsed nor stripped.",
    },
    "freshness_refusal": {
        "issue": "",
        "explain": "The freshness classifier treated the request as needing live, "
        "dated evidence and the answer was replaced with a refusal. Seen on a "
        "local-tool order lookup; not reported upstream yet.",
    },
    "crash": {"issue": "", "explain": "The agent script exited non-zero."},
    "timeout": {"issue": "", "explain": "The run exceeded the probe timeout."},
}


def lookup(symptom: str) -> dict[str, str]:
    base = symptom.split(":", 1)[0]
    entry = KNOWN.get(base)
    if entry is None:
        return {"symptom": symptom, "issue": "", "explain": "Unknown symptom."}
    return {"symptom": symptom, **entry}
