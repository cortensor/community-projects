"""Multi-node Proof-of-Inference (PoI) consensus, rubric grading & outlier flagging."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import re
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .cortensor_client import NodeInferenceResult

_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "to",
        "with",
        "without",
        "no",
        "not",
    }
)


def _tokenize(text: str) -> List[str]:
    raw = re.findall(r"[a-z0-9_#-]{2,}", text.lower())
    return [tok for tok in raw if tok not in _STOPWORDS]


def _node_semantic_text(node: NodeInferenceResult) -> str:
    if node.parsed_json:
        parts = [
            str(node.parsed_json.get("verdict", "")),
            str(node.parsed_json.get("summary", "")),
            " ".join(str(x) for x in (node.parsed_json.get("findings") or [])),
            " ".join(str(x) for x in (node.parsed_json.get("citations") or [])),
        ]
        return " ".join(p for p in parts if p).strip()
    return node.output_text.strip()


def _tf_cosine(tokens_a: List[str], tokens_b: List[str]) -> float:
    """Normalized term-frequency cosine similarity.

    Avoids IDF down-weighting consensus terms shared by the honest majority.
    """
    if not tokens_a or not tokens_b:
        return 0.0
    ca = Counter(tokens_a)
    cb = Counter(tokens_b)
    all_terms = set(ca) | set(cb)
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for term in all_terms:
        va = float(ca.get(term, 0))
        vb = float(cb.get(term, 0))
        dot += va * vb
        norm_a += va * va
        norm_b += vb * vb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (math.sqrt(norm_a) * math.sqrt(norm_b))


def pairwise_similarity_matrix(nodes: Sequence[NodeInferenceResult]) -> List[List[float]]:
    """Compute N×N semantic agreement matrix across Cortensor worker nodes.

    Combines normalized TF cosine similarity (0.45 weight), exact verdict match
    (0.35 weight), and citation-set Jaccard overlap (0.20 weight) so honest
    quorum nodes cluster strongly while Byzantine verdict flips stand out sharply.
    """
    n = len(nodes)
    if n == 0:
        return []
    tokenized = [_tokenize(_node_semantic_text(node)) for node in nodes]

    matrix: List[List[float]] = [[0.0] * n for _ in range(n)]
    for i in range(n):
        matrix[i][i] = 1.0 if not nodes[i].error_code else 0.0
        for j in range(i + 1, n):
            if nodes[i].error_code or nodes[j].error_code:
                sim = 0.0
            else:
                cos_sim = _tf_cosine(tokenized[i], tokenized[j])
                verdict_i = str((nodes[i].parsed_json or {}).get("verdict", "")).strip().upper()
                verdict_j = str((nodes[j].parsed_json or {}).get("verdict", "")).strip().upper()
                verdict_match = 1.0 if (verdict_i and verdict_i == verdict_j) else 0.0

                cites_i = {
                    str(c).strip().upper()
                    for c in ((nodes[i].parsed_json or {}).get("citations") or [])
                    if str(c).strip()
                }
                cites_j = {
                    str(c).strip().upper()
                    for c in ((nodes[j].parsed_json or {}).get("citations") or [])
                    if str(c).strip()
                }
                if cites_i or cites_j:
                    cite_jaccard = len(cites_i & cites_j) / float(len(cites_i | cites_j))
                else:
                    cite_jaccard = 0.0

                sim = round(
                    min(1.0, max(0.0, 0.45 * cos_sim + 0.35 * verdict_match + 0.20 * cite_jaccard)),
                    4,
                )
            matrix[i][j] = sim
            matrix[j][i] = sim
    return matrix


@dataclass
class NodeRubricScore:
    """Structured rubric evaluation and outlier assessment for one worker node."""

    node_id: str
    session_id: int
    region: str
    verdict: str
    confidence: float
    latency_ms: int
    schema_score: float       # 0-25
    citation_score: float     # 0-25
    reasoning_score: float    # 0-25
    consensus_score: float    # 0-25
    total_rubric_score: float # 0-100
    mean_peer_similarity: float
    is_outlier: bool
    outlier_reasons: List[str]
    urn_retry_recovered: bool

    def as_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "session_id": self.session_id,
            "region": self.region,
            "verdict": self.verdict,
            "confidence": self.confidence,
            "latency_ms": self.latency_ms,
            "schema_score": self.schema_score,
            "citation_score": self.citation_score,
            "reasoning_score": self.reasoning_score,
            "consensus_score": self.consensus_score,
            "total_rubric_score": self.total_rubric_score,
            "mean_peer_similarity": self.mean_peer_similarity,
            "is_outlier": self.is_outlier,
            "outlier_reasons": list(self.outlier_reasons),
            "urn_retry_recovered": self.urn_retry_recovered,
        }


@dataclass
class ConsensusReport:
    """Aggregated Proof-of-Inference verification verdict across N Cortensor nodes."""

    consensus_verdict: str
    consensus_agreement_pct: float
    honest_quorum_count: int
    total_nodes: int
    outlier_node_ids: List[str]
    median_latency_ms: float
    p95_latency_ms: float
    latency_stdev_ms: float
    overall_rubric_score: float
    synthesized_summary: str
    synthesized_citations: List[str]
    similarity_matrix: List[List[float]]
    node_scores: List[NodeRubricScore]
    poi_passed: bool

    def as_dict(self) -> Dict[str, Any]:
        return {
            "consensus_verdict": self.consensus_verdict,
            "consensus_agreement_pct": self.consensus_agreement_pct,
            "honest_quorum_count": self.honest_quorum_count,
            "total_nodes": self.total_nodes,
            "outlier_node_ids": list(self.outlier_node_ids),
            "median_latency_ms": self.median_latency_ms,
            "p95_latency_ms": self.p95_latency_ms,
            "latency_stdev_ms": self.latency_stdev_ms,
            "overall_rubric_score": self.overall_rubric_score,
            "synthesized_summary": self.synthesized_summary,
            "synthesized_citations": list(self.synthesized_citations),
            "similarity_matrix": self.similarity_matrix,
            "node_scores": [s.as_dict() for s in self.node_scores],
            "poi_passed": self.poi_passed,
        }


def _grade_single_node(
    node: NodeInferenceResult,
    *,
    mean_peer_sim: float,
    majority_verdict: str,
    median_latency: float,
) -> NodeRubricScore:
    outlier_reasons: List[str] = []
    if node.error_code:
        outlier_reasons.append(f"provider_error:{node.error_code}")
        return NodeRubricScore(
            node_id=node.node_id,
            session_id=node.session_id,
            region=node.region,
            verdict="ERROR",
            confidence=0.0,
            latency_ms=node.latency_ms,
            schema_score=0.0,
            citation_score=0.0,
            reasoning_score=0.0,
            consensus_score=0.0,
            total_rubric_score=0.0,
            mean_peer_similarity=0.0,
            is_outlier=True,
            outlier_reasons=outlier_reasons,
            urn_retry_recovered=node.urn_retry_recovered,
        )

    parsed = node.parsed_json or {}
    required_keys = ("verdict", "confidence", "summary", "findings", "citations")
    present_keys = sum(1 for k in required_keys if k in parsed and parsed[k] is not None)
    schema_score = round((present_keys / float(len(required_keys))) * 25.0, 2)

    citations = [str(c).strip() for c in (parsed.get("citations") or []) if str(c).strip()]
    if len(citations) >= 2:
        citation_score = 25.0
    elif len(citations) == 1:
        citation_score = 16.0
    else:
        citation_score = 0.0

    findings = [str(f).strip() for f in (parsed.get("findings") or []) if str(f).strip()]
    summary = str(parsed.get("summary") or "").strip()
    reasoning_pts = 0.0
    if len(summary) >= 40:
        reasoning_pts += 11.0
    elif len(summary) >= 15:
        reasoning_pts += 6.0
    reasoning_pts += min(14.0, len(findings) * 5.0)
    reasoning_score = round(min(25.0, reasoning_pts), 2)

    verdict = str(parsed.get("verdict") or "UNKNOWN").strip().upper()
    try:
        confidence = round(min(1.0, max(0.0, float(parsed.get("confidence", 0.0)))), 3)
    except (TypeError, ValueError):
        confidence = 0.0

    consensus_score = round(min(25.0, max(0.0, mean_peer_sim * 28.0)), 2)

    if majority_verdict and verdict != majority_verdict:
        outlier_reasons.append(f"verdict_divergence:{verdict}!=majority({majority_verdict})")
    if mean_peer_sim < 0.42:
        outlier_reasons.append(f"low_peer_similarity:{mean_peer_sim:.2f}<0.42")
    if citation_score == 0.0:
        outlier_reasons.append("missing_evidence_citations")
    if median_latency > 0 and node.latency_ms > max(median_latency * 2.2, median_latency + 900):
        outlier_reasons.append(
            f"latency_anomaly:{node.latency_ms}ms>2.2x_median({int(median_latency)}ms)"
        )

    is_outlier = bool(
        any(
            r.startswith(("verdict_divergence:", "low_peer_similarity:", "provider_error:"))
            for r in outlier_reasons
        )
    )
    total = round(schema_score + citation_score + reasoning_score + consensus_score, 2)
    return NodeRubricScore(
        node_id=node.node_id,
        session_id=node.session_id,
        region=node.region,
        verdict=verdict,
        confidence=confidence,
        latency_ms=node.latency_ms,
        schema_score=schema_score,
        citation_score=citation_score,
        reasoning_score=reasoning_score,
        consensus_score=consensus_score,
        total_rubric_score=total,
        mean_peer_similarity=round(mean_peer_sim, 4),
        is_outlier=is_outlier,
        outlier_reasons=outlier_reasons,
        urn_retry_recovered=node.urn_retry_recovered,
    )


def evaluate_poi_consensus(nodes: Sequence[NodeInferenceResult]) -> ConsensusReport:
    """Compute multi-node semantic consensus, latency variance, rubric grades & outliers."""
    if not nodes:
        raise ValueError("evaluate_poi_consensus requires at least one node result")

    matrix = pairwise_similarity_matrix(nodes)
    n = len(nodes)

    verdicts = [
        str((node.parsed_json or {}).get("verdict") or "").strip().upper()
        for node in nodes
        if not node.error_code and (node.parsed_json or {}).get("verdict")
    ]
    majority_verdict = Counter(verdicts).most_common(1)[0][0] if verdicts else "UNRESOLVED"

    latencies = [float(node.latency_ms) for node in nodes]
    sorted_lat = sorted(latencies)
    median_latency = round(statistics.median(sorted_lat), 2)
    p95_idx = min(n - 1, max(0, int(math.ceil(0.95 * n)) - 1))
    p95_latency = round(sorted_lat[p95_idx], 2)
    latency_stdev = round(statistics.stdev(sorted_lat), 2) if n >= 2 else 0.0

    node_scores: List[NodeRubricScore] = []
    for i, node in enumerate(nodes):
        peer_sims = sorted((matrix[i][j] for j in range(n) if j != i), reverse=True)
        # Byzantine-resilient peer similarity: average top majority peers so a
        # single rogue node cannot drag down honest quorum members.
        quorum_k = max(1, math.ceil(len(peer_sims) * 0.6)) if peer_sims else 0
        mean_peer = (
            sum(peer_sims[:quorum_k]) / float(quorum_k)
            if quorum_k > 0
            else 1.0
        )
        node_scores.append(
            _grade_single_node(
                node,
                mean_peer_sim=mean_peer,
                majority_verdict=majority_verdict,
                median_latency=median_latency,
            )
        )

    honest_indices = [i for i, score in enumerate(node_scores) if not score.is_outlier]
    outlier_ids = [score.node_id for score in node_scores if score.is_outlier]

    # Pairwise consensus inside honest quorum (or overall if < 2 honest nodes)
    if len(honest_indices) >= 2:
        honest_pairs = [
            matrix[i][j]
            for idx_a, i in enumerate(honest_indices)
            for j in honest_indices[idx_a + 1 :]
        ]
        honest_mean_sim = sum(honest_pairs) / float(len(honest_pairs))
        quorum_ratio = len(honest_indices) / float(n)
        agreement_pct = round(min(100.0, (0.70 * honest_mean_sim + 0.30 * quorum_ratio) * 100.0), 2)
    else:
        agreement_pct = 0.0

    honest_rubrics = [node_scores[i].total_rubric_score for i in honest_indices]
    overall_rubric = (
        round(sum(honest_rubrics) / float(len(honest_rubrics)), 2)
        if honest_rubrics
        else 0.0
    )

    # Synthesize final answer from highest-scoring honest node + quorum citations
    best_idx = (
        max(honest_indices, key=lambda idx: node_scores[idx].total_rubric_score)
        if honest_indices
        else 0
    )
    best_parsed = nodes[best_idx].parsed_json or {}
    synthesized_summary = str(best_parsed.get("summary") or nodes[best_idx].output_text)

    cite_counts: Counter[str] = Counter()
    for i in honest_indices:
        for cite in (nodes[i].parsed_json or {}).get("citations") or []:
            c_str = str(cite).strip()
            if c_str:
                cite_counts[c_str] += 1
    synthesized_citations = [cite for cite, _ in cite_counts.most_common(6)]

    poi_passed = (
        len(honest_indices) >= max(2, math.ceil(n * 0.6))
        and agreement_pct >= 65.0
        and overall_rubric >= 70.0
    )

    return ConsensusReport(
        consensus_verdict=majority_verdict,
        consensus_agreement_pct=agreement_pct,
        honest_quorum_count=len(honest_indices),
        total_nodes=n,
        outlier_node_ids=outlier_ids,
        median_latency_ms=median_latency,
        p95_latency_ms=p95_latency,
        latency_stdev_ms=latency_stdev,
        overall_rubric_score=overall_rubric,
        synthesized_summary=synthesized_summary,
        synthesized_citations=synthesized_citations,
        similarity_matrix=matrix,
        node_scores=node_scores,
        poi_passed=poi_passed,
    )
