"""Proof-of-Inference (PoI) Semantic Consensus Scoring & Telemetry Engine."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from typing import Any

from .schemas import (
    ConsensusReport,
    NodeInferenceSample,
    PairwiseSimilarity,
    TelemetrySummary,
)

_TOKEN_RE = re.compile(r"[a-z0-9_.-]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _jaccard_similarity(tokens_a: list[str], tokens_b: list[str]) -> float:
    set_a, set_b = set(tokens_a), set(tokens_b)
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    return len(set_a & set_b) / len(set_a | set_b)


def _bigram_cosine_similarity(tokens_a: list[str], tokens_b: list[str]) -> float:
    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0
    bigrams_a = (
        [f"{tokens_a[i]}_{tokens_a[i + 1]}" for i in range(len(tokens_a) - 1)]
        if len(tokens_a) >= 2
        else tokens_a
    )
    bigrams_b = (
        [f"{tokens_b[i]}_{tokens_b[i + 1]}" for i in range(len(tokens_b) - 1)]
        if len(tokens_b) >= 2
        else tokens_b
    )
    counts_a = Counter(bigrams_a)
    counts_b = Counter(bigrams_b)
    shared = set(counts_a) & set(counts_b)
    dot = sum(counts_a[k] * counts_b[k] for k in shared)
    norm_a = math.sqrt(sum(v * v for v in counts_a.values()))
    norm_b = math.sqrt(sum(v * v for v in counts_b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _try_extract_json(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        loaded = json.loads(stripped)
        return loaded if isinstance(loaded, dict) else None
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(stripped):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(stripped[idx:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    return None


def _flatten_dict(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for k, v in sorted(data.items()):
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            flat.update(_flatten_dict(v, key))
        elif isinstance(v, list):
            flat[key] = json.dumps(v, sort_keys=True)
        else:
            flat[key] = str(v).strip().lower()
    return flat


def _structural_similarity(text_a: str, text_b: str) -> tuple[float, bool]:
    """Compare structured JSON fields if both outputs embed JSON objects."""
    obj_a = _try_extract_json(text_a)
    obj_b = _try_extract_json(text_b)
    if obj_a is None or obj_b is None:
        return 0.0, False
    flat_a = _flatten_dict(obj_a)
    flat_b = _flatten_dict(obj_b)
    all_keys = set(flat_a) | set(flat_b)
    if not all_keys:
        return 1.0, True
    matches = 0.0
    for key in all_keys:
        if key not in flat_a or key not in flat_b:
            continue
        if flat_a[key] == flat_b[key]:
            matches += 1.0
        else:
            # Partial lexical credit for near-equivalent string field values
            matches += 0.5 * _jaccard_similarity(
                _tokenize(flat_a[key]), _tokenize(flat_b[key])
            )
    return matches / len(all_keys), True


def compute_pair_similarity(
    sample_a: NodeInferenceSample, sample_b: NodeInferenceSample
) -> PairwiseSimilarity:
    """Compute hybrid lexical + bigram + structural similarity between two miners."""
    tokens_a = _tokenize(sample_a.output_text)
    tokens_b = _tokenize(sample_b.output_text)
    jaccard = _jaccard_similarity(tokens_a, tokens_b)
    cosine = _bigram_cosine_similarity(tokens_a, tokens_b)
    structural, has_json = _structural_similarity(
        sample_a.output_text, sample_b.output_text
    )

    if has_json:
        combined = (0.25 * jaccard) + (0.20 * cosine) + (0.55 * structural)
    else:
        combined = (0.55 * jaccard) + (0.45 * cosine)
        structural = combined

    return PairwiseSimilarity(
        session_a=sample_a.session_id,
        session_b=sample_b.session_id,
        miner_a=sample_a.miner_id,
        miner_b=sample_b.miner_id,
        lexical_jaccard=round(jaccard, 4),
        bigram_cosine=round(cosine, 4),
        structural_agreement=round(structural, 4),
        combined_score=round(combined, 4),
    )


def _percentile(values: list[int], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(ordered[low])
    weight = rank - low
    return round(ordered[low] * (1.0 - weight) + ordered[high] * weight, 2)


def evaluate_consensus(
    *,
    prompt: str,
    samples: list[NodeInferenceSample],
    quorum_threshold: float = 0.75,
    outlier_threshold: float = 0.60,
) -> ConsensusReport:
    """Evaluate multi-node Proof-of-Inference consensus, outliers, and telemetry."""
    prompt_digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
    successful = [s for s in samples if s.status == "ok" and s.output_text.strip()]
    failed = [s for s in samples if s not in successful]

    latencies = [s.latency_ms for s in samples if s.latency_ms > 0]
    telemetry = TelemetrySummary(
        total_nodes=len(samples),
        successful_nodes=len(successful),
        failed_nodes=len(failed),
        latency_p50_ms=_percentile(latencies, 50.0),
        latency_p95_ms=_percentile(latencies, 95.0),
        latency_mean_ms=round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        total_input_tokens=sum(s.input_tokens for s in samples),
        total_output_tokens=sum(s.output_tokens for s in samples),
        total_estimated_cost_usd=round(
            sum(s.estimated_cost_usd for s in samples), 6
        ),
        total_attempts=sum(s.attempts for s in samples),
        urn_recoveries=sum(1 for s in samples if s.urn_present),
        failover_events=sum(1 for s in samples if s.failover_used),
    )

    if len(successful) == 0:
        return ConsensusReport(
            prompt_digest=prompt_digest,
            consensus_score=0.0,
            min_pair_score=0.0,
            quorum_threshold=quorum_threshold,
            quorum_passed=False,
            outlier_sessions=[s.session_id for s in failed],
            outlier_miners=[s.miner_id for s in failed],
            telemetry=telemetry,
            samples=samples,
        )

    if len(successful) == 1:
        sole = successful[0]
        score = 1.0 if len(samples) == 1 else round(1.0 / len(samples), 4)
        return ConsensusReport(
            prompt_digest=prompt_digest,
            consensus_score=score,
            min_pair_score=score,
            quorum_threshold=quorum_threshold,
            quorum_passed=score >= quorum_threshold and len(failed) == 0,
            canonical_session_id=sole.session_id,
            canonical_miner_id=sole.miner_id,
            canonical_answer=sole.output_text,
            outlier_sessions=[s.session_id for s in failed],
            outlier_miners=[s.miner_id for s in failed],
            node_scores={sole.miner_id: score, **{s.miner_id: 0.0 for s in failed}},
            telemetry=telemetry,
            samples=samples,
        )

    pairwise: list[PairwiseSimilarity] = []
    peer_scores: dict[int, list[float]] = {s.session_id: [] for s in successful}

    for i in range(len(successful)):
        for j in range(i + 1, len(successful)):
            pair = compute_pair_similarity(successful[i], successful[j])
            pairwise.append(pair)
            peer_scores[successful[i].session_id].append(pair.combined_score)
            peer_scores[successful[j].session_id].append(pair.combined_score)

    # Byzantine-resilient peer support score:
    # In an N-node pool tolerating f < N/2 faulty nodes, an honest node agrees strongly
    # with the top ceil((N-1)/2) peers (e.g., max peer when N=3), whereas a Byzantine
    # outlier fails to agree with any honest cluster.
    node_support: dict[int, float] = {}
    for sid, scores in peer_scores.items():
        ordered_desc = sorted(scores, reverse=True)
        top_k = max(1, math.ceil(len(ordered_desc) / 2))
        node_support[sid] = round(sum(ordered_desc[:top_k]) / top_k, 4)

    miner_by_session = {s.session_id: s.miner_id for s in samples}
    node_scores_by_miner = {
        miner_by_session[sid]: score for sid, score in node_support.items()
    }
    for s in failed:
        node_scores_by_miner[s.miner_id] = 0.0

    # Identify Byzantine / drifting outliers using cluster support
    max_node_score = max(node_support.values())
    outlier_sessions = [s.session_id for s in failed]
    for s in successful:
        score = node_support[s.session_id]
        if score < outlier_threshold or (
            max_node_score - score >= 0.25 and max_node_score >= 0.72
        ):
            outlier_sessions.append(s.session_id)

    outlier_miners = [miner_by_session[sid] for sid in outlier_sessions]

    # Consensus score penalizes failed nodes proportionally
    pair_scores = [p.combined_score for p in pairwise]
    raw_mean = sum(pair_scores) / len(pair_scores)
    availability_ratio = len(successful) / max(1, len(samples))
    consensus_score = round(raw_mean * availability_ratio, 4)
    min_pair_score = round(min(pair_scores), 4)

    # Canonical answer = highest-support (most central) miner
    best_session_id = max(node_support, key=lambda sid: node_support[sid])
    canonical_sample = next(s for s in successful if s.session_id == best_session_id)

    quorum_passed = (
        consensus_score >= quorum_threshold
        and len(outlier_sessions) == 0
        and len(successful) >= 2
    )

    return ConsensusReport(
        prompt_digest=prompt_digest,
        consensus_score=consensus_score,
        min_pair_score=min_pair_score,
        quorum_threshold=quorum_threshold,
        quorum_passed=quorum_passed,
        canonical_session_id=canonical_sample.session_id,
        canonical_miner_id=canonical_sample.miner_id,
        canonical_answer=canonical_sample.output_text,
        outlier_sessions=outlier_sessions,
        outlier_miners=outlier_miners,
        node_scores=node_scores_by_miner,
        pairwise_matrix=pairwise,
        telemetry=telemetry,
        samples=samples,
    )
