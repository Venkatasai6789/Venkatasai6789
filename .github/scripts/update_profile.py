#!/usr/bin/env python3
"""
Update README.md activity/language summary, generate transparent native-style
language distribution SVGs, and export data/telemetry.json using GitHub GraphQL
across public, private, collaborator, and organization repositories.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
README_PATH = ROOT_DIR / "README.md"
TELEMETRY_PATH = ROOT_DIR / "data" / "telemetry.json"
ASSETS_DIR = ROOT_DIR / "assets"

USERNAME = os.environ.get("GH_USERNAME", "Venkatasai6789")
GRAPHQL_URL = "https://api.github.com/graphql"

START_MARKER = "<!-- START_SECTION:activity -->"
END_MARKER = "<!-- END_SECTION:activity -->"

SANS_FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
MONO_FONT = "ui-monospace, SFMono-Regular, 'SF Mono', Menlo, Consolas, monospace"

THEMES = {
    "dark": {
        "text": "#E6EDF3",
        "muted": "#8B949E",
        "track": "#21262D",
    },
    "light": {
        "text": "#1F2328",
        "muted": "#656D76",
        "track": "#EAECEF",
    },
}


def graphql_query(token: str, query: str, variables: dict | None = None) -> dict:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "User-Agent": f"{USERNAME}-profile-updater",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("errors"):
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data["data"]


def fetch_telemetry(token: str) -> dict:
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
            name
            nameWithOwner
            url
            homepageUrl
            isPrivate
            pushedAt
            owner { login }
            primaryLanguage { name }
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

    year_query = """
    query($from: DateTime!, $to: DateTime!) {
      viewer {
        contributionsCollection(from: $from, to: $to) {
          totalCommitContributions
          contributionCalendar {
            totalContributions
          }
        }
      }
    }
    """

    total_all_time = 0
    total_commits_all_time = 0
    for yr in range(created_year, current_year + 1):
        res = graphql_query(
            token,
            year_query,
            {"from": f"{yr}-01-01T00:00:00Z", "to": f"{yr}-12-31T23:59:59Z"},
        )["viewer"]["contributionsCollection"]
        total_all_time += int(res["contributionCalendar"]["totalContributions"])
        total_commits_all_time += int(res["totalCommitContributions"])

    lang_bytes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    public_count = 0
    private_count = 0
    public_names: set[str] = set()
    recent_public: list[dict] = []
    recent_private: list[dict] = []

    sorted_repos = sorted(repos, key=lambda r: r.get("pushedAt") or "", reverse=True)
    for r in sorted_repos:
        if r["isPrivate"]:
            private_count += 1
        else:
            public_count += 1
            public_names.add(r["name"].lower())

        for edge in r["languages"]["edges"]:
            lname = edge["node"]["name"]
            lang_bytes[lname] = lang_bytes.get(lname, 0) + int(edge["size"])
            if lname not in lang_colors:
                lang_colors[lname] = edge["node"]["color"] or "#8B949E"

        if r["nameWithOwner"].lower() == f"{viewer_login}/{viewer_login}".lower():
            continue

        entry = {
            "name": r["name"],
            "full_name": r["nameWithOwner"],
            "url": r["url"],
            "homepage": r.get("homepageUrl") or "",
            "private": bool(r["isPrivate"]),
            "language": (r.get("primaryLanguage") or {}).get("name") or "Code",
            "pushed_at": (r.get("pushedAt") or "")[:10],
        }
        if r["isPrivate"]:
            recent_private.append(entry)
        else:
            recent_public.append(entry)

    total_code_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = [
        {
            "name": name,
            "bytes": b,
            "pct": round((b / total_code_bytes) * 100.0, 1),
            "color": lang_colors.get(name, "#8B949E"),
        }
        for name, b in sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    ]

    return {
        "username": viewer_login,
        "updated_at": now_utc.strftime("%Y-%m-%d"),
        "created_year": created_year,
        "total_repos": len(repos),
        "public_repos": public_count,
        "private_repos": private_count,
        "public_names": sorted(public_names),
        "total_contributions": total_all_time,
        "total_commits": total_commits_all_time,
        "recent_public": recent_public[:4],
        "recent_private": recent_private[:3],
        "top_languages": sorted_langs[:8],
        "total_code_bytes": total_code_bytes,
    }


def esc(val: object) -> str:
    return html.escape(str(val), quote=True)


def render_languages_bar(theme: str, data: dict) -> str:
    """Render a minimal, transparent GitHub-native language bar without SaaS card chrome."""
    t = THEMES[theme]
    w, h = 896, 60
    langs = data["top_languages"]
    total_bytes = data["total_code_bytes"]

    bar_w = 896.0
    used_w = 0.0
    segments = []
    for lang in langs:
        seg_w = (lang["bytes"] / total_bytes) * bar_w
        if seg_w < 2.0:
            continue
        segments.append(
            f'<rect x="{used_w:.2f}" y="0" width="{seg_w:.2f}" height="8" fill="{esc(lang["color"])}"/>'
        )
        used_w += seg_w
    if used_w < bar_w:
        segments.append(
            f'<rect x="{used_w:.2f}" y="0" width="{bar_w - used_w:.2f}" height="8" fill="{t["track"]}"/>'
        )

    # 8 languages cleanly distributed in a 4x2 grid (228px stride, 196px col width)
    legend_items = []
    for idx, lang in enumerate(langs[:8]):
        col = idx % 4
        row = idx // 4
        lx = col * 228
        ly = 28 + row * 20
        name = "Jupyter" if lang["name"] == "Jupyter Notebook" else lang["name"]
        legend_items.append(
            f'<g transform="translate({lx}, {ly})">'
            f'<circle cx="4" cy="-3.5" r="4" fill="{esc(lang["color"])}"/>'
            f'<text x="14" y="0" font-family="{SANS_FONT}" font-size="12" font-weight="600" fill="{t["text"]}">{esc(name)}</text>'
            f'<text x="196" y="0" text-anchor="end" font-family="{MONO_FONT}" font-size="11.5" fill="{t["muted"]}">{lang["pct"]:.1f}%</text>'
            f'</g>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" fill="none">
  <defs>
    <clipPath id="lang-bar-{theme}">
      <rect x="0" y="0" width="{w}" height="8" rx="4"/>
    </clipPath>
  </defs>
  <g clip-path="url(#lang-bar-{theme})">
    {''.join(segments)}
  </g>
  {''.join(legend_items)}
</svg>
"""


def format_recent_inline(item: dict) -> str:
    if item["private"]:
        hp = item["homepage"]
        if hp and hp.startswith("http"):
            return f"[{item['name']}]({hp})"
        return f"**{item['name']}**"
    return f"[{item['name']}]({item['url']})"


def build_activity_markdown(data: dict) -> str:
    recent_items = sorted(
        data["recent_public"] + data["recent_private"],
        key=lambda x: x["pushed_at"],
        reverse=True,
    )
    recent_inline = " · ".join(format_recent_inline(item) for item in recent_items)

    summary = (
        f"Since {data['created_year']}, I've pushed **{data['total_commits']:,} commits** "
        f"(**{data['total_contributions']:,} all-time contributions**) across "
        f"**{data['total_repos']} repositories**."
    )

    return f"""{START_MARKER}
{summary}

<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/{data['username']}/{data['username']}/main/assets/languages-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/{data['username']}/{data['username']}/main/assets/languages-light.svg" />
    <img alt="Language distribution across all repositories" src="https://raw.githubusercontent.com/{data['username']}/{data['username']}/main/assets/languages-light.svg" width="100%" />
  </picture>
</p>

- **Recently active:** {recent_inline}
{END_MARKER}"""


def auto_link_public_projects(readme_text: str, public_names: set[str], username: str) -> str:
    """Automatically convert unlinked project names to GitHub links once made public."""
    candidates = [
        ("ScoreCraft Club", "ScoreCraft"),
        ("Jarvis", "Jarvis"),
        ("KAREBoard", "KAREBoard"),
        ("Portfolio Website", "Portfolio_Website"),
        ("ACM Web", "ACM_WEB"),
    ]
    for label, repo_name in candidates:
        if repo_name.lower() in public_names:
            plain = f"**{label}**"
            linked = f"**[{label}](https://github.com/{username}/{repo_name})**"
            if plain in readme_text and linked not in readme_text:
                readme_text = readme_text.replace(plain, linked, 1)
    return readme_text


def main() -> int:
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Error: GH_TOKEN or GITHUB_TOKEN is required.", file=sys.stderr)
        return 1

    try:
        data = fetch_telemetry(token)
    except urllib.error.HTTPError as exc:
        print(f"GitHub API HTTP error {exc.code}: {exc.reason}", file=sys.stderr)
        if README_PATH.exists() and START_MARKER in README_PATH.read_text(encoding="utf-8"):
            print("Preserving existing activity section.")
            return 0
        return 1
    except Exception as exc:
        print(f"Failed to fetch telemetry: {exc}", file=sys.stderr)
        return 1

    if data["private_repos"] == 0 and TELEMETRY_PATH.exists():
        print("Warning: 0 private repos visible to token; preserving existing telemetry.")
        if os.environ.get("REQUIRE_PRIVATE_ACCESS", "0") == "1":
            return 1
        return 0

    if not README_PATH.exists():
        print("Error: README.md not found.", file=sys.stderr)
        return 1

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "languages-dark.svg").write_text(render_languages_bar("dark", data), encoding="utf-8")
    (ASSETS_DIR / "languages-light.svg").write_text(render_languages_bar("light", data), encoding="utf-8")

    readme_text = README_PATH.read_text(encoding="utf-8")
    readme_text = auto_link_public_projects(readme_text, set(data["public_names"]), data["username"])

    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        flags=re.DOTALL,
    )
    if not pattern.search(readme_text):
        print("Error: activity section markers not found in README.md.", file=sys.stderr)
        return 1

    updated_block = build_activity_markdown(data)
    new_readme = pattern.sub(lambda _: updated_block, readme_text, count=1)
    README_PATH.write_text(new_readme, encoding="utf-8")

    TELEMETRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    export_data = {k: v for k, v in data.items() if k != "public_names"}
    TELEMETRY_PATH.write_text(json.dumps(export_data, indent=2) + "\n", encoding="utf-8")

    print(
        f"Updated README, language SVGs & telemetry.json for @{data['username']}: "
        f"{data['total_repos']} repos ({data['public_repos']} public, {data['private_repos']} private), "
        f"{data['total_contributions']} contributions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
