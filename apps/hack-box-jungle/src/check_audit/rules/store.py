"""The only door to the internet for the containers that install: a list of places, and nothing else."""

import select
import socket
import threading

IDLE_SECONDS = 300

ALLOWED = {
    "registry.npmjs.org", "pypi.org", "files.pythonhosted.org",  # packages
    "api.osv.dev", "osv-vulnerabilities.storage.googleapis.com",  # known holes
    "api.deps.dev",  # what each library brings along
}


def relay(a, b):
    """Pass bytes both ways. Only when both sides are quiet for a while is it over: a long download
    says nothing in one direction, and that is fine."""

    other = {a: b, b: a}
    while True:
        ready, _, _ = select.select([a, b], [], [], IDLE_SECONDS)
        if not ready:
            return
        for side in ready:
            data = side.recv(65536)
            if not data:
                return
            other[side].sendall(data)


def serve(client):
    with client:
        client.settimeout(60)
        head = b""
        try:
            while b"\r\n\r\n" not in head and len(head) < 8192:
                data = client.recv(4096)
                if not data:
                    return
                head += data
            method, target, *_ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
            host, _, port = target.rpartition(":")
            if method != "CONNECT" or host.lower() not in ALLOWED or port != "443":
                client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                return
            with socket.create_connection((host, 443), 20) as far:
                far.settimeout(60)  # for sending; waiting is up to relay()
                client.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                relay(client, far)
        except (OSError, ValueError):
            pass


door = socket.create_server(("0.0.0.0", 3128), backlog=128)
while True:
    threading.Thread(target=serve, args=(door.accept()[0],), daemon=True).start()
