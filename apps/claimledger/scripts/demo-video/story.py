"""English slide copy and concise narration for the offline ClaimLedger film."""
from pathlib import Path
import json
import re

SLIDES = [
    {
        "id": "title",
        "kicker": "CORTENSOR HACKATHON #5 / DORAHACKS 2418",
        "title": "ClaimLedger",
        "subtitle": "Local-first adversarial claim verification",
        "body": [
            "An audit trail for claims that must survive scrutiny.",
            "Built on OpenMinion 0.1.25.",
        ],
        "footer": "Offline demonstration | English narration",
        "seconds": 11,
        "narration": (
            "ClaimLedger is local-first adversarial claim verification for Cortensor "
            "Hackathon five on DoraHacks. This offline demo shows how claims become "
            "reviewable audit artifacts."
        ),
        "tone": "intro",
    },
    {
        "id": "problem",
        "kicker": "01 / THE PROBLEM",
        "title": "Fluent text is not evidence.",
        "subtitle": "A precise claim can still conflict with its cited source.",
        "body": [
            "Numeric mismatch: 240 claimed; 180 in the source.",
            "Negation: counterevidence can reverse support.",
            "Overreach: one study does not prove a claim about every patient.",
        ],
        "footer": "Expose the reasoning instead of hiding it behind fluent prose.",
        "seconds": 14,
        "narration": (
            "Fluent text is not evidence. A claim says two hundred forty participants; "
            "its source says one hundred eighty. Negation can reverse support, and one "
            "study does not prove a claim about every patient."
        ),
        "tone": "problem",
    },
    {
        "id": "architecture",
        "kicker": "02 / BOUNDARIES",
        "title": "The model proposes. Python disposes.",
        "subtitle": "Extraction, evidence, scoring, and persistence stay separate.",
        "body": [
            "OpenMinion Agent.run extracts one atomic, checkable claim.",
            "Read-only tools inspect local snapshots and score lexical support.",
            "Deterministic checks detect numeric, negation, and antonym conflicts.",
            "Only an approved persist_audit callback writes the final JSON artifact.",
        ],
        "footer": "The model cannot choose evidence, status, confidence, or rationale.",
        "seconds": 20,
        "narration": (
            "OpenMinion zero point one point twenty-five Agent run extracts one atomic "
            "claim. Read-only tools inspect local snapshots. Deterministic Python scores "
            "lexical overlap and checks numbers, negation, and antonyms. Only an approved "
            "persist audit callback writes the final artifact."
        ),
        "tone": "architecture",
    },
    {
        "id": "commands",
        "kicker": "03 / REPRODUCE",
        "title": "One command. No network.",
        "subtitle": "Run from the repository root with the project environment active.",
        "body": [
            "python -m claim_ledger demo",
            "python -m claim_ledger demo --approve",
            "python -m pytest -q",
        ],
        "footer": "demo and replay never call a model and need no credentials.",
        "seconds": 15,
        "narration": (
            "From the repository root, run python dash m claim ledger demo. Add approve "
            "for persistence. Run python dash m pytest dash q for tests. Demo and replay "
            "are offline and need no credentials."
        ),
        "tone": "code",
    },
    {
        "id": "approval",
        "kicker": "04 / OPERATOR CONTROL",
        "title": "Approval is a gate, not a label.",
        "subtitle": "The write boundary is observable.",
        "body": [
            "Without --approve: verdict returned; audit.json absent.",
            "With --approve: persist_audit validates and atomically writes audit.json.",
            "Every verdict names the exact local evidence ID used.",
        ],
        "footer": "Invalid references, scores, or schemas fail instead of writing partial verdicts.",
        "seconds": 13,
        "narration": (
            "Approval is a gate. Without approve, the verdict returns but no audit file "
            "appears. With approve, persist audit validates and atomically writes the "
            "complete JSON audit. Every verdict names its local evidence."
        ),
        "tone": "approval",
    },
    {
        "id": "numeric",
        "kicker": "05 / VERIFIED LIVE RESULT",
        "title": "A number changes the verdict.",
        "subtitle": "Numeric claim against the supplied local source snapshot",
        "body": [
            "Claim: The trial enrolled 240 participants.",
            "Source: The phase 2 trial enrolled 180 participants at two local clinics.",
            "Signal: numeric_mismatch",
            "Evidence reference: SRC1:S001",
        ],
        "footer": "Source: runs/verified/numeric.json | evidence_mode: live | model_run: true",
        "seconds": 15,
        "narration": (
            "Verified live result: the claim says two hundred forty participants; the "
            "source says one hundred eighty. The numeric mismatch rule returns "
            "contradicted at zero point seven, citing S R C one sentence one."
        ),
        "tone": "numeric",
    },
    {
        "id": "symptom",
        "kicker": "06 / VERIFIED LIVE RESULT",
        "title": "Exact lexical support.",
        "subtitle": "Symptom claim against the supplied local source snapshot",
        "body": [
            "Claim: The treatment reduced symptoms in the enrolled group.",
            "Source: the same sentence, preserved in the local snapshot.",
            "Signal: lexical Jaccard overlap 1.0000; threshold 0.55",
            "Evidence reference: SRC1:S002",
        ],
        "footer": "Source: runs/verified/symptom.json | evidence_mode: live | model_run: true",
        "seconds": 13,
        "narration": (
            "The symptom claim exactly matches its local sentence. Jaccard overlap is one "
            "point zero, above the zero point five five threshold. Verdict: supported at "
            "one point zero, not proven true."
        ),
        "tone": "symptom",
    },
    {
        "id": "review",
        "kicker": "07 / VERIFIED LIVE REVIEW",
        "title": "Counterevidence gets a vote.",
        "subtitle": "The review adds a new local source and links the parent audit.",
        "body": [
            "New evidence: The treatment did not reduce symptoms in the enrolled group.",
            "Signal: negation_mismatch",
            "Previous verdict: supported 1.0",
            "Reviewed verdict: contradicted 0.7",
        ],
        "footer": "Source: runs/verified/review.json | parent_audit_id preserves history",
        "seconds": 14,
        "narration": (
            "Review adds counterevidence: the treatment did not reduce symptoms. That "
            "negation flips the linked review from supported at one point zero to "
            "contradicted at zero point seven. The parent audit preserves history."
        ),
        "tone": "review",
    },
    {
        "id": "limits",
        "kicker": "08 / LIMITATIONS",
        "title": "Useful evidence discipline. Not a truth oracle.",
        "subtitle": "The limits are part of the product.",
        "body": [
            "Lexical support is not semantic entailment or factual truth.",
            "Evidence is limited to operator-supplied local text snapshots.",
            "Numeric, negation, and antonym checks are narrow and context-sensitive.",
            "A supported verdict describes this heuristic, not the world.",
        ],
        "footer": "No web research is performed. Human review remains essential.",
        "seconds": 13,
        "narration": (
            "Limits matter. Lexical support is not semantic entailment or factual truth. "
            "Evidence is limited to local snapshots. These narrow checks can miss "
            "context, so human review remains essential."
        ),
        "tone": "limits",
    },
    {
        "id": "closing",
        "kicker": "CLAIMLEDGER",
        "title": "Make every claim inspectable.",
        "subtitle": "Local evidence. Explicit uncertainty. Approved persistence.",
        "body": [
            "OpenMinion 0.1.25 Agent.run",
            "persist_audit + approval_callback",
            "ClaimLedger",
        ],
        "footer": "Cortensor Hackathon #5 / DoraHacks 2418",
        "seconds": 11,
        "narration": (
            "ClaimLedger: local evidence, explicit uncertainty, deterministic checks, and "
            "approved persistence. Built for Cortensor Hackathon five on DoraHacks."
        ),
        "tone": "closing",
    },
]


def load_demo_summary(project: Path) -> dict:
    """Read the freshly executed offline demo output without changing project files."""
    candidates = [
        project / "scripts/demo-video/work/approve/demo-summary.json",
        project / "scripts/demo-video/work/no-approve/demo-summary.json",
        project / "runs/demo/demo-summary.json",
    ]
    for path in candidates:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError("Run the offline demo commands before rendering the film.")


def safe_text(value: str) -> str:
    """Normalize a verified artifact field to one plain-text line."""
    return re.sub(r"\s+", " ", str(value)).strip()


def load_verified(project: Path) -> dict:
    """Sanitize only the verified live fields required for the film."""
    folder = project / "evidence/verified"
    numeric = json.loads((folder / "numeric.json").read_text(encoding="utf-8"))
    symptom = json.loads((folder / "symptom.json").read_text(encoding="utf-8"))
    review = json.loads((folder / "review.json").read_text(encoding="utf-8"))

    def verdict(doc: dict) -> dict:
        row = doc["verdicts"][0]
        return {
            "claim": safe_text(row["claim"]),
            "status": safe_text(row["status"]),
            "confidence": float(row["confidence"]),
            "evidence_ids": [safe_text(x) for x in row["evidence_ids"]],
            "rationale": safe_text(row["rationale"]),
            "evidence_mode": safe_text(doc["evidence_mode"]),
            "model_run": bool(doc["model_run"]),
            "parent": bool(doc.get("parent_audit_id")),
        }

    return {"numeric": verdict(numeric), "symptom": verdict(symptom), "review": verdict(review)}


def assert_verified_results(rows: dict) -> None:
    """Fail closed if the source artifacts differ from the specified results."""
    expected = {
        "numeric": ("contradicted", 0.7),
        "symptom": ("supported", 1.0),
        "review": ("contradicted", 0.7),
    }
    for key, (status, confidence) in expected.items():
        row = rows[key]
        if row["status"] != status or row["confidence"] != confidence:
            raise ValueError(f"Verified {key} result does not match the approved film copy.")
        if not row["evidence_mode"] == "live" or not row["model_run"]:
            raise ValueError(f"Verified {key} result must be a live model run.")
