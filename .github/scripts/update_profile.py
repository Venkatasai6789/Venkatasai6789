#!/usr/bin/env python3
"""
Update README.md live activity section and export data/telemetry.json using
GitHub GraphQL data across public, private, collaborator, and org repositories.
"""

from __future__ import annotations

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

USERNAME = os.environ.get("GH_USERNAME", "Venkatasai6789")
GRAPHQL_URL = "https://api.github.com/graphql"

START_MARKER = "<!-- START_SECTION:activity -->"
END_MARKER = "<!-- END_SECTION:activity -->"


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
            description
            isPrivate
            pushedAt
            stargazerCount
            forkCount
            owner { login }
            primaryLanguage { name }
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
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
          totalPullRequestContributions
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
    public_count = 0
    private_count = 0
    recent_public: list[dict] = []
    recent_private: list[dict] = []

    sorted_repos = sorted(repos, key=lambda r: r.get("pushedAt") or "", reverse=True)
    for r in sorted_repos:
        if r["isPrivate"]:
            private_count += 1
        else:
            public_count += 1

        for edge in r["languages"]["edges"]:
            lname = edge["node"]["name"]
            lang_bytes[lname] = lang_bytes.get(lname, 0) + int(edge["size"])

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
        "total_contributions": total_all_time,
        "total_commits": total_commits_all_time,
        "total_code_mb": round(total_code_bytes / (1024 * 1024), 1),
        "recent_public": recent_public[:4],
        "recent_private": recent_private[:3],
        "top_languages": sorted_langs[:7],
    }


def format_repo_line(item: dict) -> str:
    lang = item["language"]
    date_str = item["pushed_at"]
    if item["private"]:
        hp = item["homepage"]
        if hp and hp.startswith("http"):
            label = f"[{item['name']}]({hp}) *(private)*"
        else:
            label = f"**{item['name']}** *(private)*"
    else:
        label = f"[{item['name']}]({item['url']})"
    return f"- {label} — {lang} · `{date_str}`"


def build_activity_markdown(data: dict) -> str:
    recent_items = sorted(
        data["recent_public"] + data["recent_private"],
        key=lambda x: x["pushed_at"],
        reverse=True,
    )
    recent_lines = "\n".join(format_repo_line(item) for item in recent_items)
    lang_lines = "\n".join(
        f"- **{lang['name']}** — `{lang['pct']:.1f}%`"
        for lang in data["top_languages"]
    )

    summary = (
        f"Building across **{data['total_repos']} repositories** "
        f"(**{data['public_repos']} public**, **{data['private_repos']} private**) since {data['created_year']}, "
        f"with **{data['total_contributions']:,} contributions** "
        f"(**{data['total_commits']:,} commits**, **{data['total_code_mb']:.1f} MB** indexed across all codebases)."
    )

    return f"""{START_MARKER}
{summary}

<table>
<tr>
<td valign="top" width="50%">

#### Recently updated

{recent_lines}

</td>
<td valign="top" width="50%">

#### Languages across all repos

{lang_lines}

</td>
</tr>
</table>
{END_MARKER}"""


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
        print("Warning: 0 private repos visible to token; preserving existing private telemetry.")
        if os.environ.get("REQUIRE_PRIVATE_ACCESS", "0") == "1":
            return 1
        return 0

    if not README_PATH.exists():
        print("Error: README.md not found.", file=sys.stderr)
        return 1

    readme_text = README_PATH.read_text(encoding="utf-8")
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
    TELEMETRY_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    print(
        f"Updated README & telemetry.json for @{data['username']}: "
        f"{data['total_repos']} repos ({data['public_repos']} public, {data['private_repos']} private), "
        f"{data['total_contributions']} contributions."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
