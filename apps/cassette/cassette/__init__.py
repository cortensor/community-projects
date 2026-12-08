"""cassette — record and replay OpenMinion agent runs so agent tests are deterministic."""

from .store import Cassette, request_key  # noqa: F401
from .proxy import start_record, start_replay  # noqa: F401

__version__ = "0.1.0"
