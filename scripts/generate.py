#!/usr/bin/env python3
import argparse
import functools
import json
import math
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
LOGIN = "l0cka"
SYDNEY = ZoneInfo("Australia/Sydney")
RAW = "https://raw.githubusercontent.com/l0cka"
API = "https://api.github.com"
CONTRIBUTIONS_LABEL = "contributions (52w)"
WEEKS = 52

THEMES = {
    "dark": {
        "bg": "#181b1a",
        "surface": "#202620",
        "text": "#e0e2d5",
        "muted": "#abb3a7",
        "accent": "#b8cf87",
        "rule": "#3b443c",
    },
    "light": {
        "bg": "#f5f3eb",
        "surface": "#eceee3",
        "text": "#282b26",
        "muted": "#596150",
        "accent": "#426333",
        "rule": "#bec4b5",
    },
}

DISPLAY = 'Georgia, "Iowan Old Style", "Times New Roman", serif'
MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif'

WIDTH = 860
LEFT = 40
BODY = 112
RIGHT = 820

CARDS = {
    "policai": {
        "clause": "01",
        "title": "Policai",
        "status": "LIVE",
        "status_width": 74,
        "tagline": (
            "Australian AI policy, regulation and court guidance,",
            "linked to official sources.",
        ),
        "stack": "Next.js · TypeScript · D3 · Claude",
        "link": "policai.org ↗",
    },
    "legal-skills": {
        "clause": "02",
        "title": "Legal Skills",
        "status": "OPEN SOURCE",
        "status_width": 132,
        "tagline": (
            "Governed Australian legal workflows with official-source",
            "verification and lawyer review gates.",
        ),
        "stack": "Python · Claude Cowork · ChatGPT Work",
        "link": "l0cka/legal-skills ↗",
    },
}

CONTRIBUTIONS_QUERY = (
    "query($login:String!){user(login:$login){contributionsCollection{"
    "contributionCalendar{weeks{contributionDays{contributionCount date}}}}}}"
)


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


def http_fetch(url, payload=None):
    headers = {"User-Agent": "profile-readme-generator"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith(API + "/"):
        headers["Authorization"] = f"Bearer {token}"
    body = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def sydney_date(stamp):
    moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return moment.astimezone(SYDNEY).date().isoformat()


def positive(value):
    if not isinstance(value, int) or value <= 0:
        raise ValueError(f"expected a positive count, got {value!r}")
    return value


def count_entries(value):
    if not isinstance(value, (list, dict)):
        raise ValueError("expected a JSON array or object")
    return positive(len(value))


def metric_sources(fetch):
    get = functools.lru_cache(maxsize=None)(fetch)

    def policai(path):
        return get(f"{RAW}/policai/main/{path}")

    def legal(path):
        return get(f"{RAW}/legal-skills/main/{path}")

    def jurisdictions():
        records = []
        for path in ("data/policies.json", "data/developments.json"):
            data = policai(path)
            count_entries(data)
            records += data
        return positive(len({r["jurisdiction"] for r in records if r.get("jurisdiction")}))

    def policai_updated():
        try:
            meta = policai("public/data/meta.json")
            stamps = [meta.get("lastCollectedAt"), meta.get("lastReviewedAt")]
            return max(sydney_date(s) for s in stamps if s)
        except Exception as error:
            warn(f"policai meta.json unusable ({error}); using repository push date")
            return sydney_date(get(f"{API}/repos/{LOGIN}/policai")["pushed_at"])

    def legal_updated():
        commit = get(f"{API}/repos/{LOGIN}/legal-skills/commits/main")
        return sydney_date(commit["commit"]["committer"]["date"])

    def contributions():
        reply = fetch(
            f"{API}/graphql",
            {"query": CONTRIBUTIONS_QUERY, "variables": {"login": LOGIN}},
        )
        calendar = reply["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        return weekly_totals(
            [day for week in calendar["weeks"] for day in week["contributionDays"]]
        )

    return {
        ("policai", "policies"): lambda: count_entries(policai("data/policies.json")),
        ("policai", "court_requirements"): lambda: count_entries(
            policai("data/court-requirements.json")
        ),
        ("policai", "developments"): lambda: count_entries(policai("data/developments.json")),
        ("policai", "jurisdictions"): jurisdictions,
        ("policai", "updated"): policai_updated,
        ("legal_skills", "skills"): lambda: count_entries(legal("skills.json")["sources"]),
        ("legal_skills", "areas"): lambda: count_entries(
            legal("plugins/legal-skills/catalog.json")["areas"]
        ),
        ("legal_skills", "updated"): legal_updated,
        ("contributions", "weeks"): contributions,
    }


def weekly_totals(days):
    ordered = sorted(days, key=lambda day: day["date"])[-WEEKS * 7 :]
    if len(ordered) < WEEKS * 7:
        raise ValueError(f"expected {WEEKS * 7} days, got {len(ordered)}")
    weeks = [
        sum(day["contributionCount"] for day in ordered[start : start + 7])
        for start in range(0, WEEKS * 7, 7)
    ]
    positive(sum(weeks))
    return weeks


def refresh(previous, fetch, now):
    snapshot = {key: dict(value) for key, value in previous.items() if isinstance(value, dict)}
    for (section, key), load in metric_sources(fetch).items():
        try:
            snapshot.setdefault(section, {})[key] = load()
        except Exception as error:
            if key not in snapshot.get(section, {}):
                raise RuntimeError(f"{section}.{key} failed with no snapshot value: {error}")
            warn(f"{section}.{key} fetch failed ({error}); keeping last good value")
    unchanged = all(previous.get(key) == value for key, value in snapshot.items())
    stamp = previous.get("refreshed_at") if unchanged else None
    snapshot["refreshed_at"] = stamp or now.astimezone(timezone.utc).isoformat(timespec="seconds")
    return snapshot


def text(x, y, content, cls, extra=""):
    return f'<text x="{x}" y="{y}" class="{cls}"{extra}>{escape(str(content))}</text>'


def line(y, cls="rule", x1=LEFT, x2=RIGHT):
    return f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" class="{cls}"/>'


def document(theme, height, label, body):
    c = THEMES[theme]
    style = f"""
.display{{font-family:{DISPLAY};font-weight:400;fill:{c['text']}}}
.sans{{font-family:{SANS};fill:{c['text']}}}
.mono{{font-family:{MONO};fill:{c['muted']}}}
.accent{{font-family:{MONO};fill:{c['accent']}}}
.strong{{font-family:{MONO};fill:{c['text']}}}
.rule{{stroke:{c['rule']};stroke-width:1}}
.draw{{stroke:{c['accent']};stroke-width:1;stroke-dasharray:780;animation:draw 1.4s cubic-bezier(.2,.7,.2,1) .2s backwards}}
.dot{{fill:{c['accent']};animation:pulse 2.8s ease-in-out infinite}}
.pill{{fill:{c['surface']};stroke:{c['rule']}}}
.bar{{fill:{c['accent']};transform-box:fill-box;transform-origin:bottom;animation:rise .7s cubic-bezier(.2,.7,.2,1) backwards}}
.rise{{animation:fade .8s ease-out backwards}}
@keyframes draw{{from{{stroke-dashoffset:780}}to{{stroke-dashoffset:0}}}}
@keyframes pulse{{0%,100%{{opacity:1}}50%{{opacity:.35}}}}
@keyframes rise{{from{{transform:scaleY(0);opacity:0}}to{{transform:scaleY(1);opacity:1}}}}
@keyframes fade{{from{{opacity:0;transform:translateY(6px)}}to{{opacity:1;transform:translateY(0)}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
"""
    safe = escape(label, {'"': "&quot;"})
    return "\n".join(
        [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" '
            f'viewBox="0 0 {WIDTH} {height}" role="img" aria-label="{safe}">',
            f"<title>{escape(label)}</title>",
            f"<style>{style}</style>",
            f'<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" '
            f'fill="{c["bg"]}" stroke="{c["rule"]}"/>',
            *body,
            "</svg>",
            "",
        ]
    )


def masthead(theme):
    spacing = ' letter-spacing="1.8"'
    body = [
        text(LEFT, 48, "SYDNEY, AUSTRALIA", "accent", f' font-size="15"{spacing}'),
        '<circle cx="748" cy="43" r="4" class="dot"/>',
        text(RIGHT, 48, "L0CKA", "mono", f' font-size="15" text-anchor="end"{spacing}'),
        '<g class="rise">',
        text(LEFT - 4, 160, "Daniel Alkurdi", "display", ' font-size="88" letter-spacing="-3.6"'),
        text(LEFT, 212, "Open-source tools for legal work and public AI policy.", "sans", ' font-size="20"'),
        "</g>",
        line(254, "draw"),
    ]
    return document(
        theme,
        286,
        "Daniel Alkurdi, Sydney, Australia. Open-source tools for legal work and public AI policy.",
        body,
    )


def card(theme, name, counters, detail=None):
    spec = CARDS[name]
    footer = 244 if detail else 218
    pill_x = RIGHT - spec["status_width"]
    body = [
        text(LEFT, 68, spec["clause"], "accent", ' font-size="15"'),
        text(BODY - 2, 72, spec["title"], "display", ' font-size="50" letter-spacing="-1.5"'),
        f'<rect x="{pill_x}" y="42" width="{spec["status_width"]}" height="28" rx="14" class="pill"/>',
        f'<circle cx="{pill_x + 17}" cy="56" r="3.5" class="dot"/>',
        text(pill_x + 29, 60.5, spec["status"], "accent", ' font-size="12" letter-spacing="1"'),
        *[
            text(BODY, 116 + index * 28, part, "sans", ' font-size="20"')
            for index, part in enumerate(spec["tagline"])
        ],
        '<g class="rise">',
        text(BODY, 190, counters, "strong", ' font-size="17"'),
        *([text(BODY, 218, detail, "mono", ' font-size="15"')] if detail else []),
        "</g>",
        line(footer, x1=BODY),
        text(BODY, footer + 31, spec["stack"], "mono", ' font-size="15"'),
        text(RIGHT, footer + 31, spec["link"], "accent", ' font-size="15" text-anchor="end"'),
    ]
    label = f"{spec['title']}. {' '.join(spec['tagline'])} {counters}."
    return document(theme, footer + 56, label, body)


def policai_card(theme, data):
    total = data["policies"] + data["court_requirements"] + data["developments"]
    return card(
        theme,
        "policai",
        f"{total:,} records · {data['jurisdictions']} jurisdictions · updated {data['updated']}",
        f"{data['policies']:,} policies · {data['court_requirements']:,} court requirements"
        f" · {data['developments']:,} developments",
    )


def legal_skills_card(theme, data):
    return card(
        theme,
        "legal-skills",
        f"{data['skills']:,} skills · {data['areas']:,} practice areas · updated {data['updated']}",
    )


def activity(theme, weeks, refreshed_at):
    total = f"{sum(weeks):,} {CONTRIBUTIONS_LABEL}"
    local = datetime.fromisoformat(refreshed_at).astimezone(SYDNEY)
    stamp = f"SYDNEY · REFRESHED {local:%Y-%m-%d %H:%M %Z}"
    baseline, tallest, bar = 206, 104, 8
    step = (RIGHT - BODY - bar) / (len(weeks) - 1)
    peak = max(max(weeks), 1)
    bars = []
    for index, count in enumerate(weeks):
        height = max(2, math.sqrt(count / peak) * tallest)
        opacity = "1" if count else "0.35"
        bars.append(
            f'<rect x="{BODY + index * step:.2f}" y="{baseline - height:.2f}" width="{bar}" '
            f'height="{height:.2f}" rx="1" class="bar" opacity="{opacity}" '
            f'style="animation-delay:{index * 18}ms"/>'
        )
    body = [
        text(LEFT, 60, "03", "accent", ' font-size="15"'),
        text(BODY - 1, 64, "Cadence", "display", ' font-size="36" letter-spacing="-0.9"'),
        text(RIGHT, 60, "weekly · square-root scale", "mono", ' font-size="14" text-anchor="end"'),
        *bars,
        line(baseline + 1, x1=BODY),
        line(236),
        text(LEFT, 267, total, "strong", ' font-size="15"'),
        text(RIGHT, 267, stamp, "mono", ' font-size="15" text-anchor="end"'),
    ]
    return document(theme, 292, f"Cadence. {total}. {stamp}.", body)


def render(snapshot):
    assets = {}
    for theme in THEMES:
        assets[f"masthead-{theme}.svg"] = masthead(theme)
        assets[f"card-policai-{theme}.svg"] = policai_card(theme, snapshot["policai"])
        assets[f"card-legal-skills-{theme}.svg"] = legal_skills_card(theme, snapshot["legal_skills"])
        assets[f"activity-{theme}.svg"] = activity(
            theme, snapshot["contributions"]["weeks"], snapshot["refreshed_at"]
        )
    return assets


def main(argv=None, fetch=http_fetch, now=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-snapshot", action="store_true")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    path = args.root / "data" / "snapshot.json"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if args.from_snapshot:
        snapshot = previous
    else:
        snapshot = refresh(previous, fetch, now or datetime.now(timezone.utc))
    assets = render(snapshot)
    if not args.from_snapshot:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    directory = args.root / "assets"
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in assets.items():
        (directory / name).write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
