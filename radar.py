"""
Deeptech Radar: a weekly sourcing agent for early-stage Indian AI and deep tech.

Every week it:
  1. searches GitHub for new, fast-rising repositories in frontier themes,
  2. keeps the ones whose builders are based in India,
  3. adds global launch signal from Show HN,
  4. scores everything on momentum, activity and theme fit,
  5. writes a ranked digest (optionally with an LLM-written take on each team),
  6. remembers what it has already shown, so each week is new.

Standard library only. Runs on GitHub Actions; see .github/workflows/radar.yml.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEEN_FILE = ROOT / "data" / "seen.json"
DIGEST_DIR = ROOT / "digests"

LOOKBACK_DAYS = int(os.getenv("RADAR_LOOKBACK_DAYS", "30"))
MIN_STARS = int(os.getenv("RADAR_MIN_STARS", "10"))
MIN_OWNER_AGE_DAYS = 90   # brand-new accounts re-uploading other projects are a common spam pattern
MIN_FOLLOWERS = 3
TOP_N = int(os.getenv("RADAR_TOP_N", "15"))

# Themes, weighted by how closely they match an early-stage AI / deep tech thesis.
THEMES: dict[str, dict] = {
    "AI agents & infra": {"weight": 1.0, "q": ["llm agent", "ai agent", "rag", "llm inference", "mcp server", "voice agent"]},
    "Indic AI & speech": {"weight": 1.2, "q": ["indic", "hindi", "sanskrit", "tamil", "bengali", "telugu", "kannada"]},
    "Robotics": {"weight": 1.2, "q": ["robotics", "robot arm", "ros2", "manipulation"]},
    "Drones & space": {"weight": 1.2, "q": ["drone", "uav", "satellite", "spacecraft"]},
    "Semiconductors & hardware": {"weight": 1.1, "q": ["fpga", "risc-v", "chip design", "verilog"]},
    "Climate & energy": {"weight": 1.0, "q": ["battery management", "energy forecasting", "carbon"]},
    "Bio & health AI": {"weight": 1.0, "q": ["protein", "drug discovery", "medical imaging"]},
    "Developer tools": {"weight": 0.9, "q": ["developer tool", "cli tool", "observability"]},
}

INDIA = re.compile(
    r"\b(india|bharat|bengaluru|bangalore|mumbai|bombay|delhi|ncr|gurgaon|gurugram|noida|"
    r"hyderabad|chennai|pune|kolkata|ahmedabad|jaipur|kochi|trivandrum|thiruvananthapuram|"
    r"chandigarh|indore|bhubaneswar|coimbatore|mysore|mysuru|goa|iit|iisc|bits pilani)\b",
    re.I,
)

def mentions(term: str, text: str) -> bool:
    """Whole-word match, so 'indic' doesn't match 'indicators'."""
    return re.search(r"\b" + r"\W+".join(map(re.escape, term.split())) + r"\b", text, re.I) is not None


def credible_owner(owner: dict, today: dt.date) -> bool:
    created = (owner.get("created_at") or "")[:10]
    if not created:
        return False
    age = (today - dt.date.fromisoformat(created)).days
    return owner.get("type") == "Organization" or (age >= MIN_OWNER_AGE_DAYS and owner.get("followers", 0) >= MIN_FOLLOWERS)


UA = "deeptech-radar (+https://github.com/mustafapoonawal20/deeptech-radar)"


# ---------------------------------------------------------------- http

def get_json(url: str, headers: dict | None = None, retries: int = 3):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt < retries - 1:
                time.sleep(20 * (attempt + 1))  # rate limited: back off
                continue
            print(f"  ! {e.code} on {url}", file=sys.stderr)
            return None
        except (urllib.error.URLError, TimeoutError) as e:
            print(f"  ! {e} on {url}", file=sys.stderr)
            time.sleep(3)
    return None


def gh(path: str):
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return get_json(f"https://api.github.com{path}", headers)


# ---------------------------------------------------------------- sources

def github_candidates(since: dt.date) -> list[dict]:
    """New repos in each theme, kept only if the owner is based in India."""
    found: dict[str, dict] = {}
    owner_cache: dict[str, dict] = {}
    for theme, cfg in THEMES.items():
        for term in cfg["q"]:
            q = f'{term} created:>={since.isoformat()} stars:>={MIN_STARS} fork:false'
            res = gh("/search/repositories?" + urllib.parse.urlencode(
                {"q": q, "sort": "stars", "order": "desc", "per_page": 20}))
            time.sleep(2.2)  # stay under the search rate limit
            for repo in (res or {}).get("items", []):
                name = repo["full_name"]
                if name in found:
                    continue
                text = " ".join([repo["name"], repo.get("description") or "", " ".join(repo.get("topics") or [])])
                if not mentions(term, text):
                    continue
                login = repo["owner"]["login"]
                if login not in owner_cache:
                    owner_cache[login] = gh(f"/users/{login}") or {}
                owner = owner_cache[login]
                where = " ".join(filter(None, [owner.get("location"), owner.get("company"), owner.get("bio")]))
                if not INDIA.search(where) or not credible_owner(owner, dt.date.today()):
                    continue
                found[name] = {
                    "source": "github",
                    "id": name,
                    "name": name,
                    "url": repo["html_url"],
                    "description": (repo.get("description") or "").strip(),
                    "homepage": repo.get("homepage") or "",
                    "stars": repo["stargazers_count"],
                    "forks": repo["forks_count"],
                    "created": repo["created_at"][:10],
                    "pushed": repo["pushed_at"][:10],
                    "language": repo.get("language") or "",
                    "owner": login,
                    "owner_type": owner.get("type", "User"),
                    "location": owner.get("location") or "",
                    "theme": theme,
                }
    return list(found.values())


def show_hn(since: dt.date) -> list[dict]:
    """Global launches on Show HN in our themes: context on what the world is shipping."""
    ts = int(dt.datetime.combine(since, dt.time()).replace(tzinfo=dt.timezone.utc).timestamp())
    hits: dict[str, dict] = {}
    for term in ["robot", "drone", "agent", "LLM", "chip", "satellite", "protein", "battery"]:
        res = get_json("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({
            "query": term, "tags": "show_hn", "numericFilters": f"created_at_i>{ts},points>=40",
            "hitsPerPage": 20,
        }))
        for h in (res or {}).get("hits", []):
            hits[h["objectID"]] = h
    out = []
    for h in hits.values():
        title = h.get("title") or ""
        out.append({
            "source": "hn",
            "id": f"hn:{h['objectID']}",
            "name": re.sub(r"^Show HN:\s*", "", title),
            "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
            "discussion": f"https://news.ycombinator.com/item?id={h['objectID']}",
            "points": h.get("points", 0),
            "comments": h.get("num_comments", 0),
            "created": (h.get("created_at") or "")[:10],
            "india": bool(INDIA.search(title + " " + (h.get("story_text") or ""))),
        })
    return out


# ---------------------------------------------------------------- scoring

def days_since(iso: str, today: dt.date) -> int:
    return max(1, (today - dt.date.fromisoformat(iso)).days)


def score_repo(r: dict, today: dt.date) -> float:
    """0-100. Momentum matters most; theme fit and signs of a real team adjust it."""
    age = days_since(r["created"], today)
    velocity = r["stars"] / age                                      # stars per day
    momentum = min(1.0, math.log10(1 + velocity) / 2)                # ~100 stars/day saturates
    traction = min(1.0, math.log10(1 + r["stars"]) / 3.5)            # ~3,000 stars saturates
    fresh = 1.0 if days_since(r["pushed"], today) <= 7 else 0.5      # still shipping?
    team = 1.0 if r["owner_type"] == "Organization" else 0.7         # an org suggests a company
    product = 1.0 if r["homepage"] else 0.8                          # a site suggests users
    fit = THEMES[r["theme"]]["weight"]
    raw = (0.45 * momentum + 0.25 * traction + 0.15 * fresh + 0.15 * (team * product)) * fit
    return round(min(100.0, raw * 100), 1)


def why(r: dict, today: dt.date) -> str:
    age = days_since(r["created"], today)
    bits = [f"{r['stars']}★ in {age} days ({r['stars'] / age:.1f}/day)"]
    if r["owner_type"] == "Organization":
        bits.append("org account")
    if r["homepage"]:
        bits.append("has a product site")
    if days_since(r["pushed"], today) <= 7:
        bits.append("pushed this week")
    return " · ".join(bits)


# ---------------------------------------------------------------- optional LLM take

def llm_take(r: dict) -> str:
    """One-line investor's take via OpenRouter, if OPENROUTER_API_KEY is set. Otherwise blank."""
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        return ""
    model = os.getenv("RADAR_MODEL", "openrouter/auto")
    prompt = (
        "You are an associate at an early-stage venture fund in India. In one sentence of under "
        "35 words, say what this project is and the single question you'd ask its builders. "
        "No hype.\n\n"
        f"Repo: {r['name']}\nDescription: {r['description']}\nTheme: {r['theme']}\n"
        f"Stars: {r['stars']} since {r['created']}\nSite: {r['homepage'] or 'none'}"
    )
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": 90}).encode()
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": UA,
        "HTTP-Referer": "https://github.com/mustafapoonawal20/deeptech-radar", "X-Title": "Deeptech Radar"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())["choices"][0]["message"]["content"].strip().replace("\n", " ")
    except Exception as e:  # a failed take should never sink the digest
        print(f"  ! LLM take failed for {r['name']}: {e}", file=sys.stderr)
        return ""


# ---------------------------------------------------------------- digest

def md_escape(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def render(today: dt.date, ranked: list[dict], hn: list[dict], scanned: int) -> str:
    lines = [
        f"# Deeptech Radar: week of {today.isoformat()}",
        "",
        f"New Indian AI and deep tech projects from the last {LOOKBACK_DAYS} days, ranked. "
        f"Scanned {scanned} India-based repos across {len(THEMES)} themes; showing ones not seen before.",
        "",
    ]
    if ranked:
        lines += ["## 🇮🇳 India: rising this week", "",
                  "| # | Project | Theme | Score | Why it's here |", "|---|---|---|---|---|"]
        for i, r in enumerate(ranked, 1):
            lines.append(f"| {i} | [{md_escape(r['name'])}]({r['url']}) | {r['theme']} | "
                         f"**{r['score']}** | {why(r, today)} |")
        lines += ["", "### Notes on each", ""]
        for i, r in enumerate(ranked, 1):
            lines.append(f"**{i}. [{md_escape(r['name'])}]({r['url']})**"
                         f"{' · ' + r['location'] if r['location'] else ''}")
            lines.append(f"> {md_escape(r['description']) or '_No description._'}")
            if r.get("take"):
                lines.append(f">\n> **Take:** {md_escape(r['take'])}")
            lines.append("")
    else:
        lines += ["_Nothing new cleared the bar this week._", ""]

    if hn:
        lines += ["## 🌍 Global: what launched on Show HN", "",
                  "| Launch | Points | Discussion |", "|---|---|---|"]
        for h in sorted(hn, key=lambda x: -x["points"])[:10]:
            flag = " 🇮🇳" if h["india"] else ""
            lines.append(f"| [{md_escape(h['name'])}]({h['url']}){flag} | {h['points']} | "
                         f"[{h['comments']} comments]({h['discussion']}) |")
        lines.append("")

    lines += ["---", "",
              "_Scoring: 45% star velocity, 25% total traction, 15% shipped this week, "
              "15% team and product signals, multiplied by theme fit. Signals, not verdicts: "
              "a high score means \"worth a look\", not \"worth a cheque\"._"]
    return "\n".join(lines) + "\n"


def update_readme(today: dt.date, ranked: list[dict]) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    top = "\n".join(f"{i}. [{r['name']}]({r['url']}): {r['theme']}, score {r['score']}"
                    for i, r in enumerate(ranked[:5], 1)) or "_Nothing new this week._"
    block = (f"<!-- LATEST:START -->\n**Week of {today.isoformat()}** · "
             f"[full digest](digests/{today.isoformat()}.md)\n\n{top}\n<!-- LATEST:END -->")
    text = re.sub(r"<!-- LATEST:START -->.*?<!-- LATEST:END -->", block, text, flags=re.S)
    readme.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------- main

def main() -> int:
    today = dt.date.today()
    since = today - dt.timedelta(days=LOOKBACK_DAYS)
    seen: set[str] = set(json.loads(SEEN_FILE.read_text())) if SEEN_FILE.exists() else set()

    print(f"Scanning GitHub since {since} ...")
    repos = github_candidates(since)
    print(f"  {len(repos)} India-based candidates")
    for r in repos:
        r["score"] = score_repo(r, today)
    fresh = [r for r in repos if r["id"] not in seen]
    ranked = sorted(fresh, key=lambda r: -r["score"])[:TOP_N]

    for r in ranked:
        r["take"] = llm_take(r)

    print("Scanning Show HN ...")
    hn = show_hn(today - dt.timedelta(days=7))
    print(f"  {len(hn)} launches")

    DIGEST_DIR.mkdir(exist_ok=True)
    (DIGEST_DIR / f"{today.isoformat()}.md").write_text(render(today, ranked, hn, len(repos)), encoding="utf-8")
    update_readme(today, ranked)

    seen.update(r["id"] for r in ranked)
    SEEN_FILE.parent.mkdir(exist_ok=True)
    SEEN_FILE.write_text(json.dumps(sorted(seen), indent=0))
    print(f"Wrote digests/{today.isoformat()}.md with {len(ranked)} projects.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
