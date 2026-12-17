import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import {
  Bot,
  Info,
  KeyRound,
  Loader2,
  Send,
  Sparkles,
  Square,
  Terminal,
  User,
} from "lucide-react";
import type { ApprovalDecision, PermissionMode } from "../types/api";
import type { RunWorkbenchState } from "../lib/workbenchState";
import { PERMISSION_LABELS, formatClock, truncate } from "../lib/format";
import { ApprovalCard } from "./ApprovalCard";

interface WorkbenchPaneProps {
  runId: string | null;
  runTitle: string | null;
  workbench: RunWorkbenchState;
  permissionMode: PermissionMode | null;
  onSend: (message: string) => void;
  onDecide: (approvalId: string, decision: ApprovalDecision) => void;
  onCancel: () => void;
}

const EXAMPLE_TASKS: string[] = [
  "Map this repository and call out the top 3 issues to fix first",
  "Read the README and summarize the project's core capabilities and setup",
  "Run the tests, find the failing case, and try to fix it",
  "Check the dependency config and give a brief health assessment",
];

export function WorkbenchPane({
  runId,
  runTitle,
  workbench,
  permissionMode,
  onSend,
  onDecide,
  onCancel,
}: WorkbenchPaneProps) {
  const [input, setInput] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const busy = workbench.sending || workbench.activeTurnId !== null;
  const canCancel = workbench.activeTurnId !== null;
  const hasTranscript =
    workbench.messages.length > 0 ||
    workbench.approvals.length > 0 ||
    workbench.streamingStatus.length > 0 ||
    workbench.streamingText.length > 0 ||
    busy;

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [
    workbench.messages.length,
    workbench.approvals.length,
    workbench.streamingStatus.length,
    workbench.streamingText.length,
    busy,
  ]);

  const submit = (): void => {
    const text = input.trim();
    if (!text || busy) {
      return;
    }
    onSend(text);
    setInput("");
    if (textareaRef.current) {
      textareaRef.current.focus();
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>): void => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      submit();
    }
  };

  const applyExample = (task: string): void => {
    setInput(task);
    if (textareaRef.current) {
      textareaRef.current.focus();
    }
  };

  return (
    <section className="pane pane-workbench" aria-label="OpenMinion Workbench">
      <header className="pane-head">
        <div className="pane-title-group">
          <span className="pane-icon pane-icon-workbench">
            <Terminal size={18} />
          </span>
          <div>
            <h2 className="pane-title">OpenMinion Workbench</h2>
            <p className="pane-subtitle">Drive the agent directly · X-Ray profiles every call live</p>
          </div>
        </div>
        <div className="session-meta" aria-label="Session identifiers">
          <span className="meta-pill" title={workbench.sessionId ?? "No session yet"}>
            <KeyRound size={12} />
            session: <code>{workbench.sessionId ? truncate(workbench.sessionId, 14) : "—"}</code>
          </span>
          <span className="meta-pill" title={workbench.threadId ?? "No thread yet"}>
            thread: <code>{workbench.threadId ? truncate(workbench.threadId, 14) : "—"}</code>
          </span>
          {workbench.sessionId ? <span className="resume-chip">resume</span> : null}
        </div>
      </header>

      <div className="chat-scroll" ref={scrollRef}>
        <div className="run-context-banner">
          <Info size={14} />
          <span>
            {runId
              ? `Current run: ${runTitle ?? runId} (${truncate(runId, 22)})`
              : "No run bound yet: sending the first task creates a new trace run automatically."}
            {permissionMode ? ` · Permission mode: ${PERMISSION_LABELS[permissionMode]}` : ""}
          </span>
        </div>

        {!hasTranscript ? (
          <div className="chat-empty">
            <div className="chat-empty-art">
              <Sparkles size={26} />
            </div>
            <h3>Give OpenMinion its first task</h3>
            <p>
              Your message goes to the real OpenMinion agent; X-Ray on the right streams the prompt
              breakdown, cache hits, and health findings for every call.
            </p>
          </div>
        ) : null}

        {workbench.messages.map((message) => (
          <div
            key={message.id}
            className={`msg-row msg-${message.role} msg-kind-${message.kind}`}
          >
            <div className="msg-avatar" aria-hidden="true">
              {message.role === "user" ? <User size={15} /> : <Bot size={15} />}
            </div>
            <div className="msg-bubble">
              <div className="msg-meta">
                <span className="msg-author">
                  {message.role === "user" ? "You" : "OpenMinion"}
                </span>
                <span className="msg-time num">{formatClock(message.ts)}</span>
              </div>
              <div className="msg-text">{message.text}</div>
            </div>
          </div>
        ))}

        {workbench.approvals.length > 0 ? (
          <div className="approval-stack">
            {workbench.approvals.map((approval) => (
              <ApprovalCard key={approval.approval_id} approval={approval} onDecide={onDecide} />
            ))}
          </div>
        ) : null}

        {busy ? (
          <div className="stream-card" aria-live="polite">
            <div className="stream-head">
              <Loader2 size={15} className="spin" />
              <span className="stream-title">
                {workbench.sending ? "Submitting task..." : "OpenMinion is running..."}
              </span>
              {workbench.activeTurnId ? (
                <span className="turn-chip num" title={workbench.activeTurnId}>
                  turn {truncate(workbench.activeTurnId, 12)}
                </span>
              ) : null}
            </div>
            {workbench.streamingStatus.length > 0 ? (
              <ul className="stream-steps">
                {workbench.streamingStatus.map((line, index) => (
                  <li
                    key={`${index}-${line}`}
                    className={`stream-step ${
                      index === workbench.streamingStatus.length - 1 ? "is-current" : ""
                    }`}
                  >
                    <span className="step-dot" aria-hidden="true" />
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            ) : null}
            {workbench.streamingText.length > 0 ? (
              <div className="stream-text">
                {workbench.streamingText}
                <span className="stream-caret" aria-hidden="true" />
              </div>
            ) : null}
          </div>
        ) : null}
      </div>

      <footer className="composer">
        <div className="example-row">
          <span className="example-label">Quick Examples</span>
          {EXAMPLE_TASKS.map((task) => (
            <button
              key={task}
              type="button"
              className="example-chip"
              disabled={busy}
              title={task}
              onClick={() => applyExample(task)}
            >
              {task}
            </button>
          ))}
        </div>
        <div className="composer-box">
          <textarea
            id="workbench-input"
            ref={textareaRef}
            className="composer-input"
            value={input}
            rows={3}
            placeholder="Describe the task for OpenMinion... (Ctrl+Enter to send)"
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={handleKeyDown}
            aria-label="Workbench task input"
          />
          <div className="composer-actions">
            <span className="composer-hint">
              <kbd>Ctrl</kbd> + <kbd>Enter</kbd> to send
            </span>
            {canCancel ? (
              <button type="button" className="btn btn-danger-outline" onClick={onCancel}>
                <Square size={13} fill="currentColor" />
                Stop
              </button>
            ) : null}
            <button
              type="button"
              className="btn btn-accent"
              disabled={busy || input.trim().length === 0}
              onClick={submit}
            >
              {busy ? <Loader2 size={15} className="spin" /> : <Send size={15} />}
              {workbench.sending ? "Submitting..." : "Send"}
            </button>
          </div>
        </div>
      </footer>
    </section>
  );
}
