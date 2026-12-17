import { AlertTriangle, CheckCircle2, Info, ShieldAlert } from "lucide-react";
import type { HealthFinding, Severity } from "../types/api";
import {
  FINDING_LABELS,
  SEVERITY_LABELS,
  SEVERITY_RANK,
  formatTokens,
} from "../lib/format";

interface FindingsListProps {
  findings: HealthFinding[];
  selectedCallIndex: number | null;
  onSelectCall: (callIndex: number) => void;
}

function SeverityIcon({ severity }: { severity: Severity }) {
  if (severity === "critical") {
    return <ShieldAlert size={15} />;
  }
  if (severity === "warn") {
    return <AlertTriangle size={15} />;
  }
  return <Info size={15} />;
}

export function FindingsList({ findings, selectedCallIndex, onSelectCall }: FindingsListProps) {
  if (findings.length === 0) {
    return (
      <div className="findings-empty">
        <CheckCircle2 size={18} />
        <span>No health findings; context is clean.</span>
      </div>
    );
  }

  const sorted = [...findings].sort((a, b) => {
    const rank = SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity];
    return rank !== 0 ? rank : b.wasted_tokens - a.wasted_tokens;
  });

  return (
    <div className="findings-list">
      {sorted.map((finding) => (
        <button
          key={finding.finding_id}
          type="button"
          className={`finding-item severity-${finding.severity} ${
            selectedCallIndex === finding.call_index ? "is-selected" : ""
          }`}
          onClick={() => onSelectCall(finding.call_index)}
          title="Click to jump to the matching call"
        >
          <span className={`severity-badge severity-badge-${finding.severity}`}>
            <SeverityIcon severity={finding.severity} />
            {SEVERITY_LABELS[finding.severity]}
          </span>
          <span className="finding-body">
            <span className="finding-topline">
              <span className="finding-title">{finding.title}</span>
              <span className="finding-waste num">-{formatTokens(finding.wasted_tokens)} Token</span>
            </span>
            <span className="finding-meta">
              <span className="code-chip">{finding.code}</span>
              <span className="finding-code-name">{FINDING_LABELS[finding.code]}</span>
              <span className="finding-call">Call #{finding.call_index}</span>
            </span>
            <span className="finding-summary">{finding.summary}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
