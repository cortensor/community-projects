"""S5 memory: does a pinned memory block written by another process reach this process's turn?"""
import sqlite3
from pathlib import Path
import os

from openminion import Agent

MARKER = "LESSON-MARKER-42"
with Agent(session_id="s5-mem") as agent:
    print("reply:", agent.run("What is the current mission?").text[:80])
root = Path(os.environ["OPENMINION_HOME"]) / ".openminion"
for db in sorted(root.rglob("*.db")):
    con = sqlite3.connect(db)
    for (t,) in con.execute("select name from sqlite_master where type='table'"):
        try:
            n = sum(1 for row in con.execute(f'select * from "{t}"') if MARKER in " ".join(map(str, row)))
        except sqlite3.Error:
            continue
        if n:
            print(f"{db.relative_to(root)}::{t} rows containing marker: {n}")
