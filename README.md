# Job Hunter Agent

A personal job-search assistant for [Claude Code](https://claude.com/claude-code). It has two parts that share one profile:

1. **MCP server + `/find-jobs` slash command**: ask Claude for apply-able jobs and get a ranked table (title, company, setup, salary, fit, apply URL).
2. **Local web app** (`http://localhost:8765`): a live, filterable job board with a fit score, fee/unpaid warnings, skip / block / "done applying" tracking and auto-refresh.

It is built for a Philippines-based developer who wants **work-from-home first**, and will accept hybrid/on-site only when the pay is high. Everything runs locally; nothing is sent anywhere except the public job feeds it queries.

> Nothing here applies to jobs for you. It finds and ranks listings; you apply yourself. Always check that a posting is still open and does not ask you to pay a fee.

## Features

- Free public feeds: Remotive, RemoteOK, Jobicy, Himalayas, We Work Remotely.
- Keeps only roles open to the Philippines (Worldwide / Anywhere / APAC / Asia / Philippines).
- Salary normalised to PHP per month (hourly x160, yearly / 12, FX table in the profile).
- Rule: hybrid / on-site / unknown-setup roles are kept only if the listed salary meets your floor (default PHP 100,000/month).
- Fit score from your skills and focus stack (title match weighted most).
- Flags listings that mention application/training fees, or look unpaid/commission-only (ignores "we will never ask you to pay").
- Web UI: role and focus filters (multi-select), salary-only, new-this-week, hide-flagged, skip (hide) jobs, block a whole site, mark **Done applying**, NEW badges, merge-style auto-refresh every 10 minutes.
- Extra boards (JobStreet PH, OnlineJobs.ph, LinkedIn, Jobgether) via snapshot files, see [Adding other job boards](#adding-other-job-boards).

## Requirements

- Python 3.10+ (developed on 3.12)
- Claude Code (CLI or desktop app) for the slash command; the web app works without it

## Setup

```bash
git clone https://github.com/nakrllantada/job-hunter.git
cd job-hunter
pip install -r server/requirements.txt

# 1. Your private profile (git-ignored)
cp profile.example.json profile.json     # then edit it

# 2. MCP server config (git-ignored; set "command" to the Python that has mcp + httpx)
cp .mcp.json.example .mcp.json
```

Without a `profile.json` the app falls back to `profile.example.json`, so it runs out of the box.

### Profile (`profile.json`)

| Key | Purpose |
|---|---|
| `target_roles` | Role tabs shown in the web UI |
| `search_keyword_sets` | One search per set, e.g. `["laravel"]`, `["react"]` |
| `skills` | Grouped skills used for fit scoring |
| `focus_skills`, `focus_keywords` | Stack that gets the highest score weight |
| `preferences.accept_hybrid_onsite_if_salary_php_per_month_at_least` | Salary floor for hybrid/on-site/unknown setups |
| `fx_to_php` | Rates used to convert salaries to PHP/month |
| `name`, `headline`, `location`, `portfolio`, `current_employer_note` | Context shown to Claude by `get_profile` |

## Usage

### Slash command (Claude Code)

Open this folder in Claude Code, approve the `job-hunter` MCP server, then:

```
/find-jobs              # all target roles
/find-jobs aws devops   # focused run
```

Claude searches the feeds, supplements with web search for Philippine boards, applies your setup/salary rules, checks that links are alive, and prints a table. Results are saved to `results/jobs-YYYY-MM-DD.md`, and repeat runs show only new jobs (state in `data/seen.json`; delete it to reset).

MCP tools exposed: `get_profile`, `search_jobs`, `check_urls`, `mark_seen`.

### Web app

```bash
python3 web/app.py      # open http://localhost:8765
```

The first load can take about 10 seconds while the feeds are fetched (results are cached for 5 minutes). The server binds to `127.0.0.1` only.

State is stored as JSON in `data/` (git-ignored): `hidden.json` (skipped jobs), `blocked_sources.json`, `applied.json`, `first_seen.json` (NEW badges), `seen.json`, and `external/*.json`.

## Adding other job boards

Boards without a public API (JobStreet PH, OnlineJobs.ph, LinkedIn, Jobgether, ...) are loaded from snapshot files in `data/external/<source>.json`, one file per source. The file name becomes the source name shown in the UI. Format (see [docs/external-snapshot.example.json](docs/external-snapshot.example.json)):

```json
[
  {
    "title": "Senior Laravel Developer",
    "company": "Example Co",
    "location": "Philippines (Remote)",
    "salary": "₱120,000 per month",
    "posted": "2d ago",
    "setup": "Remote",
    "type": "Full time",
    "snippet": "Laravel, PHP, MySQL, AWS.",
    "url": "https://example.com/jobs/123"
  }
]
```

`setup` is one of `Remote`, `Hybrid`, `On-site` (anything else is treated as unknown). You can fill these files by hand, with a browser script, or by letting Claude collect listings from pages you are signed in to, then `POST` the list to `http://localhost:8765/api/ingest` as `{"source": "name", "jobs": [...]}`. These snapshots do not auto-refresh; re-collect them when you want fresh results.

## Project layout

```
server/job_server.py      MCP server and feed fetching/normalising logic
web/app.py                Local web server, scoring, persistence, JSON API
web/index.html            Single-page UI (vanilla JS)
.claude/commands/         /find-jobs slash command
profile.example.json      Template profile (copy to profile.json)
.mcp.json.example         Template MCP config (copy to .mcp.json)
docs/                     Example snapshot format
data/, results/           Local state and saved results (git-ignored)
```

## Notes and limitations

- Indeed, Himalayas web pages and some other sites sit behind CAPTCHAs / Cloudflare checks. This tool does not try to bypass them.
- Free feeds contain relatively few Laravel / PHP / WordPress / jQuery roles; the extra boards fill most of that gap.
- Salary is shown only when the listing discloses it. Hybrid/on-site roles with no listed salary are filtered out by design.
- Respect each site's terms of service when collecting listings; use your own account and your own browser session for sites that require login.

## Privacy

`profile.json`, `.mcp.json`, `data/` and `results/` are git-ignored so personal details, your applied/skipped history and collected listings are never committed.

## License

MIT, see [LICENSE](LICENSE).
