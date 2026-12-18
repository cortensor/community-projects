"""Multi-miner PoI + PoUW Semantic Quorum Router & Epistemic Divergence Scorer."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import math
import re
from typing import Sequence


_TOKEN_RE = re.compile(r"[a-z0-9_x.]+")


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def tokenize_semantic(text: str) -> list[str]:
    return [tok for tok in _TOKEN_RE.findall((text or "").lower()) if len(tok) > 1]


def compute_merkle_root(leaves: Sequence[str]) -> str:
    """Compute deterministic domain-separated binary SHA-256 Merkle root."""
    if not leaves:
        return sha256_hex("")
    level = [sha256_hex(f"leaf:{leaf}") for leaf in leaves]
    while len(level) > 1:
        next_level: list[str] = []
        for idx in range(0, len(level), 2):
            left = level[idx]
            right = level[idx + 1] if idx + 1 < len(level) else left
            next_level.append(sha256_hex(f"node:{left}:{right}"))
        level = next_level
    return level[0]


@dataclass(frozen=True)
class MinerSample:
    miner_id: str
    session_id: int
    model: str
    output_text: str
    latency_ms: int = 0
    live_inference: bool = True

    @property
    def output_sha256(self) -> str:
        return sha256_hex(f"{self.miner_id}:{self.session_id}:{self.output_text}")

    @property
    def merkle_leaf(self) -> str:
        return f"{self.miner_id}|{self.session_id}|{self.output_sha256}"


@dataclass(frozen=True)
class QuorumResult:
    quorum_reached: bool
    quorum_count: int
    total_miners: int
    winner_miner_id: str
    winner_output: str
    winner_output_sha256: str
    miner_merkle_root: str
    epistemic_divergence_jsd: float
    avg_similarity: float
    pairwise_jaccard: list[list[float]]
    per_miner_similarity: dict[str, float]
    agreeing_miners: list[str] = field(default_factory=list)
    outliers_isolated: list[str] = field(default_factory=list)


def _compute_normalized_jsd(token_lists: Sequence[Sequence[str]]) -> float:
    k = len(token_lists)
    if k <= 1:
        return 0.0
    vocab = sorted({tok for tl in token_lists for tok in tl})
    if not vocab:
        return 0.0

    eps = 1e-6
    dists: list[list[float]] = []
    for tl in token_lists:
        counts: dict[str, int] = {}
        for tok in tl:
            counts[tok] = counts.get(tok, 0) + 1
        denom = len(tl) + eps * len(vocab)
        dists.append([(counts.get(word, 0) + eps) / denom for word in vocab])

    mixture = [sum(dist[idx] for dist in dists) / k for idx in range(len(vocab))]
    jsd = 0.0
    for dist in dists:
        kl = sum(p * math.log2(p / m) for p, m in zip(dist, mixture) if p > 0 and m > 0)
        jsd += kl / k

    max_jsd = math.log2(k)
    return round(min(1.0, max(0.0, jsd / max_jsd)), 4)


def compute_epistemic_quorum(
    samples: Sequence[MinerSample],
    *,
    similarity_threshold: float = 0.22,
    quorum_fraction: float = 2.0 / 3.0,
) -> QuorumResult:
    """Evaluate multi-miner PoI/PoUW consensus, isolate Byzantine outliers, and build Merkle commitment."""
    if not samples:
        raise ValueError("compute_epistemic_quorum requires at least one MinerSample")

    token_lists = [tokenize_semantic(s.output_text) for s in samples]
    token_sets = [set(tl) for tl in token_lists]
    n = len(samples)

    pairwise: list[list[float]] = [[1.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            inter = len(token_sets[i] & token_sets[j])
            union = len(token_sets[i] | token_sets[j])
            sim = 1.0 if union == 0 else round(inter / union, 4)
            pairwise[i][j] = sim
            pairwise[j][i] = sim

    per_miner_avg: dict[str, float] = {}
    agreeing: list[tuple[float, MinerSample]] = []
    outliers: list[str] = []

    for idx, sample in enumerate(samples):
        peers = [pairwise[idx][j] for j in range(n) if j != idx]
        avg_sim = round(sum(peers) / len(peers), 4) if peers else 1.0
        max_peer = max(peers) if peers else 1.0
        per_miner_avg[sample.miner_id] = avg_sim
        if max_peer >= similarity_threshold:
            agreeing.append((avg_sim, sample))
        else:
            outliers.append(sample.miner_id)

    agreeing.sort(key=lambda pair: (-pair[0], pair[1].session_id))
    winner = agreeing[0][1] if agreeing else samples[0]
    required = math.ceil(n * quorum_fraction)
    quorum_reached = len(agreeing) >= required
    jsd = _compute_normalized_jsd(token_lists)
    merkle_root = compute_merkle_root([s.merkle_leaf for s in samples])
    overall_avg = round(sum(per_miner_avg.values()) / n, 4)

    return QuorumResult(
        quorum_reached=quorum_reached,
        quorum_count=len(agreeing),
        total_miners=n,
        winner_miner_id=winner.miner_id,
        winner_output=winner.output_text,
        winner_output_sha256=winner.output_sha256,
        miner_merkle_root=merkle_root,
        epistemic_divergence_jsd=jsd,
        avg_similarity=overall_avg,
        pairwise_jaccard=pairwise,
        per_miner_similarity=per_miner_avg,
        agreeing_miners=[s.miner_id for _, s in agreeing],
        outliers_isolated=outliers,
    )
