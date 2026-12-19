"""Tests for the door. Start it first: wrangler dev --port 8787 --local. Then: python cloud/test_door.py"""

import json
import time

from helpers import NET, SIX, URL, ask, kitchen, new

OTHER = f"other-{int(time.time())}"  # the same report is kept for an hour, so each run asks for a new one
REPO = "https://github.com/owner/project"
while kitchen("next")[1].get("id"):  # empty the line of an older run
    pass
ana, leo = new(), new()
assert kitchen("next", key="x" * 64)[0] == 404, "only our computer gets work"

for bad in ("project", "https://gitlab.com/a/b", "https://github.com/owner", "https://github.com/owner/..", REPO + "/tree/main", "https://github.com.evil.example/a/b"):
    assert ask("/api/audits", form={"repo": bad, "goals": "gitleaks.other"}, cookie=ana)[0] == 422, bad
assert ask("/api/audits", form={"repo": REPO, "goals": "nope"}, cookie=ana)[0] == 422
assert ask("/api/audits", form={"repo": REPO, "goals": "gitleaks.other"}, cookie=ana, Origin="https://evil.example")[0] == 403

ids = []
for cookie, ip in ((ana, f"{NET}.2"), (leo, f"{NET}.3"), (ana, f"{NET}.2")):
    code, body, _ = ask("/api/audits", form={"repo": REPO, "goals": ["gitleaks.other", "osv"]}, cookie=cookie, ip=ip)
    assert code == 202, body
    ids.append(json.loads(body)["id"])
assert ask("/api/audits", form={"repo": REPO, "goals": "osv"}, cookie=ana, ip=f"{NET}.9")[0] == 429, "two for each visitor"
assert ask("/api/audits", form={"repo": REPO, "goals": "osv"}, cookie=new(), ip=f"{NET}.2")[0] == 429, "a new cookie is not a new visitor"
seen = json.loads(ask("/api/mine", cookie=ana)[1])
assert [j["id"] for j in seen["jobs"]] == [ids[2], ids[0]] and seen["in_line"] == 3 and seen["awake"] is True
assert seen["jobs"][0]["ahead"] == 2, "order of arrival, with everybody"

assert ask("/check/owner/from-a-page", ip=f"{SIX}:2::9", **{"Sec-Fetch-Site": "cross-site"})[0] == 403

work = kitchen("next")[1]
assert work["id"] == ids[0] and work["goals"] == ["gitleaks.other", "osv"] and work["token"] == ""
kitchen("step", id=ids[0], step="secrets|Gitleaks", results=[])
assert json.loads(ask(f"/api/audits/{ids[0]}", cookie=ana)[1])["step"] == "secrets|Gitleaks"
assert kitchen("next")[1]["id"] == ids[0], "a computer that was turned off goes on with the same project"
done = {"state": "done", "message": "", "results": [{"check": "secrets", "outcome": "pass", "items": []}], "unread": {}, "report": "# R", "joined": False, "tired": False}
assert kitchen("done", id=ids[0], **done)[1]["kept"]
assert ask(f"/api/audits/{ids[0]}/report.md")[1] == "# R"
bad = {"review": {"verdict": "real", "severity": "high"}}
kitchen("done", id=ids[0], **{**done, "results": [{"check": "secrets", "outcome": "fail", "items": [bad, bad]}]})
listed = next(j for j in json.loads(ask("/api/mine", cookie=ana)[1])["jobs"] if j["id"] == ids[0])
assert listed["counts"] == {"serious": 2, "open": 2} and listed["results"] == [{"check": "secrets", "outcome": "fail", "items": []}]
assert len(json.loads(ask(f"/api/audits/{ids[0]}", cookie=ana)[1])["results"][0]["items"]) == 2, "the report itself is whole"
assert kitchen("done", id=ids[0], **{**done, "joined": True, "report": "# R2"})[1]["kept"], "the AI improves it later"
assert ask(f"/api/audits/{ids[0]}/report.md")[1] == "# R2"
assert kitchen("next")[1]["id"] == ids[1]
for job in ids[1:]:
    kitchen("next")
    kitchen("done", id=job, **done)

code, body, headers = ask(f"/check/owner/{OTHER}?only=secrets", ip=f"{NET}.4")
assert code == 202 and headers["Retry-After"] == "30" and "Set-Cookie" not in headers
assert ask(f"/check/Owner/{OTHER}?only=secrets", ip=f"{NET}.5")[0] == 202
job = kitchen("next")[1]
assert job["name"] == f"owner/{OTHER}" and not kitchen("alive")[1]
kitchen("done", id=job["id"], **done)
assert ask(f"/check/owner/{OTHER}?only=secrets")[0] == 200 and not kitchen("next")[1]
assert ask(f"/check/owner/{OTHER}?only=all")[0] == 422 and ask("/check/owner/..%2f..")[0] == 404
assert ask(f"/check/owner/{OTHER}", Authorization="Bearer jungle_" + "x" * 43)[0] == 401

sixes = [ask(f"/check/owner/six-{n}-{OTHER}", ip=f"{SIX}:2:{n}::1")[0] for n in range(3)]
assert sixes == [202, 202, 429], "one home with many IPv6 addresses is one visitor"
while (job := kitchen("next")[1]).get("id"):
    kitchen("done", id=job["id"], **done)

# A project that broke is not run again at every visit, and the agent hears when to come back.
assert ask(f"/check/owner/broke-{OTHER}", ip=f"{NET}.6")[0] == 202
job = kitchen("next")[1]
kitchen("done", id=job["id"], **{**done, "state": "broken", "message": "Something failed on our side."})
code, body, headers = ask(f"/check/owner/broke-{OTHER}", ip=f"{NET}.6")
assert code == 503 and headers["Retry-After"] == "600" and not kitchen("next")[1].get("id"), "it is not put in line again"
assert ask(f"/check/owner/{OTHER}", Authorization="Bearer jungle_short")[0] == 401, "a key that lost a letter is a wrong key"
assert ask("/check/%zz")[0] == 404
assert ask(f"/check/owner/{OTHER}?only=secrets&fresh=0")[0] == 200, "fresh=0 does not start new work"

# Two at a time is not the only limit: one address gets 12 projects in an hour.
for n in range(12):
    assert ask("/api/audits", form={"repo": f"{REPO}-{n}", "goals": "osv"}, cookie=new(), ip=f"{NET}.77")[0] == 202, n
    kitchen("done", id=kitchen("next")[1]["id"], **done)
code, body, headers = ask("/api/audits", form={"repo": REPO, "goals": "osv"}, cookie=new(), ip=f"{NET}.77")
assert code == 429 and "one hour" in body and headers["Retry-After"] == "900"

for path, method in (("/api/repos", "GET"), ("/api/key", "POST"), ("/api/me", "DELETE")):
    assert ask(path, method, cookie=ana)[0] == 401, path
assert json.loads(ask("/api/me", cookie=ana)[1]) == {"app": "hack-box-jungle", "login": "", "key": False}
assert URL in ask("/llms.txt")[1] and "{base}" not in ask("/llms.txt")[1]
code, body, headers = ask("/choose", Accept="text/html", **{"Sec-Fetch-Mode": "navigate"})
assert code == 200 and "Hack Box Jungle" in body and "api.github.com" in headers["Content-Security-Policy"]
print("the door works")
