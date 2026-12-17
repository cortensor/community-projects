import { useCallback, useReducer, useRef } from "react";
import type {
  ApprovalDecision,
  PermissionMode,
  WSEvent,
  WorkbenchTurnRequest,
} from "../types/api";
import {
  cancelWorkbenchTurn,
  resolveApproval,
  submitWorkbenchTurn,
} from "../lib/apiClient";
import { errorMessage, extractChunkText } from "../lib/format";
import type { ToastKind } from "../lib/traceHelpers";
import {
  DRAFT_RUN_KEY,
  emptyRunWorkbench,
  initialWorkbenchState,
  workbenchReducer,
  type WorkbenchState,
} from "../lib/workbenchState";

export interface WorkbenchControllerOptions {
  selectedRunId: string | null;
  permissionMode: PermissionMode;
  onSelectRun: (runId: string) => void;
  onRunsChanged: () => void;
  onNotify: (kind: ToastKind, text: string) => void;
}

export interface WorkbenchController {
  state: WorkbenchState;
  handleEvent: (event: WSEvent) => void;
  sendTurn: (message: string) => void;
  decideApproval: (approvalId: string, decision: ApprovalDecision) => void;
  cancelTurn: () => void;
  hydrateSession: (runId: string, sessionId: string | null) => void;
  removeRun: (runId: string) => void;
}

function chunkFallbackText(kind: "status" | "approval" | "final_text"): string {
  if (kind === "approval") {
    return "Tool call awaiting approval...";
  }
  if (kind === "status") {
    return "OpenMinion is working...";
  }
  return "";
}

export function useWorkbenchController(options: WorkbenchControllerOptions): WorkbenchController {
  const [state, dispatch] = useReducer(workbenchReducer, undefined, initialWorkbenchState);

  const stateRef = useRef(state);
  stateRef.current = state;
  const selectedRunIdRef = useRef(options.selectedRunId);
  selectedRunIdRef.current = options.selectedRunId;
  const permissionModeRef = useRef(options.permissionMode);
  permissionModeRef.current = options.permissionMode;
  const onSelectRunRef = useRef(options.onSelectRun);
  onSelectRunRef.current = options.onSelectRun;
  const onRunsChangedRef = useRef(options.onRunsChanged);
  onRunsChangedRef.current = options.onRunsChanged;
  const onNotifyRef = useRef(options.onNotify);
  onNotifyRef.current = options.onNotify;

  const handleEvent = useCallback((event: WSEvent): void => {
    switch (event.type) {
      case "workbench.chunk": {
        const kind = event.payload.kind;
        const text =
          extractChunkText(event.payload.data) || chunkFallbackText(kind);
        if (kind === "final_text" && text.length === 0) {
          return;
        }
        dispatch({
          type: "chunk",
          runId: event.run_id,
          turnId: event.payload.turn_id,
          kind,
          text,
          ts: event.ts,
        });
        break;
      }
      case "workbench.approval_requested": {
        dispatch({
          type: "approval_requested",
          runId: event.run_id,
          payload: event.payload,
        });
        onNotifyRef.current(
          "info",
          event.payload.source === "doctor"
            ? "AI Doctor requested a tool call: review it in the approval card on the left"
            : `Tool "${event.payload.tool_name}" awaits approval`,
        );
        break;
      }
      case "workbench.approval_resolved": {
        dispatch({
          type: "approval_resolved",
          runId: event.run_id,
          approvalId: event.payload.approval_id,
          decision: event.payload.decision,
        });
        break;
      }
      case "workbench.completed": {
        dispatch({
          type: "completed",
          runId: event.run_id,
          payload: event.payload,
          ts: event.ts,
        });
        break;
      }
      default:
        break;
    }
  }, []);

  const sendTurn = useCallback((message: string): void => {
    const text = message.trim();
    if (text.length === 0) {
      return;
    }
    const runKey = selectedRunIdRef.current ?? DRAFT_RUN_KEY;
    const currentRun = stateRef.current.byRun[runKey] ?? emptyRunWorkbench();
    if (currentRun.sending || currentRun.activeTurnId !== null) {
      return;
    }
    const sessionId = currentRun.sessionId;
    const threadId = currentRun.threadId;
    const payload: WorkbenchTurnRequest = {
      message: text,
      run_id: selectedRunIdRef.current,
      session_id: sessionId,
      thread_id: threadId,
      resume: threadId !== null && threadId.length > 0,
      permission_mode: permissionModeRef.current,
      agent_id: null,
    };
    dispatch({ type: "user_message", runKey, text, ts: new Date().toISOString() });
    submitWorkbenchTurn(payload)
      .then((response) => {
        dispatch({
          type: "turn_submitted",
          runKey,
          runId: response.run_id,
          turnId: response.turn_id,
          sessionId: response.session_id,
        });
        if (selectedRunIdRef.current !== response.run_id) {
          onSelectRunRef.current(response.run_id);
        }
        onRunsChangedRef.current();
      })
      .catch((error: unknown) => {
        dispatch({
          type: "turn_submit_failed",
          runKey,
          message: errorMessage(error),
          ts: new Date().toISOString(),
        });
      });
  }, []);

  const decideApproval = useCallback(
    (approvalId: string, decision: ApprovalDecision): void => {
      const runKey = selectedRunIdRef.current ?? DRAFT_RUN_KEY;
      dispatch({ type: "approval_resolving", runId: runKey, approvalId });
      resolveApproval(approvalId, decision)
        .then(() => {
          dispatch({ type: "approval_resolved", runId: runKey, approvalId, decision });
        })
        .catch((error: unknown) => {
          dispatch({
            type: "approval_resolve_failed",
            runId: runKey,
            approvalId,
            message: errorMessage(error),
          });
        });
    },
    [],
  );

  const cancelTurn = useCallback((): void => {
    const runKey = selectedRunIdRef.current ?? DRAFT_RUN_KEY;
    const turnId = stateRef.current.byRun[runKey]?.activeTurnId ?? null;
    if (turnId === null) {
      return;
    }
    cancelWorkbenchTurn(turnId)
      .then(() => {
        dispatch({
          type: "turn_cancelled",
          runId: runKey,
          turnId,
          ts: new Date().toISOString(),
        });
        onRunsChangedRef.current();
      })
      .catch((error: unknown) => {
        dispatch({
          type: "cancel_failed",
          runId: runKey,
          turnId,
          message: errorMessage(error),
          ts: new Date().toISOString(),
        });
      });
  }, []);

  const hydrateSession = useCallback((runId: string, sessionId: string | null): void => {
    if (sessionId !== null && sessionId.length > 0) {
      dispatch({ type: "hydrate_session", runId, sessionId });
    }
  }, []);

  const removeRun = useCallback((runId: string): void => {
    dispatch({ type: "remove_run", runId });
  }, []);

  return {
    state,
    handleEvent,
    sendTurn,
    decideApproval,
    cancelTurn,
    hydrateSession,
    removeRun,
  };
}
