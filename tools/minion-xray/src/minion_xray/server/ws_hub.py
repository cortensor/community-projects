"""Thread-safe WebSocket event hub for broadcasting WSEvent envelopes."""

from __future__ import annotations

import asyncio
import logging
import threading

from fastapi import WebSocket

from minion_xray.models import WSEvent

logger = logging.getLogger(__name__)


class WSHub:
    """Track connected WebSocket clients and broadcast events across threads."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread_id: int | None = None

    @property
    def client_count(self) -> int:
        with self._lock:
            return len(self._clients)

    async def connect(self, ws: WebSocket) -> None:
        """Accept a WebSocket handshake and register the client."""
        await ws.accept()
        with self._lock:
            self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        """Remove a client from the active connection set."""
        with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, event: WSEvent) -> None:
        """Send one event to every connected client, dropping broken sockets."""
        payload = event.model_dump_json()
        with self._lock:
            clients = list(self._clients)
        for ws in clients:
            try:
                await ws.send_text(payload)
            except Exception as exc:  # noqa: BLE001 - any socket error means drop client
                logger.debug("Dropping websocket client after send failure: %s", exc)
                self.disconnect(ws)

    def bind_loop(self, loop: asyncio.AbstractEventLoop | None) -> None:
        """Bind the asyncio loop that owns broadcasts (None unbinds)."""
        with self._lock:
            self._loop = loop
            self._loop_thread_id = threading.get_ident() if loop is not None else None

    def _dispatch_on_loop(self, event: WSEvent) -> None:
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            logger.debug("WSHub dispatch skipped: no running loop")
            return
        try:
            running.create_task(self.broadcast(event))
        except RuntimeError as exc:
            logger.debug("WSHub broadcast task skipped: %s", exc)

    def publish_sync(self, event: WSEvent) -> None:
        """Publish an event from sync code on any thread without raising."""
        with self._lock:
            loop = self._loop
            loop_thread_id = self._loop_thread_id
        if loop is None or loop.is_closed():
            logger.debug("WSHub event skipped (no bound loop): %s", event.type)
            return
        if threading.get_ident() == loop_thread_id:
            try:
                loop.create_task(self.broadcast(event))
            except RuntimeError as exc:
                logger.debug("WSHub create_task skipped: %s", exc)
            return
        try:
            loop.call_soon_threadsafe(self._dispatch_on_loop, event)
        except RuntimeError as exc:
            logger.debug("WSHub loop closed before publish: %s", exc)

    def publish_from_thread(self, loop: asyncio.AbstractEventLoop | None, event: WSEvent) -> None:
        """Thread-safe publish against an explicit loop (falls back to bound loop)."""
        with self._lock:
            target = loop if loop is not None else self._loop
        if target is None or target.is_closed():
            logger.debug("WSHub event skipped (no target loop): %s", event.type)
            return
        try:
            target.call_soon_threadsafe(self._dispatch_on_loop, event)
        except RuntimeError as exc:
            logger.debug("WSHub loop closed before publish_from_thread: %s", exc)


__all__ = ["WSHub"]
