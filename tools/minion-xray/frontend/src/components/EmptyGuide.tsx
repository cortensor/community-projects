import { Layers, Loader2, MessageSquarePlus, ScanLine, Sparkles, Stethoscope } from "lucide-react";

interface EmptyGuideProps {
  loadingDemo: boolean;
  creatingRun: boolean;
  onLoadDemo: () => void;
  onCreateRun: () => void;
  onFocusComposer: () => void;
}

const GUIDE_STEPS: Array<{
  num: string;
  icon: typeof Sparkles;
  title: string;
  desc: string;
}> = [
  {
    num: "01",
    icon: Layers,
    title: "Load the offline demo",
    desc: "Import demo-bloat-tax in one click and get a complete trace with cache busts and context bloat.",
  },
  {
    num: "02",
    icon: ScanLine,
    title: "Inspect tokens and cache",
    desc: "Explore per-call context composition, red cache-bust markers, and exact wasted-token counts in X-Ray charts.",
  },
  {
    num: "03",
    icon: Stethoscope,
    title: "Get an AI Doctor report",
    desc: "Run OpenMinion audit subagents for prioritized recommendations with token-savings estimates.",
  },
];

export function EmptyGuide({
  loadingDemo,
  creatingRun,
  onLoadDemo,
  onCreateRun,
  onFocusComposer,
}: EmptyGuideProps) {
  return (
    <section className="empty-guide" aria-label="Quick start">
      <div className="empty-guide-card">
        <div className="empty-guide-badge">
          <Sparkles size={14} />
          Understand Minion X-Ray in 3 steps
        </div>
        <h2 className="empty-guide-title">See every OpenMinion token and every cache bust</h2>
        <p className="empty-guide-lead">
          No trace runs yet. Load the built-in offline demo to understand context bloat, prompt cache
          hit-rate drops, and AI Doctor recommendations in 30 seconds; or send a real task to
          OpenMinion in the left workbench to capture calls live.
        </p>

        <div className="empty-guide-actions">
          <button type="button" className="btn btn-demo btn-lg" onClick={onLoadDemo} disabled={loadingDemo}>
            {loadingDemo ? <Loader2 size={16} className="spin" /> : <Sparkles size={16} />}
            {loadingDemo ? "Loading demo..." : "Load Demo"}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-lg"
            onClick={onCreateRun}
            disabled={creatingRun}
          >
            {creatingRun ? <Loader2 size={16} className="spin" /> : <MessageSquarePlus size={16} />}
            New Run
          </button>
          <button type="button" className="btn btn-ghost btn-lg" onClick={onFocusComposer}>
            Enter a task on the left →
          </button>
        </div>

        <div className="empty-guide-steps">
          {GUIDE_STEPS.map((step) => {
            const Icon = step.icon;
            return (
              <article className="guide-step" key={step.num}>
                <div className="guide-step-head">
                  <span className="guide-step-icon">
                    <Icon size={16} />
                  </span>
                  <span className="guide-step-num num">{step.num}</span>
                </div>
                <h4 className="guide-step-title">{step.title}</h4>
                <p className="guide-step-desc">{step.desc}</p>
              </article>
            );
          })}
        </div>
      </div>
    </section>
  );
}
