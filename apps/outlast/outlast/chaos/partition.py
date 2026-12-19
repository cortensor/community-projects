"""A TCP proxy that can cut the link between sender and worker.

    pass   forward bytes both ways
    drop   close every connection at once and refuse new ones (a dead link)
    stall  accept connections and carry nothing (a link that hangs)
    mute   carry requests to the worker and lose every reply (the request was acted on,
           the sender never hears)
"""

from __future__ import annotations

import socket
import threading


class Partition:
    def __init__(self, target_host: str, target_port: int, port: int = 0) -> None:
        self.target = (target_host, target_port)
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", port))
        self._listener.listen(64)
        self.port = self._listener.getsockname()[1]
        self.mode = "pass"
        self.forwarded_upstream = 0  # bytes carried towards the target
        self._lock = threading.Lock()
        self._live: set[socket.socket] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._accept, name="partition", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        try:
            self._listener.close()
        except OSError:
            pass
        self._close_all()

    def drop(self) -> None:
        self.mode = "drop"
        self._close_all()

    def stall(self) -> None:
        self.mode = "stall"

    def mute(self) -> None:
        self.mode = "mute"

    def heal(self) -> None:
        self.mode = "pass"
        self._close_all()  # connections held open while stalled are of no use to anyone

    def _close_all(self) -> None:
        with self._lock:
            live, self._live = self._live, set()
        for sock in live:
            try:
                sock.close()
            except OSError:
                pass

    def _track(self, sock: socket.socket) -> None:
        with self._lock:
            self._live.add(sock)

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._listener.accept()
            except OSError:
                return
            if self.mode == "drop":
                client.close()
                continue
            self._track(client)
            if self.mode == "stall":
                continue  # held open, carrying nothing, until heal() or stop()
            try:
                upstream = socket.create_connection(self.target, timeout=5)
            except OSError:
                client.close()
                continue
            self._track(upstream)
            for source, sink, towards_target in ((client, upstream, True), (upstream, client, False)):
                threading.Thread(
                    target=self._pump, args=(source, sink, towards_target), daemon=True
                ).start()

    def _held(self, towards_target: bool) -> bool:
        return self.mode == "stall" or (self.mode == "mute" and not towards_target)

    def _pump(self, source: socket.socket, sink: socket.socket, towards_target: bool) -> None:
        try:
            while True:
                data = source.recv(65536)
                if not data:
                    break
                while self._held(towards_target) and not self._stop.is_set():
                    self._stop.wait(0.05)
                if self.mode == "drop":
                    break
                sink.sendall(data)
                if towards_target:
                    self.forwarded_upstream += len(data)
        except OSError:
            pass
        finally:
            for sock in (source, sink):
                try:
                    sock.close()
                except OSError:
                    pass
