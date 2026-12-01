#!/usr/bin/env python3
"""
Generate a GitHub Profile Stats SVG card (`assets/github-stats.svg`)
matching the midnight/electric-blue/crimson profile theme.

Uses GitHub GraphQL API when GITHUB_TOKEN is available (e.g. in GitHub Actions),
with a REST + contributions-page fallback for local execution.
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


USERNAME = os.environ.get("GITHUB_USERNAME", "m-hassan-iqbal")
DISPLAY_NAME = "Muhammad Hassan Iqbal"
OUTPUT_PATH = Path(__file__).resolve().parents[2] / "assets" / "github-stats.svg"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    followers {
      totalCount
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        stargazerCount
      }
    }
    repositoriesContributedTo(
      first: 1
      contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]
    ) {
      totalCount
    }
    pullRequests(first: 1) {
      totalCount
    }
    issues(first: 1) {
      totalCount
    }
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
      }
    }
  }
}
"""


def fetch_graphql_stats(username: str, token: str) -> dict[str, Any]:
    """Fetch live user statistics from GitHub GraphQL API."""
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "github-profile-stats-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")

    user = data["data"]["user"]
    repos = user["repositories"]["nodes"] or []
    total_stars = sum(node.get("stargazerCount", 0) for node in repos)
    contrib = user["contributionsCollection"]
    commits_last_year = (
        contrib.get("totalCommitContributions", 0)
        + contrib.get("restrictedContributionsCount", 0)
    )

    return {
        "name": user.get("name") or DISPLAY_NAME,
        "stars": total_stars,
        "commits": commits_last_year,
        "prs": user["pullRequests"]["totalCount"],
        "issues": user["issues"]["totalCount"],
        "contributed_to": user["repositoriesContributedTo"]["totalCount"],
        "reviews": contrib.get("totalPullRequestReviewContributions", 0),
        "followers": user["followers"]["totalCount"],
    }


def fetch_fallback_stats(username: str) -> dict[str, Any]:
    """Fallback using public GitHub pages/REST when no GITHUB_TOKEN is set."""
    headers = {"User-Agent": "Mozilla/5.0"}

    def get_text(url: str) -> str:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode("utf-8", errors="ignore")

    commits = 107
    try:
        contrib_html = get_text(f"https://github.com/users/{username}/contributions")
        m = re.search(r"([\d,]+)\s+contributions\s+in\s+the\s+last\s+year", contrib_html)
        if m:
            commits = int(m.group(1).replace(",", ""))
    except Exception:
        pass

    stars = 4
    followers = 0
    prs = 0
    issues = 0
    name = DISPLAY_NAME

    try:
        user_data = json.loads(get_text(f"https://api.github.com/users/{username}"))
        name = user_data.get("name") or DISPLAY_NAME
        followers = user_data.get("followers", 0)
        repos_data = json.loads(get_text(f"https://api.github.com/users/{username}/repos?per_page=100"))
        stars = sum(r.get("stargazers_count", 0) for r in repos_data)
        pr_data = json.loads(get_text(f"https://api.github.com/search/issues?q=author:{username}+type:pr"))
        prs = pr_data.get("total_count", 0)
        issue_data = json.loads(get_text(f"https://api.github.com/search/issues?q=author:{username}+type:issue"))
        issues = issue_data.get("total_count", 0)
    except Exception:
        pass

    return {
        "name": name,
        "stars": stars,
        "commits": commits,
        "prs": prs,
        "issues": issues,
        "contributed_to": 0,
        "reviews": 0,
        "followers": followers,
    }


def calculate_rank(stats: dict[str, Any]) -> tuple[str, float]:
    """Calculate developer rank letter and percentile progress (0..1)."""
    def exp_cdf(x: float) -> float:
        return 1.0 - math.pow(2.0, -x)

    def log_cdf(x: float) -> float:
        return x / (1.0 + x)

    commits_score = exp_cdf(stats["commits"] / 250.0) * 2.0
    prs_score = exp_cdf(stats["prs"] / 50.0) * 3.0
    issues_score = exp_cdf(stats["issues"] / 25.0) * 1.0
    reviews_score = exp_cdf(stats["reviews"] / 2.0) * 1.0
    stars_score = log_cdf(stats["stars"] / 50.0) * 4.0
    followers_score = log_cdf(stats["followers"] / 10.0) * 1.0

    total_weight = 12.0
    rank_score = 1.0 - (
        commits_score + prs_score + issues_score + reviews_score + stars_score + followers_score
    ) / total_weight
    percentile = rank_score * 100.0

    thresholds = [1, 12.5, 25, 37.5, 50, 62.5, 75, 87.5, 100]
    levels = ["S+", "S", "A+", "A", "A-", "B+", "B", "B-", "C"]
    level = "C"
    for t, lvl in zip(thresholds, levels):
        if percentile <= t:
            level = lvl
            break

    progress = max(0.08, min(0.98, 1.0 - rank_score))
    return level, progress


def render_svg(stats: dict[str, Any]) -> str:
    """Render a self-contained, GitHub-compatible SVG stats card."""
    rank_level, progress = calculate_rank(stats)
    radius = 40.0
    circumference = 2.0 * math.pi * radius
    dash_offset = circumference * (1.0 - progress)

    title = html.escape(f"{stats['name']}'s GitHub Stats")

    rows = [
        (
            "Total Stars Earned:",
            f"{stats['stars']:,}",
            "M8 .25a.75.75 0 01.673.418l1.882 3.815 4.21.612a.75.75 0 01.416 1.279l-3.046 2.97.719 4.192a.75.75 0 01-1.088.791L8 12.347l-3.766 1.98a.75.75 0 01-1.088-.79l.72-4.194L.818 6.374a.75.75 0 01.416-1.28l4.21-.611L7.327.668A.75.75 0 018 .25z",
        ),
        (
            "Total Commits (last year):",
            f"{stats['commits']:,}",
            "M1.643 3.143L.427 1.927A.25.25 0 000 2.104V5.75c0 .138.112.25.25.25h3.646a.25.25 0 00.177-.427L2.715 4.215a6.5 6.5 0 11-1.18 4.458.75.75 0 10-1.493.154 8.001 8.001 0 101.6-5.684zM7.75 4a.75.75 0 01.75.75v2.992l2.028.812a.75.75 0 01-.557 1.392l-2.5-1A.75.75 0 017 8.25v-3.5A.75.75 0 017.75 4z",
        ),
        (
            "Total PRs:",
            f"{stats['prs']:,}",
            "M7.177 3.073L9.573.677A.25.25 0 0110 .854v4.792a.25.25 0 01-.427.177L7.177 3.427a.25.25 0 010-.354zM3.75 2.5a.75.75 0 100 1.5.75.75 0 000-1.5zm-2.25.75a2.25 2.25 0 113 2.122v5.256a2.251 2.251 0 11-1.5 0V5.372A2.25 2.25 0 011.5 3.25zM11 2.5h-1V4h1a1 1 0 011 1v5.628a2.251 2.251 0 101.5 0V5A2.5 2.5 0 0011 2.5zm1 10.25a.75.75 0 111.5 0 .75.75 0 01-1.5 0zM3.75 12a.75.75 0 100 1.5.75.75 0 000-1.5z",
        ),
        (
            "Total Issues:",
            f"{stats['issues']:,}",
            "M8 1.5a6.5 6.5 0 100 13 6.5 6.5 0 000-13zM0 8a8 8 0 1116 0A8 8 0 010 8zm9 3a1 1 0 11-2 0 1 1 0 012 0zm-.25-6.25a.75.75 0 00-1.5 0v3.5a.75.75 0 001.5 0v-3.5z",
        ),
        (
            "Contributed to (last year):",
            f"{stats['contributed_to']:,}",
            "M2 2.5A2.5 2.5 0 014.5 0h8.75a.75.75 0 01.75.75v12.5a.75.75 0 01-.75.75h-2.5a.75.75 0 110-1.5h1.75v-2h-8a1 1 0 00-.714 1.7.75.75 0 01-1.072 1.05A2.495 2.495 0 012 11.5v-9zm10.5-1V9h-8c-.356 0-.694.074-1 .208V2.5a1 1 0 011-1h8zM5 12.25v3.25a.25.25 0 00.4.2l1.45-1.087a.25.25 0 01.3 0L8.6 15.7a.25.25 0 00.4-.2v-3.25a.25.25 0 00-.25-.25h-3.5a.25.25 0 00-.25.25z",
        ),
    ]

    row_svg_parts = []
    for idx, (label, value, icon_path) in enumerate(rows):
        y = idx * 25
        row_svg_parts.append(
            f'''    <g transform="translate(0, {y})">
      <g transform="translate(25, 0)" fill="#FF354F">
        <path fill-rule="evenodd" d="{icon_path}"/>
      </g>
      <text x="50" y="12.5" class="stat-label">{html.escape(label)}</text>
      <text x="240" y="12.5" class="stat-value">{html.escape(value)}</text>
    </g>'''
        )

    rows_block = "\n".join(row_svg_parts)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" fill="none" role="img" aria-labelledby="statsTitle">
  <title id="statsTitle">{title}</title>
  <style>
    .header {{
      font: 600 18px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: #247BFF;
    }}
    .stat-label {{
      font: 600 14px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: #A4B0C5;
    }}
    .stat-value {{
      font: 700 14px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: #F4F6FA;
    }}
    .rank-text {{
      font: 800 24px 'Segoe UI', Ubuntu, -apple-system, BlinkMacSystemFont, Sans-Serif;
      fill: #F4F6FA;
    }}
  </style>

  <!-- Card Background & Border -->
  <rect x="0.5" y="0.5" rx="10" width="494" height="194" fill="#0A1020" stroke="#E4E2E2" stroke-opacity="0.85"/>

  <!-- Card Header -->
  <g transform="translate(25, 35)">
    <text x="0" y="0" class="header">{title}</text>
  </g>

  <!-- Rank Ring -->
  <g transform="translate(405, 108)">
    <circle cx="0" cy="0" r="{radius}" fill="none" stroke="#247BFF" stroke-opacity="0.2" stroke-width="6"/>
    <circle cx="0" cy="0" r="{radius}" fill="none" stroke="#247BFF" stroke-width="6"
            stroke-linecap="round"
            stroke-dasharray="{circumference:.2f}"
            stroke-dashoffset="{dash_offset:.2f}"
            transform="rotate(-90)"/>
    <text x="0" y="1" text-anchor="middle" dominant-baseline="central" class="rank-text">{rank_level}</text>
  </g>

  <!-- Stats Rows -->
  <g transform="translate(0, 56)">
{rows_block}
  </g>
</svg>
'''


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        stats = fetch_graphql_stats(USERNAME, token)
    else:
        stats = fetch_fallback_stats(USERNAME)

    svg_content = render_svg(stats)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(svg_content, encoding="utf-8")
    print(f"Generated {OUTPUT_PATH} for {USERNAME}: {stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
