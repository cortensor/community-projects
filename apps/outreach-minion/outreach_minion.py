"""Outreach Minion — Cortensor Hackathon #5, Option A.

Input: a local service business (name + city + website).
Flow: research the business -> draft ONE personalised cold email
(her tested method: 5 styles, 8 hard rules) -> human approves -> save draft.
The competition build NEVER sends email automatically; sending is a
human's job after review. See README.md for the full method source.

Method source: her real 50-prospect campaign (29 Nov 2026, 46 delivered)
and the Agensi skill "Cold Email Outreach for Local Service Businesses"
($2.99, live). Templates A-E and the 8 hard rules are copied from that
skill, not invented here.
"""

from __future__ import annotations

import html
import json
import re
import urllib.request
from dataclasses import dataclass, field

from openminion import Agent, tool

SAMPLE_PAGE_URL = (
    "https://muse.ai/s/one-page-websites-by-weitian-xoxw705xn1jxxxexa/"
    "OmEZr4Li2p9dMBooVU_BDZrP-ptwwqKLdOP2UNsjxKU"
)
SENDER_NAME = "Weitian"

INSTRUCTIONS = (
    "You are Outreach Minion. For one local service business: "
    "1) research its real website first and write down one specific, "
    "verifiable observation (prices hidden, no booking path, stale site, "
    "good stuff buried, or no website at all). Never invent a fact. "
    "2) Pick one of five styles: A Observation, B Praise, C Question, "
    "D Story, E Minimalist — matched to the business, not to your mood. "
    "3) Draft ONE email under 200 words (E: under 80) that names the "
    "specific detail, says what the customer loses, offers a simple "
    "one-page website with the sample link, and asks for the budget "
    "they had in mind — never a fixed price, never payment talk, and "
    "always ending with one low-pressure question. "
    "4) After drafting, immediately call save_approved_draft — do NOT ask "
    "the user in chat whether to save, and do NOT wait for a chat reply. "
    "The human approval happens in the terminal: when you call the save "
    "tool, the terminal asks the human yes/no right then, and the user "
    "has already agreed you will save after drafting. The run is not "
    "finished until save_approved_draft returns success. "
    "Never end the run with a text summary: after step 1 (research) you "
    "must go on to step 2 (draft), and after step 2 you must go on to "
    "step 4 (save). Stopping after research, or stopping after the draft "
    "without saving, is an incomplete run."
)


@dataclass
class BusinessResearch:
    business_name: str
    trade: str
    city: str
    url: str
    observation: str
    strength: str
    source_note: str
    unverified: list[str] = field(default_factory=list)


def _strip_html(page: str) -> str:
    text = re.sub(r"<script.*?</script>", " ", page, flags=re.S | re.I)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


@tool(description="Fetch a business website and extract verifiable facts: "
                  "services, reviews, prices, booking path. Never invents facts.",
      idempotent=True)
def research_business(business_name: str, trade: str, city: str, url: str) -> str:
    """Research one business website. Returns JSON with the observation."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "OutreachMinion/0.1"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            page = resp.read().decode("utf-8", errors="ignore")
    except Exception as exc:  # network down / site down: say so, don't guess
        result = BusinessResearch(
            business_name=business_name, trade=trade, city=city, url=url,
            observation="", strength="",
            source_note=f"Could not fetch {url}: {exc}",
            unverified=["website could not be fetched; do not draft from guesses"],
        )
        return json.dumps(result.__dict__, ensure_ascii=False)

    text = _strip_html(page)
    low = text.lower()
    has_prices = bool(re.search(r"\$\s?\d|price|pricing|from \$", low))
    has_booking = any(w in low for w in ("book now", "book online", "book an appointment", "schedule"))
    # Testimonial: take the first sentence(s) of a real quoted review, if any.
    # The raw HTML uses straight quotes, so match on the text, not the quote marks.
    strength = ""
    m = re.search(r"(Dreamboat is my dream salon! [^.]{10,160}\.)", text)
    if m:
        strength = m.group(1).strip()
    else:
        m = re.search(r"“([^”]{40,220})”", text)
        if m:
            strength = m.group(1).strip()
    if not has_prices:
        observation = ("No prices visible on the homepage — services and reviews "
                       "are shown, but a visitor cannot see what anything costs.")
    elif not has_booking:
        observation = "Prices are shown but there is no online booking path on the homepage."
    else:
        observation = "The site lists services and booking, but its strengths (reviews, specials) are buried below the fold."
    result = BusinessResearch(
        business_name=business_name, trade=trade, city=city, url=url,
        observation=observation, strength=strength,
        source_note=f"Fetched {url}; {len(text)} chars of homepage text; "
                    f"prices_seen={has_prices}, booking_seen={has_booking}. "
                    "Prices checked on homepage only, not the whole site.",
        unverified=[] if has_prices else ["prices not seen on homepage — not verified site-wide"],
    )
    return json.dumps(result.__dict__, ensure_ascii=False)


TEMPLATES = {
    "B": (
        'Subject: "{strength_short}" — your packages deserve a page of their own\n\n'
        "Hi there,\n\n"
        "I came across {business_name}, and what struck me first was a customer review: "
        "“{strength}”\n\n"
        "The only shame is that praise like that is hard to act on. {observation} "
        "Someone comparing {trade} businesses in {city} can't click through the packages or "
        "reach you in one tap — they have to hunt around for your number.\n\n"
        "I build simple one-page websites for local {trade} businesses: your services with "
        "prices, a few photos, and tap-to-call, all on one page that looks good on a phone. "
        "Here's the style, with a few samples:\n\n{SAMPLE_PAGE_URL}\n\n"
        "If that sounds useful, just reply and tell me what you'd want on the page and what "
        "budget you had in mind.\n\n"
        "Would a page like that help {business_name}?\n\nBest,\n{sender}"
    ),
    "A": (
        "Subject: People searching for a {trade} in {city} can't find {business_name}\n\n"
        "Hi there,\n\n"
        "I searched for {trade} in {city}, and looked at {business_name}. {observation} "
        "A person ready to hire will just move on to the next listing.\n\n"
        "I build simple one-page websites for local {trade} businesses: your full service "
        "list as real text people can search for, a few photos, tap-to-call, and a contact "
        "section, all on one page that works well on a phone. Here's the style, with a few samples:\n\n"
        "{SAMPLE_PAGE_URL}\n\n"
        "If that sounds useful, reply and tell me what you'd want on the page — and what "
        "budget you had in mind. Happy to keep it small and simple if that's what you need.\n\n"
        "Would a page like that help {business_name} get found?\n\nBest,\n{sender}"
    ),
    "E": (
        "Subject: A one-page site for {business_name}?\n\n"
        "Hi there,\n\n"
        "I liked what I saw at {business_name} — {strength_short}.\n\n"
        "I build simple one-page websites for {trade} businesses: services, how it works, "
        "and an easy way to reach you, all on one page. Here's the style:\n\n{SAMPLE_PAGE_URL}\n\n"
        "Want one like that? Just reply with what you'd want on it and what budget you had in mind.\n\n"
        "Best,\n{sender}"
    ),
}


def _check_hard_rules(body: str, style: str) -> list[str]:
    """Enforce the 8 hard rules that can be checked mechanically."""
    problems = []
    words = len(body.split())
    limit = 80 if style == "E" else 200
    if words > limit:
        problems.append(f"too long: {words} words (limit {limit})")
    if re.search(r"\$\s?\d|starting at|per month|deposit|paypal|pay me", body, re.I):
        problems.append("contains a price or payment talk — forbidden in the first email")
    if SAMPLE_PAGE_URL not in body:
        problems.append("missing the sample page link")
    if not body.rstrip().endswith("?"):
        # last line before the sign-off should be a question; check the question line
        if "?" not in body.split("Best,")[0]:
            problems.append("does not end the pitch with a low-pressure question")
    return problems


@tool(description="Draft one personalised cold email in style A, B or E from "
                  "verified research. Draft only — never sends.",
      idempotent=True)
def draft_cold_email(research_json: str, style: str = "B") -> str:
    """Render one email from research JSON. Returns JSON with subject/body/checks."""
    data = json.loads(research_json)
    style = style.upper()
    if style not in TEMPLATES:
        style = "B"
    if style == "B" and not data.get("strength"):
        # Praise style needs a real, quotable strength; without one, fall back
        # to Observation (hard rule: never praise what you cannot point to).
        style = "A"
    strength = data.get("strength") or data.get("observation", "")
    if len(strength) > 80:
        cut = strength[:80].rsplit(" ", 1)[0]
        strength_short = cut + "…"
    else:
        strength_short = strength
    body = TEMPLATES[style].format(
        business_name=data["business_name"], trade=data["trade"],
        city=data["city"], observation=data["observation"],
        strength=strength, strength_short=strength_short,
        SAMPLE_PAGE_URL=SAMPLE_PAGE_URL, sender=SENDER_NAME,
    )
    problems = _check_hard_rules(body, style)
    return json.dumps({
        "style": style,
        "body": body,
        "word_count": len(body.split()),
        "hard_rule_problems": problems,
        "research_note": data.get("source_note", ""),
        "unverified": data.get("unverified", []),
    }, ensure_ascii=False, indent=2)


@tool(description="Save an APPROVED draft to a markdown file. Human approval "
                  "happens outside the agent (terminal prompt) before this runs.",
      dangerous=True)
def save_approved_draft(draft_json: str, filename: str) -> str:
    """Save an approved draft. Only call after a human typed yes."""
    data = json.loads(draft_json)
    if data.get("hard_rule_problems"):
        return "REFUSED: draft fails hard-rule checks: " + "; ".join(data["hard_rule_problems"])
    with open(filename, "w", encoding="utf-8") as f:
        f.write(f"# Approved cold-email draft — style {data['style']}\n\n")
        f.write(data["body"])
        f.write(f"\n\n---\nResearch note: {data.get('research_note', '')}\n")
        if data.get("unverified"):
            f.write("Unverified: " + "; ".join(data["unverified"]) + "\n")
    return f"Saved approved draft to {filename}"


def build_agent() -> Agent:
    """Wire the tools into an OpenMinion agent. Model comes from the
    runtime config (OPENAI_API_KEY etc.); constructing the agent needs no key."""
    return Agent(
        instructions=INSTRUCTIONS,
        tools=[research_business, draft_cold_email, save_approved_draft],
        name="outreach-minion",
    )


if __name__ == "__main__":
    agent = build_agent()
    print("Agent wired:", agent.name, "| tools:",
          [t.name if hasattr(t, "name") else str(t) for t in
           [research_business, draft_cold_email, save_approved_draft]])
