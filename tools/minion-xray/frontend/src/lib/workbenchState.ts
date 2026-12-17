import type {
  ApprovalDecision,
  WorkbenchApprovalRequestedPayload,
  WorkbenchCompletedPayload,
} from "../types/api";
import { normalizeTurnErrors } from "./format";

export const DRAFT_RUN_KEY = "__draft__";

export type ChatMessageKind = "normal" | "error" | "notice";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  kind: ChatMessageKind;
  ts: string;
}

export interface ApprovalItem {
  approval_id: string;
  turn_id: string;
  source: "workbench" | "doctor";
  tool_name: string;
  args: Record<string, unknown>;
  risk_summary: string;
  decision: ApprovalDecision | null;
  pending: boolean;
  error: string | null;
}

export interface RunWorkbenchState {
  messages: ChatMessage[];
  approvals: ApprovalItem[];
  activeTurnId: string | null;
  activeTurnRunId: string | null;
  sending: boolean;
  streamingStatus: string[];
  streamingText: string;
  sessionId: string | null;
  threadId: string | null;
  lastErrors: string[];
  dismissedTurns: string[];
}

export interface WorkbenchState {
  currentRunId: string | null;
  byRun: Record<string, RunWorkbenchState>;
}

const MAX_STREAM_STATUS_LINES = 12;

let messageSequence = 0;

function nextMessageId(prefix: string): string {
  messageSequence += 1;
  return `${prefix}-${Date.now()}-${messageSequence}`;
}

export function emptyRunWorkbench(): RunWorkbenchState {
  return {
    messages: [],
    approvals: [],
    activeTurnId: null,
    activeTurnRunId: null,
    sending: false,
    streamingStatus: [],
    streamingText: "",
    sessionId: null,
    threadId: null,
    lastErrors: [],
    dismissedTurns: [],
  };
}

const EMPTY_RUN: RunWorkbenchState = emptyRunWorkbench();

export function initialWorkbenchState(): WorkbenchState {
  return { currentRunId: null, byRun: {} };
}

export function runKeyFor(runId: string | null): string {
  return runId ?? DRAFT_RUN_KEY;
}

export function selectRunWorkbench(
  state: WorkbenchState,
  runId: string | null,
): RunWorkbenchState {
  return state.byRun[runKeyFor(runId)] ?? EMPTY_RUN;
}

export function activeTurnIdFor(state: WorkbenchState): string | null {
  return selectRunWorkbench(state, state.currentRunId).activeTurnId;
}

export type WorkbenchAction =
  | { type: "select_run"; runId: string | null }
  | { type: "hydrate_session"; runId: string; sessionId: string | null }
  | { type: "user_message"; runKey: string; text: string; ts: string }
  | {
      type: "turn_submitted";
      runKey: string;
      runId: string;
      turnId: string;
      sessionId: string;
    }
  | { type: "turn_submit_failed"; runKey: string; message: string; ts: string }
  | {
      type: "chunk";
      runId: string;
      turnId: string;
      kind: "status" | "approval" | "final_text";
      text: string;
      ts: string;
    }
  | {
      type: "approval_requested";
      runId: string;
      payload: WorkbenchApprovalRequestedPayload;
    }
  | { type: "approval_resolving"; runId: string; approvalId: string }
  | {
      type: "approval_resolved";
      runId: string;
      approvalId: string;
      decision: ApprovalDecision;
    }
  | { type: "approval_resolve_failed"; runId: string; approvalId: string; message: string }
  | { type: "completed"; runId: string; payload: WorkbenchCompletedPayload; ts: string }
  | { type: "turn_cancelled"; runId: string; turnId: string; ts: string }
  | { type: "cancel_failed"; runId: string; turnId: string; message: string; ts: string }
  | { type: "remove_run"; runId: string };

function patchRun(
  state: WorkbenchState,
  key: string,
  updater: (run: RunWorkbenchState) => RunWorkbenchState,
): WorkbenchState {
  const current = state.byRun[key] ?? EMPTY_RUN;
  return {
    ...state,
    byRun: { ...state.byRun, [key]: updater(current) },
  };
}

function appendMessage(
  run: RunWorkbenchState,
  role: ChatMessage["role"],
  text: string,
  kind: ChatMessageKind,
  ts: string,
): RunWorkbenchState {
  const message: ChatMessage = {
    id: nextMessageId(role === "user" ? "u" : "a"),
    role,
    text,
    kind,
    ts,
  };
  return { ...run, messages: [...run.messages, message] };
}

function mergeIntoNewRun(
  draft: RunWorkbenchState,
  target: RunWorkbenchState,
): RunWorkbenchState {
  return {
    ...target,
    messages: [...draft.messages, ...target.messages],
    approvals: [...target.approvals, ...draft.approvals],
    streamingStatus: target.streamingStatus.length > 0 ? target.streamingStatus : draft.streamingStatus,
    streamingText: target.streamingText.length > 0 ? target.streamingText : draft.streamingText,
    lastErrors: target.lastErrors.length > 0 ? target.lastErrors : draft.lastErrors,
  };
}

function reduceCompleted(
  run: RunWorkbenchState,
  payload: WorkbenchCompletedPayload,
  ts: string,
): RunWorkbenchState {
  const dismissed = run.dismissedTurns.includes(payload.turn_id);
  let next: RunWorkbenchState = {
    ...run,
    sessionId: payload.session_id || run.sessionId,
    threadId: payload.thread_id || run.threadId,
    dismissedTurns: run.dismissedTurns.filter((id) => id !== payload.turn_id),
  };
  const isCurrentTurn = next.activeTurnId === null || next.activeTurnId === payload.turn_id;
  if (next.activeTurnId === payload.turn_id) {
    next = { ...next, activeTurnId: null, activeTurnRunId: null, sending: false };
  }
  if (dismissed || !isCurrentTurn) {
    return next;
  }
  next = { ...next, streamingStatus: [], streamingText: "" };
  const errors = normalizeTurnErrors(payload.errors);
  next = { ...next, lastErrors: errors };
  if (payload.final_text.trim().length > 0) {
    next = appendMessage(next, "assistant", payload.final_text, "normal", ts);
  }
  if (errors.length > 0) {
    next = appendMessage(next, "assistant", errors.join("\n"), "error", ts);
  }
  return next;
}

function reduceApprovalRequested(
  run: RunWorkbenchState,
  payload: WorkbenchApprovalRequestedPayload,
): RunWorkbenchState {
  const item: ApprovalItem = {
    approval_id: payload.approval_id,
    turn_id: payload.turn_id,
    source: payload.source,
    tool_name: payload.tool_name,
    args: payload.args,
    risk_summary: payload.risk_summary,
    decision: null,
    pending: false,
    error: null,
  };
  const existingIndex = run.approvals.findIndex((a) => a.approval_id === payload.approval_id);
  if (existingIndex === -1) {
    return { ...run, approvals: [...run.approvals, item] };
  }
  const approvals = run.approvals.slice();
  approvals[existingIndex] = { ...item, decision: run.approvals[existingIndex].decision };
  return { ...run, approvals };
}

function patchApproval(
  run: RunWorkbenchState,
  approvalId: string,
  updater: (item: ApprovalItem) => ApprovalItem,
): RunWorkbenchState {
  if (!run.approvals.some((a) => a.approval_id === approvalId)) {
    return run;
  }
  return {
    ...run,
    approvals: run.approvals.map((item) => (item.approval_id === approvalId ? updater(item) : item)),
  };
}

export function workbenchReducer(state: WorkbenchState, action: WorkbenchAction): WorkbenchState {
  switch (action.type) {
    case "select_run":
      return { ...state, currentRunId: action.runId };

    case "hydrate_session":
      return patchRun(state, action.runId, (run) => {
        if (run.sessionId !== null || !action.sessionId) {
          return run;
        }
        return { ...run, sessionId: action.sessionId };
      });

    case "user_message":
      return patchRun(state, action.runKey, (run) =>
        appendMessage(
          {
            ...run,
            sending: true,
            streamingStatus: [],
            streamingText: "",
            lastErrors: [],
          },
          "user",
          action.text,
          "normal",
          action.ts,
        ),
      );

    case "turn_submitted": {
      const oldRun = state.byRun[action.runKey] ?? EMPTY_RUN;
      const targetRun = state.byRun[action.runId] ?? EMPTY_RUN;
      const base =
        action.runKey === action.runId ? oldRun : mergeIntoNewRun(oldRun, targetRun);
      const nextRun: RunWorkbenchState = {
        ...base,
        sending: false,
        activeTurnId: action.turnId,
        activeTurnRunId: action.runId,
        sessionId: base.sessionId ?? (action.sessionId || null),
      };
      const byRun = { ...state.byRun, [action.runId]: nextRun };
      if (action.runKey !== action.runId) {
        delete byRun[action.runKey];
      }
      return { ...state, currentRunId: action.runId, byRun };
    }

    case "turn_submit_failed":
      return patchRun(state, action.runKey, (run) => {
        const cleared: RunWorkbenchState = {
          ...run,
          sending: false,
          activeTurnId: run.activeTurnId,
          streamingStatus: [],
          streamingText: "",
          lastErrors: [action.message],
        };
        return appendMessage(cleared, "assistant", action.message, "error", action.ts);
      });

    case "chunk": {
      const key = action.runId;
      const run = state.byRun[key] ?? EMPTY_RUN;
      if (run.dismissedTurns.includes(action.turnId)) {
        return state;
      }
      if (run.activeTurnId !== null && run.activeTurnId !== action.turnId) {
        return state;
      }
      return patchRun(state, key, (current) => {
        const withTurn = {
          ...current,
          activeTurnId: current.activeTurnId ?? action.turnId,
          activeTurnRunId: current.activeTurnRunId ?? action.runId,
        };
        if (action.kind === "final_text") {
          return { ...withTurn, streamingText: withTurn.streamingText + action.text };
        }
        const status = [...withTurn.streamingStatus, action.text].slice(-MAX_STREAM_STATUS_LINES);
        return { ...withTurn, streamingStatus: status };
      });
    }

    case "approval_requested":
      return patchRun(state, action.runId, (run) =>
        reduceApprovalRequested(run, action.payload),
      );

    case "approval_resolving":
      return patchRun(state, action.runId, (run) =>
        patchApproval(run, action.approvalId, (item) => ({
          ...item,
          pending: true,
          error: null,
        })),
      );

    case "approval_resolved":
      return patchRun(state, action.runId, (run) =>
        patchApproval(run, action.approvalId, (item) => ({
          ...item,
          pending: false,
          decision: action.decision,
          error: null,
        })),
      );

    case "approval_resolve_failed":
      return patchRun(state, action.runId, (run) =>
        patchApproval(run, action.approvalId, (item) => ({
          ...item,
          pending: false,
          error: action.message,
        })),
      );

    case "completed":
      return patchRun(state, action.runId, (run) =>
        reduceCompleted(run, action.payload, action.ts),
      );

    case "turn_cancelled":
      return patchRun(state, action.runId, (run) => {
        const cleared: RunWorkbenchState = {
          ...run,
          activeTurnId: null,
          activeTurnRunId: null,
          sending: false,
          streamingStatus: [],
          streamingText: "",
          dismissedTurns: [...run.dismissedTurns, action.turnId],
        };
        return appendMessage(cleared, "assistant", "Turn execution stopped.", "notice", action.ts);
      });

    case "cancel_failed":
      return patchRun(state, action.runId, (run) => {
        const message = `Failed to stop: ${action.message}`;
        return appendMessage(
          { ...run, lastErrors: [message] },
          "assistant",
          message,
          "error",
          action.ts,
        );
      });

    case "remove_run": {
      const byRun = { ...state.byRun };
      delete byRun[action.runId];
      delete byRun[DRAFT_RUN_KEY];
      const currentRunId = state.currentRunId === action.runId ? null : state.currentRunId;
      return { currentRunId, byRun };
    }

    default:
      return state;
  }
}
