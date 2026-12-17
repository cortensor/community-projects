import type { WSEvent } from "../types/api";
import { parseWSEvent } from "./eventGuards";

export type WSConnectionStatus = "connected" | "reconnecting" | "disconnected";

export interface WSClientOptions {
  url?: string;
  onEvent: (event: WSEvent) => void;
  onStatus?: (status: WSConnectionStatus) => void;
}

const BASE_RETRY_MS = 800;
const MAX_RETRY_MS = 15000;
const MAX_ATTEMPT_EXPONENT = 5;

export function buildEventsUrl(): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/ws/events`;
}

export class WSClient {
  private readonly url: string;
  private readonly onEvent: (event: WSEvent) => void;
  private readonly onStatus?: (status: WSConnectionStatus) => void;
  private socket: WebSocket | null = null;
  private retryTimer: number | null = null;
  private attempt = 0;
  private manuallyClosed = false;
  private status: WSConnectionStatus = "disconnected";

  constructor(options: WSClientOptions) {
    this.url = options.url ?? buildEventsUrl();
    this.onEvent = options.onEvent;
    this.onStatus = options.onStatus;
  }

  connect(): void {
    if (this.socket && this.socket.readyState === WebSocket.OPEN) {
      return;
    }
    if (this.socket && this.socket.readyState === WebSocket.CONNECTING && !this.manuallyClosed) {
      return;
    }
    this.manuallyClosed = false;
    this.clearRetryTimer();
    this.setStatus("reconnecting");

    let socket: WebSocket;
    try {
      socket = new WebSocket(this.url);
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.socket = socket;

    socket.onopen = () => {
      if (this.socket !== socket) {
        return;
      }
      this.attempt = 0;
      this.setStatus("connected");
    };

    socket.onmessage = (message: MessageEvent<unknown>) => {
      if (this.socket !== socket || typeof message.data !== "string") {
        return;
      }
      let raw: unknown;
      try {
        raw = JSON.parse(message.data) as unknown;
      } catch {
        return;
      }
      const event = parseWSEvent(raw);
      if (event) {
        this.onEvent(event);
      }
    };

    socket.onerror = () => {
      // The close handler drives reconnect scheduling.
    };

    socket.onclose = () => {
      if (this.socket !== socket) {
        return;
      }
      this.socket = null;
      if (this.manuallyClosed) {
        this.setStatus("disconnected");
        return;
      }
      this.scheduleReconnect();
    };
  }

  close(): void {
    this.manuallyClosed = true;
    this.clearRetryTimer();
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onclose = null;
      socket.onerror = null;
      try {
        socket.close();
      } catch {
        // Ignore closing errors.
      }
    }
    this.attempt = 0;
    this.setStatus("disconnected");
  }

  getStatus(): WSConnectionStatus {
    return this.status;
  }

  private scheduleReconnect(): void {
    if (this.manuallyClosed) {
      return;
    }
    this.setStatus("reconnecting");
    const exponent = Math.min(this.attempt, MAX_ATTEMPT_EXPONENT);
    const backoff = Math.min(MAX_RETRY_MS, BASE_RETRY_MS * 2 ** exponent);
    const delay = backoff + Math.floor(Math.random() * 300);
    this.attempt += 1;
    this.clearRetryTimer();
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, delay);
  }

  private clearRetryTimer(): void {
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
  }

  private setStatus(status: WSConnectionStatus): void {
    if (this.status === status) {
      return;
    }
    this.status = status;
    this.onStatus?.(status);
  }
}
