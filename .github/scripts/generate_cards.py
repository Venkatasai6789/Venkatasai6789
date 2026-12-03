#!/usr/bin/env python3
"""
Generate adaptive Dark/Light SVG profile cards for Venkatasai6789 using
GitHub GraphQL telemetry across both public and private repositories.
"""

from __future__ import annotations

import html
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

USERNAME = os.environ.get("GH_USERNAME", "Venkatasai6789")
GRAPHQL_URL = "https://api.github.com/graphql"
ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"

PALETTES = {
    "dark": {
        "canvas_top": "#0B0D12",
        "canvas_bottom": "#0F131C",
        "surface": "#141925",
        "surface_alt": "#181E2C",
        "border": "#242B3D",
        "border_strong": "#333D57",
        "text": "#F8FAFC",
        "text_secondary": "#CBD5E1",
        "text_muted": "#7C8BA1",
        "accent": "#AEA8FE",
        "accent_soft": "#221F42",
        "accent_border": "#4C4696",
        "azure": "#3F7FFF",
        "azure_soft": "#132242",
        "emerald": "#10B981",
        "emerald_soft": "#0C2921",
        "amber": "#F59E0B",
        "dot": "#263047",
        "track": "#1E2536",
        "bar_muted": "#2D364F",
    },
    "light": {
        "canvas_top": "#FFFFFF",
        "canvas_bottom": "#F8FAFC",
        "surface": "#F1F5F9",
        "surface_alt": "#E9EEF5",
        "border": "#E2E8F0",
        "border_strong": "#CBD5E1",
        "text": "#0F172A",
        "text_secondary": "#334155",
        "text_muted": "#64748B",
        "accent": "#5B4CE6",
        "accent_soft": "#EEF2FF",
        "accent_border": "#C7D2FE",
        "azure": "#2563EB",
        "azure_soft": "#EFF6FF",
        "emerald": "#059669",
        "emerald_soft": "#ECFDF5",
        "amber": "#D97706",
        "dot": "#CBD5E1",
        "track": "#E2E8F0",
        "bar_muted": "#CBD5E1",
    },
}

SANS_FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO_FONT = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"


def graphql_query(token: str, query: str, variables: dict | None = None) -> dict:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{USERNAME}-profile-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("errors"):
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data["data"]


def fetch_github_telemetry(token: str) -> dict:
    repos: list[dict] = []
    cursor: str | None = None
    viewer_login = USERNAME
    created_year = 2022

    repo_query = """
    query($cursor: String) {
      viewer {
        login
        createdAt
        repositories(
          first: 100
          after: $cursor
          ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]
          isFork: false
        ) {
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            nameWithOwner
            isPrivate
            stargazerCount
            forkCount
            owner { login }
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name color }
              }
            }
          }
        }
      }
    }
    """

    while True:
        data = graphql_query(token, repo_query, {"cursor": cursor})
        viewer = data["viewer"]
        viewer_login = viewer["login"]
        created_year = int(viewer["createdAt"][:4])
        conn = viewer["repositories"]
        repos.extend(conn["nodes"])
        if not conn["pageInfo"]["hasNextPage"]:
            break
        cursor = conn["pageInfo"]["endCursor"]

    now_utc = datetime.now(timezone.utc)
    current_year = now_utc.year

    # Rolling 12-month calendar
    cal_query = """
    query {
      viewer {
        contributionsCollection {
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    cal_data = graphql_query(token, cal_query)["viewer"]["contributionsCollection"]["contributionCalendar"]
    days = [
        day
        for week in cal_data["weeks"]
        for day in week["contributionDays"]
    ]
    days.sort(key=lambda d: d["date"])

    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    peak_day = max(days, key=lambda d: d["contributionCount"], default={"date": "", "contributionCount": 0})

    longest_streak = 0
    running = 0
    for d in days:
        if d["contributionCount"] > 0:
            running += 1
            longest_streak = max(longest_streak, running)
        else:
            running = 0

    today_str = now_utc.strftime("%Y-%m-%d")
    yesterday_str = (now_utc - timedelta(days=1)).strftime("%Y-%m-%d")
    current_streak = 0
    day_map = {d["date"]: d["contributionCount"] for d in days}
    anchor = today_str if day_map.get(today_str, 0) > 0 else yesterday_str
    cur_dt = datetime.strptime(anchor, "%Y-%m-%d")
    while day_map.get(cur_dt.strftime("%Y-%m-%d"), 0) > 0:
        current_streak += 1
        cur_dt -= timedelta(days=1)

    # Yearly breakdown across account lifetime
    yearly_stats = []
    year_query = """
    query($from: DateTime!, $to: DateTime!) {
      viewer {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          totalRepositoryContributions
          contributionCalendar {
            totalContributions
          }
        }
      }
    }
    """
    total_all_time = 0
    total_commits_all_time = 0
    total_prs_all_time = 0

    for yr in range(created_year, current_year + 1):
        res = graphql_query(
            token,
            year_query,
            {"from": f"{yr}-01-01T00:00:00Z", "to": f"{yr}-12-31T23:59:59Z"},
        )["viewer"]["contributionsCollection"]
        yr_total = int(res["contributionCalendar"]["totalContributions"])
        yr_commits = int(res["totalCommitContributions"])
        yr_prs = int(res["totalPullRequestContributions"])
        total_all_time += yr_total
        total_commits_all_time += yr_commits
        total_prs_all_time += yr_prs
        yearly_stats.append(
            {
                "year": yr,
                "total": yr_total,
                "commits": yr_commits,
                "prs": yr_prs,
            }
        )

    # Language aggregation across all public + private non-fork repos
    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    total_stars = 0
    total_forks = 0
    public_count = 0
    private_count = 0
    owned_count = 0

    for r in repos:
        if r["isPrivate"]:
            private_count += 1
        else:
            public_count += 1
        if r["owner"]["login"].lower() == viewer_login.lower():
            owned_count += 1
        total_stars += int(r["stargazerCount"])
        total_forks += int(r["forkCount"])
        for edge in r["languages"]["edges"]:
            lname = edge["node"]["name"]
            lsize = int(edge["size"])
            lang_bytes[lname] = lang_bytes.get(lname, 0) + lsize
            if lname not in lang_colors:
                lang_colors[lname] = edge["node"]["color"] or "#94A3B8"

    total_code_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    top_langs = [
        {
            "name": name,
            "bytes": b,
            "pct": (b / total_code_bytes) * 100.0,
            "color": lang_colors.get(name, "#94A3B8"),
        }
        for name, b in sorted_langs[:8]
    ]

    return {
        "username": viewer_login,
        "updated_at": now_utc.strftime("%d %b %Y"),
        "total_repos": len(repos),
        "owned_repos": owned_count,
        "public_repos": public_count,
        "private_repos": private_count,
        "total_stars": total_stars,
        "total_forks": total_forks,
        "rolling_total": int(cal_data["totalContributions"]),
        "active_days": active_days,
        "peak_count": int(peak_day["contributionCount"]),
        "longest_streak": longest_streak,
        "current_streak": current_streak,
        "total_all_time": total_all_time,
        "total_commits_all_time": total_commits_all_time,
        "total_prs_all_time": total_prs_all_time,
        "yearly_stats": yearly_stats[-5:],
        "total_code_mb": total_code_bytes / (1024 * 1024),
        "top_langs": top_langs,
        "total_code_bytes": total_code_bytes,
    }


def esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def render_hero(theme: str, data: dict) -> str:
    p = PALETTES[theme]
    w, h = 896, 228
    scope_label = f"{data['public_repos']} Public + {data['private_repos']} Private"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" fill="none">
  <defs>
    <linearGradient id="bg-{theme}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{p['canvas_top']}"/>
      <stop offset="100%" stop-color="{p['canvas_bottom']}"/>
    </linearGradient>
    <linearGradient id="accent-line-{theme}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{p['azure']}" stop-opacity="0.9"/>
      <stop offset="50%" stop-color="{p['accent']}" stop-opacity="0.9"/>
      <stop offset="100%" stop-color="{p['accent']}" stop-opacity="0.1"/>
    </linearGradient>
    <radialGradient id="glow-a-{theme}" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(760 40) rotate(135) scale(260)">
      <stop stop-color="{p['accent']}" stop-opacity="0.16"/>
      <stop offset="1" stop-color="{p['accent']}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glow-b-{theme}" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(140 210) rotate(-35) scale(220)">
      <stop stop-color="{p['azure']}" stop-opacity="0.11"/>
      <stop offset="1" stop-color="{p['azure']}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="dots-{theme}" width="24" height="24" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="1" fill="{p['dot']}" opacity="0.45"/>
    </pattern>
    <clipPath id="hero-clip-{theme}">
      <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="16"/>
    </clipPath>
  </defs>

  <g clip-path="url(#hero-clip-{theme})">
    <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="16" fill="url(#bg-{theme})"/>
    <rect width="{w}" height="{h}" fill="url(#dots-{theme})"/>
    <rect width="{w}" height="{h}" fill="url(#glow-a-{theme})"/>
    <rect width="{w}" height="{h}" fill="url(#glow-b-{theme})"/>
    <rect x="0" y="0" width="{w}" height="3" fill="url(#accent-line-{theme})"/>
  </g>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="16" stroke="{p['border']}" stroke-width="1"/>

  <!-- Left Identity Column -->
  <g transform="translate(28, 24)">
    <rect width="318" height="24" rx="12" fill="{p['surface']}" stroke="{p['border']}"/>
    <circle cx="14" cy="12" r="3.5" fill="{p['emerald']}"/>
    <text x="26" y="16" font-family="{MONO_FONT}" font-size="10" font-weight="600" letter-spacing="0.06em" fill="{p['text_secondary']}">CARE  ·  B.TECH CSE (IOT &amp; CYBERSECURITY)</text>

    <text x="0" y="66" font-family="{SANS_FONT}" font-size="34" font-weight="700" letter-spacing="-0.02em" fill="{p['text']}">Ponaka Venkata Sai</text>
    <text x="0" y="94" font-family="{SANS_FONT}" font-size="14.5" font-weight="500" fill="{p['text_secondary']}">Full-Stack Engineer  ·  Applied AI &amp; Security Builder  ·  UI/UX Designer</text>

    <!-- Role Pills -->
    <g transform="translate(0, 114)">
      <rect x="0" y="0" width="248" height="28" rx="8" fill="{p['azure_soft']}" stroke="{p['azure']}" stroke-opacity="0.35"/>
      <circle cx="14" cy="14" r="3" fill="{p['azure']}"/>
      <text x="24" y="18" font-family="{SANS_FONT}" font-size="12" font-weight="600" fill="{p['text']}">Web Developer · CARE ACM Chapter</text>

      <rect x="258" y="0" width="228" height="28" rx="8" fill="{p['accent_soft']}" stroke="{p['accent_border']}"/>
      <circle cx="272" cy="14" r="3" fill="{p['accent']}"/>
      <text x="282" y="18" font-family="{SANS_FONT}" font-size="12" font-weight="600" fill="{p['text']}">UI/UX Designer · ScoreCraft Club</text>
    </g>

    <text x="0" y="170" font-family="{MONO_FONT}" font-size="10.5" fill="{p['text_secondary']}" opacity="0.82">Kalasalingam Academy of Research and Education (CARE)  ·  India</text>
  </g>

  <!-- Right Studio Snapshot Card -->
  <g transform="translate(560, 24)">
    <rect width="308" height="180" rx="12" fill="{p['surface']}" stroke="{p['border']}"/>
    <circle cx="18" cy="18" r="4" fill="#EF4444" opacity="0.85"/>
    <circle cx="32" cy="18" r="4" fill="#F59E0B" opacity="0.85"/>
    <circle cx="46" cy="18" r="4" fill="#10B981" opacity="0.85"/>
    <text x="292" y="22" text-anchor="end" font-family="{MONO_FONT}" font-size="10.5" font-weight="600" fill="{p['text_muted']}">@{esc(data['username'])}</text>
    <line x1="1" y1="36" x2="307" y2="36" stroke="{p['border']}"/>

    <text x="16" y="61" font-family="{MONO_FONT}" font-size="10" font-weight="600" fill="{p['text_muted']}">DOMAINS</text>
    <text x="292" y="61" text-anchor="end" font-family="{SANS_FONT}" font-size="12" font-weight="600" fill="{p['text']}">Web · AI/CV · Mobile · Forensics</text>

    <text x="16" y="91" font-family="{MONO_FONT}" font-size="10" font-weight="600" fill="{p['text_muted']}">AWARDS</text>
    <text x="292" y="91" text-anchor="end" font-family="{SANS_FONT}" font-size="12" font-weight="600" fill="{p['amber']}">2× 1st Place Hackathon Winner</text>

    <text x="16" y="121" font-family="{MONO_FONT}" font-size="10" font-weight="600" fill="{p['text_muted']}">SHIPPED</text>
    <text x="292" y="121" text-anchor="end" font-family="{SANS_FONT}" font-size="12" font-weight="600" fill="{p['text']}">CARE Radio · ACM · MARGAURA</text>

    <line x1="16" y1="139" x2="292" y2="139" stroke="{p['border']}" stroke-dasharray="3 3"/>
    <circle cx="20" cy="159" r="3.5" fill="{p['emerald']}"/>
    <text x="30" y="163" font-family="{MONO_FONT}" font-size="10" font-weight="600" fill="{p['emerald']}">TELEMETRY</text>
    <text x="292" y="163" text-anchor="end" font-family="{MONO_FONT}" font-size="10.5" font-weight="600" fill="{p['text_secondary']}">{esc(scope_label)}</text>
  </g>
</svg>
"""


def render_telemetry(theme: str, data: dict) -> str:
    """Render an 896x272 dual-panel Bento row (Engineering Telemetry + Language Footprint)."""
    p = PALETTES[theme]
    total_w, h = 896, 272
    card_w = 440
    right_x = 456  # 440 + 16px gutter + 440 = 896px exact

    yearly = data["yearly_stats"]
    max_y = max((item["total"] for item in yearly), default=1) or 1

    # Yearly bar chart coordinates inside bottom container (width 400, height 72)
    bars_svg = []
    bar_slot_w = 76
    start_x = 10
    max_bar_h = 18
    base_y = 55

    for idx, item in enumerate(yearly):
        bx = start_x + idx * bar_slot_w
        val = item["total"]
        bh = max(3, round((val / max_y) * max_bar_h)) if val > 0 else 2
        by = base_y - bh
        is_latest = idx == len(yearly) - 1
        bar_fill = p["accent"] if is_latest else (p["azure"] if val > 100 else p["bar_muted"])
        val_fill = p["text"] if is_latest else p["text_secondary"]
        bars_svg.append(
            f'<text x="{bx + 38}" y="{by - 4}" text-anchor="middle" font-family="{MONO_FONT}" font-size="9" font-weight="600" fill="{val_fill}">{val}</text>'
            f'<rect x="{bx + 24}" y="{by}" width="28" height="{bh}" rx="3" fill="{bar_fill}"/>'
            f'<text x="{bx + 38}" y="67" text-anchor="middle" font-family="{MONO_FONT}" font-size="9.5" fill="{p["text_muted"]}">{item["year"]}</text>'
        )

    latest_yr = yearly[-1] if yearly else {"year": 2026, "total": 0, "commits": 0}

    # Language Footprint calculations (right panel, inner width 400)
    top_langs = data["top_langs"]
    total_bytes = data["total_code_bytes"]
    bar_w = 400.0
    used_w = 0.0
    segments = []
    for lang in top_langs:
        seg_w = (lang["bytes"] / total_bytes) * bar_w
        if seg_w < 2.0:
            continue
        segments.append(f'<rect x="{used_w:.2f}" y="0" width="{seg_w:.2f}" height="10" fill="{esc(lang["color"])}"/>')
        used_w += seg_w
    if used_w < bar_w:
        segments.append(f'<rect x="{used_w:.2f}" y="0" width="{bar_w - used_w:.2f}" height="10" fill="{p["track"]}"/>')

    cells = []
    col_w = 195
    max_pct = max((l["pct"] for l in top_langs), default=1.0) or 1.0

    for idx, lang in enumerate(top_langs):
        col = idx % 2
        row = idx // 2
        cx = 20 + col * 205
        cy = 76 + row * 42
        label = lang["name"]
        if label == "Jupyter Notebook":
            label = "Jupyter"
        pct_str = f"{lang['pct']:.1f}%"
        fill_w = max(8.0, (lang["pct"] / max_pct) * (col_w - 24))
        cells.append(
            f'<g transform="translate({cx}, {cy})">'
            f'<rect width="{col_w}" height="35" rx="8" fill="{p["surface"]}" stroke="{p["border"]}"/>'
            f'<circle cx="13" cy="14" r="4" fill="{esc(lang["color"])}"/>'
            f'<text x="23" y="18" font-family="{SANS_FONT}" font-size="11.5" font-weight="600" fill="{p["text"]}">{esc(label)}</text>'
            f'<text x="{col_w - 11}" y="18" text-anchor="end" font-family="{MONO_FONT}" font-size="10.5" font-weight="600" fill="{p["text_secondary"]}">{pct_str}</text>'
            f'<rect x="12" y="25" width="{col_w - 24}" height="3.5" rx="1.75" fill="{p["track"]}"/>'
            f'<rect x="12" y="25" width="{fill_w:.1f}" height="3.5" rx="1.75" fill="{esc(lang["color"])}"/>'
            f'</g>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} {h}" width="{total_w}" height="{h}" fill="none">
  <defs>
    <linearGradient id="tcard-{theme}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{p['canvas_top']}"/>
      <stop offset="100%" stop-color="{p['canvas_bottom']}"/>
    </linearGradient>
    <clipPath id="bar-clip-{theme}">
      <rect x="0" y="0" width="400" height="10" rx="5"/>
    </clipPath>
  </defs>

  <!-- LEFT PANEL: Engineering Telemetry -->
  <g transform="translate(0, 0)">
    <rect x="0.5" y="0.5" width="{card_w - 1}" height="{h - 1}" rx="16" fill="url(#tcard-{theme})" stroke="{p['border']}"/>

    <text x="20" y="30" font-family="{SANS_FONT}" font-size="14.5" font-weight="700" fill="{p['text']}">Engineering Telemetry</text>
    <g transform="translate(296, 14)">
      <rect width="124" height="22" rx="11" fill="{p['emerald_soft']}" stroke="{p['emerald']}" stroke-opacity="0.35"/>
      <circle cx="12" cy="11" r="3" fill="{p['emerald']}"/>
      <text x="21" y="14.5" font-family="{MONO_FONT}" font-size="9.2" font-weight="600" fill="{p['emerald']}">PUBLIC + PRIVATE</text>
    </g>

    <g transform="translate(20, 46)">
      <rect x="0" y="0" width="195" height="62" rx="10" fill="{p['surface']}" stroke="{p['border']}"/>
      <text x="12" y="18" font-family="{MONO_FONT}" font-size="9.2" font-weight="600" letter-spacing="0.04em" fill="{p['text_muted']}">ALL-TIME CONTRIBUTIONS</text>
      <text x="12" y="42" font-family="{SANS_FONT}" font-size="21" font-weight="700" fill="{p['text']}">{data['total_all_time']:,}</text>
      <text x="183" y="42" text-anchor="end" font-family="{MONO_FONT}" font-size="10" fill="{p['accent']}">{data['total_commits_all_time']:,} commits</text>

      <rect x="205" y="0" width="195" height="62" rx="10" fill="{p['surface']}" stroke="{p['border']}"/>
      <text x="217" y="18" font-family="{MONO_FONT}" font-size="9.2" font-weight="600" letter-spacing="0.04em" fill="{p['text_muted']}">ROLLING 12 MONTHS</text>
      <text x="217" y="42" font-family="{SANS_FONT}" font-size="21" font-weight="700" fill="{p['text']}">{data['rolling_total']:,}</text>
      <text x="388" y="42" text-anchor="end" font-family="{MONO_FONT}" font-size="10" fill="{p['azure']}">{data['active_days']} active days</text>

      <rect x="0" y="70" width="195" height="62" rx="10" fill="{p['surface']}" stroke="{p['border']}"/>
      <text x="12" y="88" font-family="{MONO_FONT}" font-size="9.2" font-weight="600" letter-spacing="0.04em" fill="{p['text_muted']}">ACTIVE REPOSITORIES</text>
      <text x="12" y="112" font-family="{SANS_FONT}" font-size="21" font-weight="700" fill="{p['text']}">{data['total_repos']}</text>
      <text x="183" y="112" text-anchor="end" font-family="{MONO_FONT}" font-size="10" fill="{p['emerald']}">{data['public_repos']} pub · {data['private_repos']} priv</text>

      <rect x="205" y="70" width="195" height="62" rx="10" fill="{p['surface']}" stroke="{p['border']}"/>
      <text x="217" y="88" font-family="{MONO_FONT}" font-size="9.2" font-weight="600" letter-spacing="0.04em" fill="{p['text_muted']}">PEAK &amp; STREAK</text>
      <text x="217" y="112" font-family="{SANS_FONT}" font-size="21" font-weight="700" fill="{p['text']}">{data['longest_streak']}d</text>
      <text x="388" y="112" text-anchor="end" font-family="{MONO_FONT}" font-size="10" fill="{p['text_secondary']}">max {data['peak_count']}/day · {data['total_stars']}★</text>
    </g>

    <g transform="translate(20, 184)">
      <rect width="400" height="72" rx="10" fill="{p['surface']}" stroke="{p['border']}"/>
      <text x="12" y="15" font-family="{MONO_FONT}" font-size="9" font-weight="600" letter-spacing="0.04em" fill="{p['text_muted']}">YEARLY VELOCITY</text>
      <text x="388" y="15" text-anchor="end" font-family="{MONO_FONT}" font-size="9" fill="{p['text_secondary']}">{latest_yr['year']}: {latest_yr['commits']} commits</text>
      {''.join(bars_svg)}
    </g>
  </g>

  <!-- RIGHT PANEL: Language Footprint -->
  <g transform="translate({right_x}, 0)">
    <rect x="0.5" y="0.5" width="{card_w - 1}" height="{h - 1}" rx="16" fill="url(#tcard-{theme})" stroke="{p['border']}"/>

    <text x="20" y="30" font-family="{SANS_FONT}" font-size="14.5" font-weight="700" fill="{p['text']}">Language Footprint</text>
    <g transform="translate(304, 14)">
      <rect width="116" height="22" rx="11" fill="{p['accent_soft']}" stroke="{p['accent_border']}"/>
      <text x="58" y="14.5" text-anchor="middle" font-family="{MONO_FONT}" font-size="9.2" font-weight="600" fill="{p['accent']}">{data['total_repos']} REPOS INDEXED</text>
    </g>

    <g transform="translate(20, 48)" clip-path="url(#bar-clip-{theme})">
      {''.join(segments)}
    </g>

    {''.join(cells)}

    <text x="20" y="256" font-family="{MONO_FONT}" font-size="9.5" fill="{p['text_muted']}">Includes {data['private_repos']} private repos  ·  {data['total_code_mb']:.1f} MB source indexed</text>
    <text x="420" y="256" text-anchor="end" font-family="{MONO_FONT}" font-size="9.5" fill="{p['text_muted']}">{esc(data['updated_at'])}</text>
  </g>
</svg>
"""


def render_stack(theme: str) -> str:
    p = PALETTES[theme]
    w, h = 896, 260

    quadrants = [
        {
            "title": "LANGUAGES & CORE",
            "accent": p["azure"],
            "items": ["TypeScript", "Python", "Kotlin", "JavaScript", "Dart", "C#", "SQL"],
        },
        {
            "title": "FRONTEND & UI/UX ENGINEERING",
            "accent": p["accent"],
            "items": ["React 19", "Next.js", "Tailwind v4", "GSAP", "Framer Motion", "Figma"],
        },
        {
            "title": "BACKEND, APPLIED AI & DATA",
            "accent": p["emerald"],
            "items": ["FastAPI", "Node.js", "PyTorch", "OpenCV / YOLO", "PostgreSQL", "Firebase", "Gemini AI"],
        },
        {
            "title": "MOBILE, SYSTEMS & SECURITY",
            "accent": p["amber"],
            "items": ["Flutter", "Jetpack Compose", "WinUI 3 / .NET", "Docker", "ESP32 IoT", "Digital Forensics"],
        },
    ]

    quad_blocks = []
    for idx, q in enumerate(quadrants):
        col = idx % 2
        row = idx // 2
        qx = 20 + col * 434
        qy = 48 + row * 102
        qw = 422
        qh = 92

        # Flow pills neatly inside 394px inner width
        pills_svg = []
        px = 14
        py = 36
        for item in q["items"]:
            pill_w = max(50, round(len(item) * 7.1 + 20))
            if px + pill_w > qw - 14:
                px = 14
                py += 26
            pills_svg.append(
                f'<rect x="{px}" y="{py}" width="{pill_w}" height="21" rx="6" fill="{p["canvas_top"]}" stroke="{p["border_strong"]}"/>'
                f'<text x="{px + pill_w / 2:.1f}" y="{py + 14}" text-anchor="middle" font-family="{SANS_FONT}" font-size="11" font-weight="500" fill="{p["text_secondary"]}">{esc(item)}</text>'
            )
            px += pill_w + 6

        quad_blocks.append(
            f'<g transform="translate({qx}, {qy})">'
            f'<rect width="{qw}" height="{qh}" rx="12" fill="{p["surface"]}" stroke="{p["border"]}"/>'
            f'<circle cx="16" cy="18" r="3.5" fill="{q["accent"]}"/>'
            f'<text x="26" y="22" font-family="{MONO_FONT}" font-size="10" font-weight="700" letter-spacing="0.06em" fill="{p["text"]}">{esc(q["title"])}</text>'
            f'{"".join(pills_svg)}'
            f'</g>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" fill="none">
  <defs>
    <linearGradient id="tbg-{theme}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{p['canvas_top']}"/>
      <stop offset="100%" stop-color="{p['canvas_bottom']}"/>
    </linearGradient>
  </defs>

  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="16" fill="url(#tbg-{theme})" stroke="{p['border']}"/>

  <text x="20" y="30" font-family="{SANS_FONT}" font-size="14.5" font-weight="700" fill="{p['text']}">Tech Stack &amp; Design Toolkit</text>
  <text x="876" y="30" text-anchor="end" font-family="{MONO_FONT}" font-size="10" fill="{p['text_muted']}">PRODUCTION STACKS  ·  DESIGN TO DEPLOYMENT</text>

  {''.join(quad_blocks)}
</svg>
"""


def main() -> int:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Error: GH_TOKEN or GITHUB_TOKEN environment variable is required.", file=sys.stderr)
        return 1

    try:
        data = fetch_github_telemetry(token)
    except urllib.error.HTTPError as exc:
        print(f"GitHub API HTTP error {exc.code}: {exc.reason}", file=sys.stderr)
        if ASSETS_DIR.exists() and (ASSETS_DIR / "telemetry-dark.svg").exists():
            print("Preserving existing generated SVG cards.")
            return 0
        return 1
    except Exception as exc:
        print(f"Failed to fetch telemetry: {exc}", file=sys.stderr)
        if ASSETS_DIR.exists() and (ASSETS_DIR / "telemetry-dark.svg").exists():
            print("Preserving existing generated SVG cards.")
            return 0
        return 1

    # Guard: avoid wiping private-repo telemetry if running with a repo-only GITHUB_TOKEN
    require_private = os.environ.get("REQUIRE_PRIVATE_ACCESS", "0") == "1"
    if data["private_repos"] == 0 and (ASSETS_DIR / "telemetry-dark.svg").exists():
        print("Warning: 0 private repos visible to current token; skipping overwrite to protect private stats.")
        if require_private:
            return 1
        return 0

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "hero-dark.svg": render_hero("dark", data),
        "hero-light.svg": render_hero("light", data),
        "telemetry-dark.svg": render_telemetry("dark", data),
        "telemetry-light.svg": render_telemetry("light", data),
        "stack-dark.svg": render_stack("dark"),
        "stack-light.svg": render_stack("light"),
    }

    for fname, content in files.items():
        (ASSETS_DIR / fname).write_text(content, encoding="utf-8")

    print(
        f"Generated {len(files)} SVG assets for @{data['username']}: "
        f"{data['total_repos']} repos ({data['public_repos']} public, {data['private_repos']} private), "
        f"{data['total_all_time']} all-time contributions, {data['total_code_mb']:.1f} MB indexed."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
