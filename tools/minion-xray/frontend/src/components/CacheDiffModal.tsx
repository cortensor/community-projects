import { useEffect } from "react";
import { GitCompareArrows, X } from "lucide-react";
import type { CacheBustDiff } from "../types/api";
import { formatPercent, formatTokens } from "../lib/format";

interface CacheDiffModalProps {
  diff: CacheBustDiff;
  onClose: () => void;
}

interface SnippetSplit {
  prevPrefix: string;
  prevRest: string;
  currPrefix: string;
  currRest: string;
  localOffset: number;
}

function splitSnippets(prev: string, curr: string): SnippetSplit {
  const limit = Math.min(prev.length, curr.length);
  let index = 0;
  while (index < limit && prev[index] === curr[index]) {
    index += 1;
  }
  return {
    prevPrefix: prev.slice(0, index),
    prevRest: prev.slice(index),
    currPrefix: curr.slice(0, index),
    currRest: curr.slice(index),
    localOffset: index,
  };
}

function EmptyMark() {
  return <span className="diff-empty">(snippet ends here)</span>;
}

export function CacheDiffModal({ diff, onClose }: CacheDiffModalProps) {
  useEffect(() => {
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const split = splitSnippets(diff.prev_snippet, diff.curr_snippet);
  const identical = split.prevRest.length === 0 && split.currRest.length === 0;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className="modal-card modal-wide cache-diff-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="cache-diff-title"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="modal-head">
          <div className="modal-title-group">
            <span className="modal-icon modal-icon-danger">
              <GitCompareArrows size={18} />
            </span>
            <div>
              <h2 id="cache-diff-title" className="modal-title">
                Cache Bust Diff
              </h2>
              <p className="modal-subtitle">
                Call #{diff.prev_call_index} → Call #{diff.call_index} · Prompt cache prefix bust analysis
              </p>
            </div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close cache bust details">
            <X size={18} />
          </button>
        </div>

        <div className="diff-summary-grid">
          <div className="diff-summary-tile">
            <span className="diff-tile-label">Hit Rate Drop</span>
            <span className="diff-tile-value num">
              <span className="hit-prev">{formatPercent(diff.prev_cache_hit_ratio, 0)}</span>
              <span className="hit-arrow">→</span>
              <span className="hit-curr">{formatPercent(diff.curr_cache_hit_ratio, 0)}</span>
            </span>
          </div>
          <div className="diff-summary-tile">
            <span className="diff-tile-label">Divergence Section</span>
            <span className="diff-tile-value diff-tile-mono">{diff.divergence_section}</span>
          </div>
          <div className="diff-summary-tile">
            <span className="diff-tile-label">First Divergence Offset</span>
            <span className="diff-tile-value num">#{diff.lcp_char_offset}</span>
          </div>
          <div className="diff-summary-tile diff-summary-waste">
            <span className="diff-tile-label">Estimated Wasted Tokens</span>
            <span className="diff-tile-value num">
              -{formatTokens(diff.estimated_wasted_tokens)}
            </span>
          </div>
        </div>

        <div className="diff-note">
          The context prefix first diverged at character <span className="num">{diff.lcp_char_offset}</span>{" "}
          in the{" "}
          <span className="code-chip">{diff.divergence_section}</span> section; no tokens after that
          point can reuse the previous call's cache.
        </div>

        <div className="diff-panels">
          <div className="diff-panel diff-panel-prev">
            <div className="diff-panel-head">
              <span className="diff-tag diff-tag-prev">Previous #{diff.prev_call_index}</span>
              <span className="diff-panel-meta num">
                Cache hit {formatPercent(diff.prev_cache_hit_ratio, 0)}
              </span>
            </div>
            <pre className="diff-code">
              <span className="diff-common">{split.prevPrefix}</span>
              {split.prevRest.length > 0 ? (
                <mark className="diff-del">{split.prevRest}</mark>
              ) : identical ? null : (
                <EmptyMark />
              )}
            </pre>
          </div>

          <div className="diff-panel diff-panel-curr">
            <div className="diff-panel-head">
              <span className="diff-tag diff-tag-curr">Current #{diff.call_index}</span>
              <span className="diff-panel-meta num">
                Cache hit {formatPercent(diff.curr_cache_hit_ratio, 0)}
              </span>
            </div>
            <pre className="diff-code">
              <span className="diff-common">{split.currPrefix}</span>
              {split.currRest.length > 0 ? (
                <mark className="diff-add">{split.currRest}</mark>
              ) : identical ? null : (
                <EmptyMark />
              )}
            </pre>
          </div>
        </div>

        <div className="diff-legend">
          <span className="diff-legend-item">
            <span className="diff-swatch diff-swatch-common" />
            Shared cache prefix
          </span>
          <span className="diff-legend-item">
            <span className="diff-swatch diff-swatch-del" />
            Previous content (changed in this call)
          </span>
          <span className="diff-legend-item">
            <span className="diff-swatch diff-swatch-add" />
            New content in this call (caused the bust)
          </span>
          <span className="diff-local-offset">
            {identical
              ? "Both snippets match; divergence is at the global offset"
              : `First divergence within snippet at character ${split.localOffset}`}
          </span>
        </div>

        <div className="modal-foot">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
}
