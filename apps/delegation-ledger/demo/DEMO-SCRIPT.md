# Demo Video Script, 1 to 5 minutes

Target length about 2 minutes 30 seconds. Record the web desk at
1440x900. The local model run takes two to three minutes in real
time, so record the full run and speed the waiting stretch to 8x with
an on-screen note "run sped up, log timings are real". Never cut the
tool call or the filing moment.

## Shot list with narration

1. Desk, empty ledger (0:00-0:20)
   "This is Delegation Ledger, built on the OpenMinion 0.1 Python SDK
   for Cortensor Hackathon 5. Agents can run a task. The hard part is
   proving later who decided what, with which model, using which
   tools. So the receipt is the product."

2. Sample task, route picker (0:20-0:40)
   Click "Use the sample task". Open the route dropdown.
   "One operations ticket. The route is a local Ollama model, no key
   needed. Cortensor Portal and Router routes are wired here too,
   they wait for an API key."

3. Run, live log (0:40-1:20, sped up)
   Click "Delegate this task". Let the log show phase A, the
   search_ledger tool call, phase B.
   "Phase A gathers evidence. The agent must search the ledger and
   extract signals before it writes anything. That tool call you just
   saw is forced, and getting forced tools to actually fire was our
   biggest SDK finding. It is written up in the building blocks note."

4. Receipt, approve (1:20-1:50)
   Read verdict, priority, summary. Point at model, session, run,
   tool list.
   "The brief lands as a draft receipt. Nothing is filed until a
   human decides." Click "Approve and file". Stamp lands, hashes show.
   "Now it is hashed and chained to the previous receipt. Edit an old
   entry and verification breaks."

5. Ledger, duplicate detection (1:50-2:20)
   Run the follow-up task about the same WH-502 error, or show the
   already-filed second receipt and its tool result finding the first.
   "A second ticket about the same error searches the ledger and finds
   the first receipt. That is the memory loop working."

6. Verify and close (2:20-2:40)
   Show "Chain verified" in the ledger header, export a receipt.
   "Verify recomputes the whole chain. Any receipt replays on any
   route. The repo has setup, tests, and our building blocks findings,
   including what broke. Thanks for building OpenMinion in the open."

## Recording notes

- Start from a ledger holding the two sample receipts so shot 5 can
  show the filed pair without a second full wait, and say so.
- Keep the browser zoom at 100 percent, hide bookmarks bar.
- Captions on. The narration above is the caption text.
- Export 1080p MP4, upload unlisted, paste the link into the
  submission pack fields.
