# Design: Delegation Ledger

## The job

One user: a maintainer or small team lead who hands work to an agent and
later has to answer "who decided this, with what model, using which
tools, and can I check it again?" The one core flow: paste a task, run
the agent, read the brief, approve or reject it, and file a receipt in
a hash-chained ledger that can be verified and replayed.

## Direction

Style family: ledger paper and dispatch desk. The product is a record
book, so it looks like one: ruled lines, a receipt with a perforated
edge, a verdict stamp, hash values set in mono like ledger entries.
Boldness is spent in one place, the stamped receipt. Everything else
is flat paper and hairlines.

Reference anchors taken and refused:
- Linear issue view: taken, dense rows and keyboard-first feel.
  Refused, its dark slate shell, which would make this look like any
  other agent dashboard.
- GitHub Actions run page: taken, the run log with timed steps.
  Refused, the tab chrome and status pills.
- Paper receipt and carbon copy forms: taken, perforation, stamp,
  ruled entry lines. Refused, fake paper texture and torn edges.

## Colour, each with a job

- Paper `#f6f7f4`: page ground.
- Ink `#1d2530`: primary text.
- Ledger green `#175c3a`: filed and verified states, primary action.
- Stamp red `#b42318`: reject verdict and errors only.
- Brass `#8a6d1f`: pending and waiting states only.
- Rule `#cfd4c8`: hairlines and ruled lines.
- Wash `#e9ece2`: inset panels (task desk, log well).

No gradients. Status is icon plus word, never colour alone.

## Type

- Display: Georgia, "Liberation Serif", serif. Receipt title and
  section heads, 28px and 20px against 15px body.
- Body: "Liberation Sans", Helvetica, Arial, sans-serif, 15px/1.5.
- Mono: "Liberation Mono", ui-monospace, monospace. Hashes, session
  ids, run log, ledger numbers. Mono is data here, not chrome.

## Layout

Desktop: two columns on a ruled grid. Left, the task desk (task text,
provider route, approval mode, run button, live run log). Right, the
receipt for the current run, sticky. Below, full width, the ledger
table with search and verdict filter. Mobile: one column, receipt
below the desk, ledger rows become stacked entries, run button sticks
to the bottom of the desk card.

Signature detail: every receipt carries the previous receipt hash,
so the ledger is a visible chain. The verdict stamp sits rotated
-4 degrees on the receipt corner, text only, double hairline border.

## States

Empty ledger teaches the first run with a sample task button. Running
shows timed log lines as tools fire. Provider failure shows the SDK
error code and the route that failed, with a retry and a route switch.
Typed-output fallback is labelled on the receipt, never hidden.
Approval is a real gate: nothing is filed until Approve is pressed,
and Reject files a rejected receipt so the decision is still on
record. Focus rings are 2px ledger green offset. Reduced motion
disables the stamp settle animation. 320px width has no horizontal
scroll; hashes wrap.
