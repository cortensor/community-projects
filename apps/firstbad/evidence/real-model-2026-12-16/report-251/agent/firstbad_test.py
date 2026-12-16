import os, socket
home = os.path.join(os.getcwd(), "_home")
os.makedirs(home, exist_ok=True)
for k in ("HOME", "USERPROFILE"):
    os.environ[k] = home
os.environ["OPENAI_API_KEY"] = "sk-test"

# Simulate an unreachable provider: connections to non-loopback hosts are refused.
_real_connect = socket.socket.connect
_real_gai = socket.getaddrinfo
def _gai(host, port, *a, **k):
    if host in ("localhost", "127.0.0.1", "::1", None, ""):
        return _real_gai(host, port, *a, **k)
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("203.0.113.1", port or 443))]
def _connect(self, addr, *a, **k):
    if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
        raise ConnectionRefusedError(111, "Connection refused")
    return _real_connect(self, addr, *a, **k)
socket.getaddrinfo = _gai
socket.socket.connect = _connect

from openminion import Agent

try:
    r = Agent(instructions="You are a test agent.").run("hi", timeout_seconds=40)
except Exception as e:
    if "provider" in (type(e).__name__ + str(e)).lower():
        raise SystemExit(0)  # typed provider error raised: correct behaviour
    raise

text = str(getattr(r, "text", ""))
state = getattr(r, "run_state", None)
print(state, repr(text))
assert not (state == "completed" and "provider failed" in text.lower()), (
    "provider connection failure returned as run_state=completed with error message as answer: " + text[:150]
)
