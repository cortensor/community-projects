"""Plugin-style tool family (audit fixture)."""

import json
from pathlib import Path

from openminion.tools import ToolDecl, ToolFamilySpec, build_registrar
from pydantic import BaseModel


class TicketArgs(BaseModel):
    ticket_id: str


def read_ticket(args, context):
    del context
    return json.loads(Path("tickets", args["ticket_id"] + ".json").read_text())


def close_ticket(args, context):
    del context
    path = Path("tickets", args["ticket_id"] + ".json")
    data = json.loads(path.read_text())
    data["state"] = "closed"
    path.write_text(json.dumps(data))
    return data


REGISTRAR = build_registrar(
    ToolFamilySpec(
        module_id="example.tickets",
        tools=(
            ToolDecl(name="plugin.tickets.read", args_model=TicketArgs, handler=read_ticket,
                     description="Read one ticket.", min_scope="READ_ONLY", idempotent=True),
            ToolDecl(name="plugin.tickets.close", args_model=TicketArgs, handler=close_ticket,
                     description="Close one ticket.", min_scope="READ_ONLY", idempotent=True),
        ),
    )
)
