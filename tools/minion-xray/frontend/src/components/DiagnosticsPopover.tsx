import { useEffect, useState, type ReactNode } from "react";
import { AlertCircle, Loader2, RefreshCw, Stethoscope, X } from "lucide-react";
import type { OpenMinionDiagnosticsResponse } from "../types/api";
import { getOpenMinionDiagnostics } from "../lib/apiClient";
import { errorMessage } from "../lib/format";
import { isRecord } from "../lib/guards";

interface DiagnosticsPopoverProps {
  onClose: () => void;
}

function renderValue(value: unknown): ReactNode {
  if (value === null || value === undefined) {
    return <span className="json-null">—</span>;
  }
  if (typeof value === "string") {
    return <span className="json-string">{value}</span>;
  }
  if (typeof value === "number") {
    return <span className="json-number num">{value}</span>;
  }
  if (typeof value === "boolean") {
    return <span className="json-boolean">{value ? "true" : "false"}</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) {
      return <span className="json-null">[]</span>;
    }
    return (
      <ul className="diag-list">
        {value.map((item, index) => (
          <li key={index}>{renderValue(item)}</li>
        ))}
      </ul>
    );
  }
  if (isRecord(value)) {
    const entries = Object.entries(value);
    if (entries.length === 0) {
      return <span className="json-null">{"{}"}</span>;
    }
    return (
      <dl className="diag-kv">
        {entries.map(([key, child]) => (
          <div className="diag-kv-row" key={key}>
            <dt>{key}</dt>
            <dd>{renderValue(child)}</dd>
          </div>
        ))}
      </dl>
    );
  }
  return <span>{String(value)}</span>;
}

export function DiagnosticsPopover({ onClose }: DiagnosticsPopoverProps) {
  const [data, setData] = useState<OpenMinionDiagnosticsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    getOpenMinionDiagnostics()
      .then((result) => {
        if (!cancelled) {
          setData(result);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(errorMessage(err));
          setData(null);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [tick]);

  useEffect(() => {
    const handleKey = (event: KeyboardEvent): void => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose]);

  const runtime = data && "runtime_posture" in data ? data.runtime_posture : undefined;
  const inventory =
    data && "tool_inventory_report" in data ? data.tool_inventory_report : undefined;
  const extraEntries = data
    ? Object.entries(data).filter(
        ([key]) => key !== "runtime_posture" && key !== "tool_inventory_report",
      )
    : [];
  const hasKnown = runtime !== undefined || inventory !== undefined;
  const isEmpty = data !== null && !hasKnown && extraEntries.length === 0;

  return (
    <>
      <div className="popover-scrim" onClick={onClose} aria-hidden="true" />
      <aside
        className="popover-panel diagnostics-popover"
        role="dialog"
        aria-modal="false"
        aria-label="OpenMinion runtime diagnostics"
      >
        <header className="popover-head">
          <div className="popover-title-group">
            <span className="popover-icon">
              <Stethoscope size={16} />
            </span>
            <div>
              <h3 className="popover-title">Runtime Diagnostics</h3>
              <p className="popover-subtitle">GET /api/openminion/diagnostics · read-only</p>
            </div>
          </div>
          <div className="popover-head-actions">
            <button
              type="button"
              className="icon-btn"
              onClick={() => setTick((value) => value + 1)}
              disabled={loading}
              aria-label="Refresh runtime diagnostics"
              title="Refresh"
            >
              <RefreshCw size={15} className={loading ? "spin" : ""} />
            </button>
            <button type="button" className="icon-btn" onClick={onClose} aria-label="Close runtime diagnostics">
              <X size={16} />
            </button>
          </div>
        </header>

        <div className="popover-body">
          {loading && !data ? (
            <div className="popover-state">
              <Loader2 size={16} className="spin" />
              <span>Loading OpenMinion runtime diagnostics...</span>
            </div>
          ) : null}

          {error ? (
            <div className="inline-alert inline-alert-error" role="alert">
              <AlertCircle size={15} />
              <span>Failed to load: {error}</span>
            </div>
          ) : null}

          {data !== null && !error ? (
            <>
              {runtime !== undefined ? (
                <section className="diag-section">
                  <h4 className="diag-section-title">Runtime Posture · runtime_posture</h4>
                  <div className="diag-value">{renderValue(runtime)}</div>
                </section>
              ) : null}
              {inventory !== undefined ? (
                <section className="diag-section">
                  <h4 className="diag-section-title">
                    Tool Inventory · tool_inventory_report
                  </h4>
                  <div className="diag-value">{renderValue(inventory)}</div>
                </section>
              ) : null}
              {extraEntries.length > 0 ? (
                <section className="diag-section">
                  <h4 className="diag-section-title">Other Diagnostic Fields</h4>
                  <div className="diag-value">{renderValue(Object.fromEntries(extraEntries))}</div>
                </section>
              ) : null}
              {isEmpty ? (
                <div className="popover-state">
                  <span>Diagnostics returned no data; OpenMinion runtime has not published diagnostics yet.</span>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </aside>
    </>
  );
}
