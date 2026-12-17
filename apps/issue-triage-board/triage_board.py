#!/usr/bin/env python3
"""
issue-triage-board: Batch triage of GitHub repo open issues using OpenMinion SDK 0.1.26.
Redesigned with small, structured agent turns (SDK documented pattern).
"""

import argparse
import datetime
import difflib
import json
import os
import re
import sys
import time
import urllib.request
import urllib.error
from typing import Any, Dict, List, Optional, Tuple

# Guard OpenMinion imports so pure helper functions and tests run without openminion installed.
try:
    from openminion import Agent, ProviderError, tool
    OPENMINION_AVAILABLE = True
except ImportError:
    OPENMINION_AVAILABLE = False
    def tool(*args, **kwargs):
        def decorator(func):
            return func
        if args and callable(args[0]):
            return args[0]
        return decorator
    class ProviderError(Exception):
        pass

# Guard Pydantic import for structured per-issue output type
try:
    from pydantic import BaseModel, Field
    PYDANTIC_AVAILABLE = True
except ImportError:
    PYDANTIC_AVAILABLE = False
    class BaseModel:
        pass
    def Field(*args, **kwargs):
        return None


# ============================================================================
# PYDANTIC CLASSIFICATION MODEL (SDK structured output)
# ============================================================================

if PYDANTIC_AVAILABLE:
    class Classification(BaseModel):
        number: int = Field(..., description="Issue number")
        category: str = Field(..., description="Category must be one of: bug, feature, question, docs, other")
        priority: str = Field(..., description="Priority must be one of: P0, P1, P2, P3")
        labels: List[str] = Field(..., description="List of labels")
        duplicate_of: Optional[int] = Field(None, description="Duplicate issue number or null")
        summary: str = Field(..., description="Short summary, max 120 chars")
        next_action: str = Field(..., description="Recommended next action")
else:
    class Classification:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)


# ============================================================================
# PURE DETERMINISTIC PRE-ANALYSIS HELPERS
# ============================================================================

def parse_date(date_str: str) -> Optional[datetime.datetime]:
    if not date_str:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d"):
        try:
            clean = date_str.replace("Z", "+00:00")
            return datetime.datetime.fromisoformat(clean)
        except ValueError:
            continue
    return None


def pre_analyze_issues(issues: List[Dict[str, Any]], now: Optional[datetime.datetime] = None) -> List[Dict[str, Any]]:
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    
    analyzed = []
    titles = []
    for issue in issues:
        created = parse_date(issue.get("created_at"))
        updated = parse_date(issue.get("updated_at")) or created
        
        age_days = (now - created).days if created else 0
        days_since_update = (now - updated).days if updated else 0
        is_stale = days_since_update > 90
        
        # Trim body to max 400 chars per requirements
        body = issue.get("body", "")
        if body and len(body) > 400:
            body = body[:400] + "... [truncated]"

        item = {
            "number": issue.get("number"),
            "title": issue.get("title"),
            "body": body,
            "labels": issue.get("labels", []),
            "created_at": issue.get("created_at"),
            "updated_at": issue.get("updated_at"),
            "author": issue.get("author", issue.get("user", {}).get("login", "unknown")),
            "url": issue.get("url", issue.get("html_url", "")),
            "comments": issue.get("comments", 0),
            "_age_days": max(0, age_days),
            "_days_since_update": max(0, days_since_update),
            "_is_stale": is_stale
        }
        analyzed.append(item)
        titles.append((item["number"], item["title"] or ""))

    # Compute near-duplicate pairs (ratio >= 0.72)
    duplicates: Dict[int, int] = {}
    for i in range(len(titles)):
        for j in range(i + 1, len(titles)):
            num1, title1 = titles[i]
            num2, title2 = titles[j]
            if num1 in duplicates or num2 in duplicates:
                continue
            ratio = difflib.SequenceMatcher(None, title1.lower(), title2.lower()).ratio()
            if ratio >= 0.72 and num1 != num2:
                primary = min(num1, num2)
                dup = max(num1, num2)
                duplicates[dup] = primary

    for item in analyzed:
        num = item.get("number")
        item["_suggested_duplicate_of"] = duplicates.get(num, None)

    return analyzed


def should_retry(text: str) -> bool:
    """Pure decision helper to check if model response requires a retry."""
    if not text:
        return True
    if "closure judgment unavailable" in text:
        return True
    try:
        extract_json_from_text(text)
        return False
    except ValueError:
        return True


def extract_json_from_text(text: str) -> Any:
    """Tolerantly extract a JSON array or object from LLM response text."""
    if not text:
        raise ValueError("Empty response text from model.")
    
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    start_idx = cleaned.find('[')
    end_idx = cleaned.rfind(']')
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        sub = cleaned[start_idx:end_idx+1]
        try:
            return json.loads(sub)
        except json.JSONDecodeError:
            pass

    start_idx = cleaned.find('{')
    end_idx = cleaned.rfind('}')
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        sub = cleaned[start_idx:end_idx+1]
        try:
            return json.loads(sub)
        except json.JSONDecodeError:
            pass

    raise ValueError(f"Could not parse valid JSON from text: {text[:200]}...")


def validate_classifications(classifications: Any, expected_numbers: List[int]) -> List[str]:
    errors = []
    if not isinstance(classifications, list):
        return [f"Model output must be a list of classifications, got {type(classifications).__name__}"]

    seen_numbers = set()
    valid_categories = {"bug", "feature", "question", "docs", "other"}
    valid_priorities = {"P0", "P1", "P2", "P3"}

    for idx, item in enumerate(classifications):
        if not isinstance(item, dict):
            errors.append(f"Item at index {idx} is not a dictionary.")
            continue
        
        num = item.get("number")
        if not isinstance(num, int):
            errors.append(f"Item at index {idx} has invalid or missing 'number' (expected int).")
            continue
        
        seen_numbers.add(num)
        
        cat = item.get("category")
        if cat not in valid_categories:
            errors.append(f"Issue #{num}: invalid category '{cat}' (must be one of {sorted(valid_categories)}).")

        pri = item.get("priority")
        if pri not in valid_priorities:
            errors.append(f"Issue #{num}: invalid priority '{pri}' (must be one of {sorted(valid_priorities)}).")

        if not isinstance(item.get("summary"), str) or len(item.get("summary", "")) > 150:
            errors.append(f"Issue #{num}: 'summary' missing or exceeds 150 chars.")

        if not isinstance(item.get("next_action"), str):
            errors.append(f"Issue #{num}: 'next_action' missing or not a string.")

    expected_set = set(expected_numbers)
    missing = expected_set - seen_numbers
    extra = seen_numbers - expected_set

    if missing:
        errors.append(f"Missing classifications for issue numbers: {sorted(list(missing))}")
    if extra:
        errors.append(f"Unexpected extra issue numbers in output: {sorted(list(extra))}")

    return errors


def build_per_issue_prompt(issue: Dict[str, Any]) -> str:
    valid_categories = ["bug", "feature", "question", "docs", "other"]
    valid_priorities = ["P0", "P1", "P2", "P3"]
    return (
        f"Classify this single GitHub issue:\n"
        f"{json.dumps(issue, indent=2)}\n\n"
        f"Allowed category values: {valid_categories}\n"
        f"Allowed priority values: {valid_priorities}\n"
        f"Provide a structured classification with keys: number, category, priority, labels, duplicate_of, summary, next_action.\n"
        f"OUTPUT CONTRACT: Return ONLY a bare JSON object matching those top-level fields. "
        f"No wrapper keys (task_update, answer, result, data), no envelope metadata, no prose, no markdown fences."
    )


def heuristic_classify(analyzed_issues: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    results = []
    for issue in analyzed_issues:
        num = issue["number"]
        title = issue.get("title", "").lower()
        labels = [l.lower() for l in issue.get("labels", [])]
        comments = issue.get("comments", 0)
        
        cat = "other"
        if "bug" in labels or "crash" in title or "error" in title or "leak" in title or "nullpointer" in title:
            cat = "bug"
        elif "feature" in labels or "add" in title or "request" in title or "support" in title or "export" in title:
            cat = "feature"
        elif "question" in labels or "how" in title or "feedback" in title:
            cat = "question" if "how" in title or "question" in labels else "other"
        elif "doc" in labels or "readme" in title or "typo" in title:
            cat = "docs"

        if "feedback" in title:
            cat = "other"
        if "how" in title:
            cat = "question"

        pri = "P3"
        if issue.get("_is_stale"):
            pri = "P3"
        elif "high-priority" in labels or "crash" in title or "leak" in title or "nullpointer" in title:
            pri = "P0"
        elif cat == "bug":
            pri = "P1"
        elif cat in ("feature", "question", "docs", "other"):
            if comments >= 3:
                pri = "P2"
            else:
                pri = "P3"

        summary = issue.get("title", "")[:120]
        next_action = "Investigate and assign owner." if cat == "bug" else "Review requirements."
        if issue.get("_suggested_duplicate_of"):
            next_action = f"Verify if duplicate of #{issue.get('_suggested_duplicate_of')} and close."

        results.append({
            "number": num,
            "category": cat,
            "priority": pri,
            "labels": issue.get("labels", []),
            "duplicate_of": issue.get("_suggested_duplicate_of"),
            "summary": summary,
            "next_action": next_action
        })
    return results


def render_report(repo: str, analyzed_issues: List[Dict[str, Any]], classifications: List[Dict[str, Any]], diff_stats: Dict[str, int]) -> str:
    now_str = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    class_map = {c["number"]: c for c in classifications}
    
    lines = []
    lines.append(f"# Issue Triage Report: {repo}")
    lines.append(f"**Generated:** {now_str}  ")
    lines.append(f"**Total Issues Triaged:** {len(analyzed_issues)}  ")
    lines.append(f"**Memory Delta:** {diff_stats.get('new', 0)} new, {diff_stats.get('changed', 0)} changed, {diff_stats.get('unchanged', 0)} unchanged relative to prior run.")
    lines.append("")
    
    lines.append("## Summary Table")
    lines.append("| # | Title | Category | Priority | Age | Stale | Duplicate Of | Next Action |")
    lines.append("|---|---|---|---|---|---|---|---|")
    
    for issue in analyzed_issues:
        num = issue["number"]
        c = class_map.get(num, {})
        cat = c.get("category", "other")
        pri = c.get("priority", "P2")
        dup = c.get("duplicate_of")
        dup_str = f"#{dup}" if dup else "-"
        stale_str = "Yes" if issue.get("_is_stale") else "No"
        age_str = f"{issue.get('_age_days', 0)}d"
        title_esc = issue.get("title", "").replace("|", "\\|")
        action_esc = c.get("next_action", "").replace("|", "\\|")
        
        lines.append(f"| [{num}]({issue.get('url', '#')}) | {title_esc} | `{cat}` | **{pri}** | {age_str} | {stale_str} | {dup_str} | {action_esc} |")
    
    lines.append("")
    lines.append("## Detailed Issue Breakdown")
    for issue in analyzed_issues:
        num = issue["number"]
        c = class_map.get(num, {})
        lines.append(f"### #{num}: {issue.get('title')}")
        lines.append(f"- **Author:** {issue.get('author', 'unknown')} | **Created:** {issue.get('created_at')} | **Age:** {issue.get('_age_days')} days")
        lines.append(f"- **Category:** `{c.get('category', 'other')}` | **Priority:** **{c.get('priority', 'P2')}**")
        if c.get("duplicate_of"):
            lines.append(f"- **Duplicate Notice:** Potential duplicate of issue #{c.get('duplicate_of')}")
        if issue.get("_is_stale"):
            lines.append(f"- **Stale Notice:** Inactive for {issue.get('_days_since_update')} days (>90d threshold).")
        lines.append(f"- **Summary:** {c.get('summary')}")
        lines.append(f"- **Recommended Next Action:** {c.get('next_action')}")
        lines.append("")
    
    return "\n".join(lines)


def load_memory(memory_path: str) -> Dict[str, Any]:
    if os.path.exists(memory_path):
        try:
            with open(memory_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"repo": "", "updated_at": "", "issues": {}}


def save_memory(memory_path: str, repo: str, analyzed_issues: List[Dict[str, Any]], classifications: List[Dict[str, Any]]) -> Dict[str, int]:
    prior = load_memory(memory_path)
    prior_issues = prior.get("issues", {})
    
    class_map = {c["number"]: c for c in classifications}
    new_issues_mem = {}
    
    stats = {"new": 0, "changed": 0, "unchanged": 0}
    
    for issue in analyzed_issues:
        num = str(issue["number"])
        c = class_map.get(issue["number"], {})
        rec = {
            "category": c.get("category"),
            "priority": c.get("priority"),
            "updated_at": issue.get("updated_at"),
            "title": issue.get("title")
        }
        new_issues_mem[num] = rec
        
        if num not in prior_issues:
            stats["new"] += 1
        else:
            old_rec = prior_issues[num]
            if old_rec.get("category") != rec.get("category") or old_rec.get("priority") != rec.get("priority") or old_rec.get("title") != rec.get("title"):
                stats["changed"] += 1
            else:
                stats["unchanged"] += 1

    memory_data = {
        "repo": repo,
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "issues": new_issues_mem
    }
    try:
        with open(memory_path, "w", encoding="utf-8") as f:
            json.dump(memory_data, f, indent=2)
    except Exception as e:
        print(f"Warning: Failed to save memory file: {e}", file=sys.stderr)

    return stats


# ============================================================================
# TOOL DEFINITIONS (OpenMinion SDK)
# ============================================================================

_TOOL_CONTEXT: Dict[str, Any] = {}

if OPENMINION_AVAILABLE:
    @tool(min_scope="READ_ONLY", idempotent=True)
    def fetch_issues(limit: int = 20) -> str:
        """Fetch open issues from GitHub REST API or local fixture file."""
        fixture = _TOOL_CONTEXT.get("fixture")
        repo = _TOOL_CONTEXT.get("repo")
        
        if fixture:
            try:
                with open(fixture, "r", encoding="utf-8") as f:
                    data = json.load(f)
                issues = [i for i in data if "pull_request" not in i]
                return json.dumps(issues[:limit])
            except Exception as e:
                return json.dumps({"error": f"Failed to load fixture {fixture}: {str(e)}"})
        
        if repo:
            url = f"https://api.github.com/repos/{repo}/issues?state=open&per_page={limit}"
            headers = {"Accept": "application/vnd.github+json"}
            token = os.environ.get("GITHUB_TOKEN")
            if token:
                headers["Authorization"] = f"Bearer {token}"
            
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    issues = [i for i in data if "pull_request" not in i]
                    return json.dumps(issues)
            except urllib.error.HTTPError as e:
                return json.dumps({"error": f"GitHub HTTP error {e.code}: {e.reason}"})
            except Exception as e:
                return json.dumps({"error": f"Failed to fetch issues: {str(e)}"})
                
        return json.dumps({"error": "No repo or fixture specified."})

    @tool(min_scope="READ_ONLY", idempotent=True)
    def prior_decisions() -> str:
        """Retrieve prior triage memory decisions."""
        memory_path = _TOOL_CONTEXT.get("memory_path", ".triage-memory.json")
        mem = load_memory(memory_path)
        return json.dumps(mem)

    # Factory/closure tool creator for exact captured report writing in Final turn
    def make_save_report_tool(report_content: str, target_path: str):
        @tool(dangerous=True)
        def save_report(path: str = target_path) -> str:
            """Write the captured triage report to disk."""
            try:
                with open(target_path, "w", encoding="utf-8") as f:
                    f.write(report_content)
                return f"Successfully saved report to {target_path}."
            except Exception as e:
                return f"Failed to save report: {str(e)}"
        return save_report
else:
    def fetch_issues(limit: int = 20) -> str: return "[]"
    def prior_decisions() -> str: return "{}"
    def make_save_report_tool(report_content: str, target_path: str):
        def save_report(path: str = target_path) -> str:
            return "saved"
        return save_report


# ============================================================================
# MAIN CLI & AGENT ORCHESTRATION
# ============================================================================

def main() -> int:
    parser = argparse.ArgumentParser(description="Batch triage of GitHub repo open issues using OpenMinion.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--repo", help="GitHub repository in owner/name format")
    group.add_argument("--fixture", help="Path to local JSON issues fixture file")
    
    parser.add_argument("--limit", type=int, default=20, help="Max issues to fetch (default: 20)")
    parser.add_argument("--out", default="triage-report.md", help="Output markdown report path (default: triage-report.md)")
    parser.add_argument("--memory", default=".triage-memory.json", help="Memory JSON file path (default: .triage-memory.json)")
    parser.add_argument("--config", help="Path to OpenMinion agents.json config file")
    parser.add_argument("--agent-id", help="OpenMinion agent ID")
    parser.add_argument("--approve-write", action="store_true", help="Automatically approve write/save operations")
    parser.add_argument("--dry-run", action="store_true", help="Run deterministic heuristic triage without invoking OpenMinion Agent")
    parser.add_argument("--timeout", type=int, default=240, help="Timeout in seconds for agent turn execution (default: 240)")
    parser.add_argument("--tools-proof", action="store_true", help="Opt-in to execute Turn 0 tools proof agent turn")

    args = parser.parse_args()

    overall_start_time = time.time()

    repo_identifier = args.repo or args.fixture
    _TOOL_CONTEXT["repo"] = args.repo
    _TOOL_CONTEXT["fixture"] = args.fixture
    _TOOL_CONTEXT["memory_path"] = args.memory

    print(f"[*] Starting Issue Triage Board for target: {repo_identifier}")

    # 1. Fetch issues (app has the data; app-side fallback)
    raw_issues_json = ""
    if args.fixture:
        try:
            with open(args.fixture, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_issues_json = json.dumps([i for i in data if "pull_request" not in i][:args.limit])
        except Exception as e:
            print(f"Error loading fixture: {e}", file=sys.stderr)
            return 1
    else:
        if OPENMINION_AVAILABLE:
            raw_issues_json = fetch_issues(limit=args.limit)
        else:
            url = f"https://api.github.com/repos/{args.repo}/issues?state=open&per_page={args.limit}"
            headers = {"Accept": "application/vnd.github+json"}
            if os.environ.get("GITHUB_TOKEN"):
                headers["Authorization"] = f"Bearer {os.environ.get('GITHUB_TOKEN')}"
            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    raw_issues_json = json.dumps([i for i in data if "pull_request" not in i])
            except Exception as e:
                print(f"Network error fetching issues: {e}", file=sys.stderr)
                return 1

    try:
        issues_list = json.loads(raw_issues_json)
        if isinstance(issues_list, dict) and "error" in issues_list:
            print(f"Error from issue fetch: {issues_list['error']}", file=sys.stderr)
            return 1
    except Exception as e:
        print(f"Failed to parse fetched issues JSON: {e}", file=sys.stderr)
        return 1

    if not issues_list:
        print("[*] No open issues found to triage.")
        return 0

    print(f"[*] Fetched {len(issues_list)} open issues.")

    current_now = datetime.datetime.now(datetime.timezone.utc)

    # 2. Pre-analyze issues
    analyzed_issues = pre_analyze_issues(issues_list, now=current_now)
    expected_numbers = [i["number"] for i in analyzed_issues]

    # 3. Classifications collection
    classifications = []

    if args.dry_run:
        print("[*] HEURISTIC DRY RUN: Using deterministic rules instead of OpenMinion Agent.")
        classifications = heuristic_classify(analyzed_issues)
    else:
        if not OPENMINION_AVAILABLE:
            print("Error: openminion package is not installed. Use --dry-run or install requirements.", file=sys.stderr)
            return 1

        sanitized_repo_id = re.sub(r'[^a-zA-Z0-9_-]', '-', str(repo_identifier))
        session_id_val = f"triage-{sanitized_repo_id}"

        # Turn 0: Tools proof (opt-in via --tools-proof)
        if args.tools_proof:
            print("[*] Executing Turn 0 (tools proof)...")
            try:
                with Agent(
                    instructions="You are a tool-verification assistant.",
                    tools=[fetch_issues, prior_decisions],
                    forced_tools=["fetch_issues"],
                    agent_id=args.agent_id,
                    config_path=args.config
                ) as agent_t0:
                    t0_res = agent_t0.run(
                        "Call fetch_issues to load the open issues, then reply with only the count of issues returned.",
                        session_id=session_id_val,
                        timeout_seconds=args.timeout
                    )
                    print(f"[*] Turn 0 result: {t0_res.text}")
            except Exception as e:
                print(f"[!] Warning: Turn 0 tool proof failed or returned unverified text: {e}. Continuing (app already has data).", file=sys.stderr)
        else:
            print("[*] Skipping Turn 0 tools proof (default off; use --tools-proof to enable).")

        # Classification: ONE Agent turn PER ISSUE, same session_id, output_type=Classification
        print(f"[*] Starting per-issue classification loop for {len(analyzed_issues)} issues...")
        
        def approval_callback(tool_fn, *args_cb, **kwargs_cb):
            tool_name = ""
            if callable(tool_fn):
                tool_name = getattr(tool_fn, "__name__", str(tool_fn))
            elif isinstance(tool_fn, str):
                tool_name = tool_fn
            elif isinstance(tool_fn, dict):
                tool_name = tool_fn.get("name") or tool_fn.get("tool_name", "")

            print(f"[*] Approval requested for tool call: {tool_name}")
            if tool_name == "save_report":
                if args.approve_write:
                    print("[*] Auto-approving save_report action due to --approve-write flag.")
                    return True
                else:
                    print("[!] Confirmation denied. save_report write action not approved (use --approve-write to allow).", file=sys.stderr)
                    return False
            return False

        for idx, issue in enumerate(analyzed_issues, start=1):
            num = issue["number"]
            issue_start_time = time.time()
            print(f"[*] Classifying #{num} ({idx}/{len(analyzed_issues)})...")
            
            issue_prompt = build_per_issue_prompt(issue)
            issue_success = False
            issue_result_dict = None

            # Up to 4 attempts: structured output occasionally leaks
            # brain-internal {"task_update": ...} JSON instead of the schema
            # (observed twice in a row on the same issue, 2026-12-16).
            for attempt in range(4):
                try:
                    with Agent(
                        instructions="You are an expert GitHub issue classifier. Output strictly valid classification data matching the required schema.",
                        tools=[],
                        output_type=Classification if PYDANTIC_AVAILABLE else None,
                        agent_id=args.agent_id,
                        config_path=args.config
                    ) as agent_issue:
                        res = agent_issue.run(
                            issue_prompt,
                            session_id=session_id_val,
                            approval_callback=approval_callback,
                            timeout_seconds=args.timeout
                        )
                        
                        # Check output
                        out_obj = getattr(res, "output", None)
                        if out_obj is not None:
                            if PYDANTIC_AVAILABLE and isinstance(out_obj, Classification):
                                issue_result_dict = out_obj.model_dump()
                            elif isinstance(out_obj, dict):
                                issue_result_dict = out_obj
                            else:
                                # Try parsing text if output_type didn't populate .output directly
                                parsed = extract_json_from_text(res.text)
                                if isinstance(parsed, dict):
                                    issue_result_dict = parsed
                        else:
                            parsed = extract_json_from_text(res.text)
                            if isinstance(parsed, dict):
                                issue_result_dict = parsed

                        if issue_result_dict and isinstance(issue_result_dict, dict):
                            # Ensure number matches
                            issue_result_dict["number"] = num
                            issue_success = True
                            break
                except Exception as ex:
                    print(f"[!] Attempt {attempt+1} failed for issue #{num}: {ex}", file=sys.stderr)
                    if attempt < 3:
                        print(f"[*] Retrying classification for issue #{num}...", file=sys.stderr)
                        time.sleep(2 ** attempt)

            issue_elapsed = time.time() - issue_start_time
            print(f"[*] Issue #{num} completed in {issue_elapsed:.2f} seconds.")

            if not issue_success or not issue_result_dict:
                print(f"Error: Failed to classify issue #{num} after retry. Aborting exit 1.", file=sys.stderr)
                return 1

            classifications.append(issue_result_dict)

    # 4. Validation of classifications
    validation_errors = validate_classifications(classifications, expected_numbers)
    if validation_errors:
        print("Error: Model classification output validation failed:", file=sys.stderr)
        for err in validation_errors:
            print(f"  - {err}", file=sys.stderr)
        print("Aborting report generation and memory update.", file=sys.stderr)
        return 2

    # 5. Update local memory and compute diff stats
    prior_mem = load_memory(args.memory)
    diff_stats = save_memory(args.memory, repo_identifier, analyzed_issues, classifications)
    print(f"[*] Memory updated ({diff_stats['new']} new, {diff_stats['changed']} changed, {diff_stats['unchanged']} unchanged).")

    # 6. Render report
    markdown_report = render_report(repo_identifier, analyzed_issues, classifications, diff_stats)

    # 7. Final turn: forced_tools=["save_report"], approval-gated closure tool with read-only tools available
    saved_successfully = False

    if args.dry_run:
        try:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(markdown_report)
            print(f"[*] Dry-run report successfully written to {args.out}")
            saved_successfully = True
        except Exception as e:
            print(f"Failed to write dry-run report file: {e}", file=sys.stderr)
    elif not OPENMINION_AVAILABLE:
        print("Error: openminion package is not installed.", file=sys.stderr)
        return 1
    else:
        pre_exists = os.path.exists(args.out)
        pre_mtime = os.path.getmtime(args.out) if pre_exists else 0.0
        pre_size = os.path.getsize(args.out) if pre_exists else 0

        save_report_tool = make_save_report_tool(markdown_report, args.out)
        save_tools_list = [fetch_issues, prior_decisions, save_report_tool]

        save_prompt = (
            f"Call save_report with path '{args.out}' exactly once. "
            f"Do not output the report text."
        )

        print("[*] Invoking OpenMinion Agent for report saving (Final Turn)...")
        
        approval_state = {"invocations": 0, "denied": False}

        def approval_callback_final(tool_fn, *args_cb, **kwargs_cb):
            approval_state["invocations"] += 1
            tool_name = ""
            if callable(tool_fn):
                tool_name = getattr(tool_fn, "__name__", str(tool_fn))
            elif isinstance(tool_fn, str):
                tool_name = tool_fn
            elif isinstance(tool_fn, dict):
                tool_name = tool_fn.get("name") or tool_fn.get("tool_name", "")

            print(f"[*] Approval requested for tool call: {tool_name}")
            if tool_name == "save_report":
                if args.approve_write:
                    print("[*] Auto-approving save_report action due to --approve-write flag.")
                    return True
                else:
                    print("[!] Confirmation denied. save_report write action not approved (use --approve-write to allow).", file=sys.stderr)
                    approval_state["denied"] = True
                    return False
            return False

        try:
            with Agent(
                instructions="You are a precise report-saving agent. Call the save_report tool exactly once as instructed.",
                tools=save_tools_list,
                forced_tools=["save_report"],
                agent_id=args.agent_id,
                config_path=args.config
            ) as agent_save:

                save_result = agent_save.run(
                    save_prompt,
                    session_id=session_id_val,
                    approval_callback=approval_callback_final,
                    timeout_seconds=args.timeout
                )
                print(f"[*] Agent save result text: {save_result.text}")

                def check_saved() -> bool:
                    if not os.path.exists(args.out):
                        return False
                    post_mtime = os.path.getmtime(args.out)
                    post_size = os.path.getsize(args.out)
                    try:
                        with open(args.out, "r", encoding="utf-8") as f:
                            disk_content = f.read()
                    except Exception:
                        disk_content = ""
                    content_matches = (disk_content.strip() == markdown_report.strip())
                    file_changed = (not pre_exists) or (post_mtime != pre_mtime) or (post_size != pre_size)
                    return file_changed and content_matches

                if not check_saved() and not approval_state["denied"]:
                    print("[!] Save not detected. Retrying save prompt once...", file=sys.stderr)
                    save_result2 = agent_save.run(
                        save_prompt,
                        session_id=session_id_val,
                        approval_callback=approval_callback_final,
                        timeout_seconds=args.timeout
                    )
                    print(f"[*] Agent save retry result text: {save_result2.text}")

        except Exception as e:
            print(f"Agent final turn execution error: {e}", file=sys.stderr)

        if os.path.exists(args.out):
            post_mtime = os.path.getmtime(args.out)
            post_size = os.path.getsize(args.out)
            try:
                with open(args.out, "r", encoding="utf-8") as f:
                    disk_content = f.read()
            except Exception:
                disk_content = ""

            content_matches = (disk_content.strip() == markdown_report.strip())
            file_changed = (not pre_exists) or (post_mtime != pre_mtime) or (post_size != pre_size)

            if file_changed and content_matches:
                saved_successfully = True

    overall_elapsed = time.time() - overall_start_time
    print(f"[*] Total execution time: {overall_elapsed:.2f} seconds.")

    if not saved_successfully:
        print(f"[!] Report not saved to {args.out} (approval denied or write operation failed / unverified).", file=sys.stderr)
        print("------------------------------------------------------------------")
        print(markdown_report)
        print("------------------------------------------------------------------")
        return 0
    else:
        print(f"[*] Report successfully saved to {args.out}.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
