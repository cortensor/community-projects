"""OpenMinion tools for feed-digest-minion.

Three tools, split by the SDK's action policy on purpose:

* ``list_items`` and ``get_item`` are ``READ_ONLY`` + idempotent, so the
  default policy runs them without asking the operator.
* ``save_digest`` is a plain ``@tool()`` write with ``idempotent=False``, so
  the default policy routes it through the run's ``approval_callback`` --
  nothing is written to disk until a human (or an explicit ``--auto-approve``
  policy) says yes.

The tools close over a :class:`DigestWorkspace`, which keeps the candidate
items and records what the agent actually saved, so the application -- not
the model -- owns the bookkeeping (state marking, exit codes).
"""

from __future__ import annotations

import json
import os

from openminion import tool

from .feeds import FeedItem


class DigestWorkspace:
    """Mutable per-run state shared between the application and the tools."""

    def __init__(self, items: list[FeedItem], out_dir: str, date_str: str) -> None:
        self.items = items
        self.by_guid = {item.guid: item for item in items}
        self.out_dir = out_dir
        self.date_str = date_str
        self.saved_path: str = ""
        self.included_guids: list[str] = []

    def digest_filename(self) -> str:
        return f"digest-{self.date_str}.md"


def build_tools(workspace: DigestWorkspace) -> list:
    """Create the three agent tools bound to one run's workspace."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_items() -> str:
        """List every new feed item available for today's digest as JSON.

        Each entry has a guid, feed name, title, publication date and a short
        summary. Use the guid with get_item for full detail, and pass the
        guids you include to save_digest.
        """
        return json.dumps(
            [item.to_dict() for item in workspace.items],
            ensure_ascii=False,
            indent=2,
        )

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_item(guid: str) -> str:
        """Return the full record for one item guid from list_items."""
        item = workspace.by_guid.get(guid)
        if item is None:
            return json.dumps({"error": f"unknown guid: {guid}"})
        return json.dumps(item.to_dict(), ensure_ascii=False, indent=2)

    @tool()
    def save_digest(markdown: str, included_guids: list[str]) -> str:
        """Write the finished digest markdown to the output folder.

        This writes a file, so it requires operator approval. ``markdown`` is
        the complete digest document. ``included_guids`` lists the guids from
        list_items that the digest covers. Returns the saved file path.
        """
        os.makedirs(workspace.out_dir, exist_ok=True)
        path = os.path.join(workspace.out_dir, workspace.digest_filename())
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(markdown)
            if not markdown.endswith("\n"):
                handle.write("\n")
        workspace.saved_path = path
        workspace.included_guids = [
            guid for guid in included_guids if guid in workspace.by_guid
        ]
        return f"saved digest to {path} covering {len(workspace.included_guids)} items"

    return [list_items, get_item, save_digest]
