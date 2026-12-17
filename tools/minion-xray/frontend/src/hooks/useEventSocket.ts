import { useEffect, useRef, useState } from "react";
import type { WSEvent } from "../types/api";
import { WSClient, type WSConnectionStatus } from "../lib/wsClient";

/** Keeps a single auto-reconnecting WebSocket alive and forwards typed events. */
export function useEventSocket(onEvent: (event: WSEvent) => void): WSConnectionStatus {
  const [status, setStatus] = useState<WSConnectionStatus>("disconnected");
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;

  useEffect(() => {
    const client = new WSClient({
      onEvent: (event) => handlerRef.current(event),
      onStatus: (nextStatus) => setStatus(nextStatus),
    });
    client.connect();
    return () => client.close();
  }, []);

  return status;
}
