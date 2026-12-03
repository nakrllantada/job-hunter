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
- **Dynamic settings**: edit target positions, keywords and salary floor, toggle sources and add RSS/JSON feeds from the UI.
- Extra boards (JobStreet PH, OnlineJobs.ph, LinkedIn, Jobgether) via browser collectors and snapshot files, see [Adding other job boards](#adding-other-job-boards).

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
| `target_roles` | Your target positions, shown to Claude by `get_profile` and in Settings |
| `search_keyword_sets` | One search per set, e.g. `["laravel"]`, `["react"]`; each becomes a focus filter in the web UI |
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

#### Using the job table

| Column / control | What it does |
|---|---|
| **Fit** | 0-100 score: your focus stack in the title counts most, then matching skills, seniority words and a listed salary at or above your floor. Jobs whose title doesn't match your stack are capped at 45. |
| **Setup** | WFH, Hybrid, or "On-site?" (unlabelled listings on boards like JobStreet are likely on-site). |
| **Salary** | As listed, plus an approximate PHP/month when it can be converted. |
| **Cost to apply** | **Free** (no fee found), **Fee mentioned**, or **Unpaid/commission?** from the listing text. It is a text heuristic, not a guarantee: never pay to apply. |
| **Focus buttons** | Multi-select by keyword; "must match all selected" switches from any-of to all-of. |
| **Done applying** | Marks a job as applied (with the date, **Unmark** to undo) and hides it unless "Show applied" is ticked. |
| **Skip / Unhide** | Hides a job; tick "Show skipped" to bring it back. |
| **Block site / Sites bar** | Hides every listing from one source; click the chip again to unblock. |
| **NEW badge** | Jobs first seen in the last few hours; refreshes merge new jobs into the list instead of replacing it. |

State is stored as JSON in `data/` (git-ignored): `settings.json` (UI settings), `hidden.json` (skipped jobs), `blocked_sources.json`, `applied.json`, `first_seen.json` (NEW badges), `seen.json`, and `external/*.json`.

## Customising from the web UI (no file editing)

Click **⚙ Settings** in the web app to:

- **Edit your target positions** and **search keywords** (each keyword becomes a search term and a focus filter) and the **salary floor** for hybrid/on-site roles. Saved to `data/settings.json`, which overrides `profile.json`, and the MCP server / `/find-jobs` read the same settings.
- **Turn built-in sources on or off** (Remotive, RemoteOK, Jobicy, Himalayas, We Work Remotely).
- **Add a new website as a source**: paste any **RSS/Atom feed** or **JSON jobs feed** URL and give it a name. It is fetched on every refresh and filtered by your keywords. JSON feeds can be a list or an object with a `jobs` / `data` / `results` / `items` array; common field names (`title`, `url`/`link`, `company`, `location`, `description`, `date`, `salary`) are recognised. Feed URLs must be public `http(s)` addresses.
- **Import listings from any other site** by pasting JSON (see below).

## Adding other job boards

Sites without a feed (JobStreet PH, OnlineJobs.ph, LinkedIn, Jobgether, ...) are loaded from snapshot files, `data/external/<source>.json`, one per site. The file name is the source name shown in the UI.

**Ready-made collectors** live in [`collectors/`](collectors): `jobstreet.js`, `onlinejobs.js`, `linkedin.js`, `jobgether.js`. Each one is a script you paste into your browser's DevTools console while on that site (your own signed-in session; nothing is sent anywhere). It copies the listings to your clipboard. Then either:

```bash
python3 tools/ingest.py jobstreet        # merges the clipboard (macOS) into data/external/jobstreet.json, de-duplicated by URL
python3 tools/ingest.py jobstreet jobs.json   # or from a file; add --replace to overwrite
```

or paste the JSON into **⚙ Settings → Add listings from another website**. To support a brand-new site, copy a collector, change the URLs/selectors, and use any source name.

Snapshot format (see [docs/external-snapshot.example.json](docs/external-snapshot.example.json)):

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

`setup` is `Remote`, `Hybrid` or `On-site` (anything else is treated as unknown, and unknown/hybrid/on-site roles are kept only above your salary floor). Snapshots do not auto-refresh; re-run a collector when you want fresh results. Site markup changes over time, so a collector may need small selector fixes.

## Web app API

The UI is a thin client over a small local JSON API (all on `127.0.0.1:8765`):

| Endpoint | Purpose |
|---|---|
| `GET /api/jobs[?refresh=1]` | Scored job list (cached 5 minutes; `refresh=1` bypasses the cache) |
| `GET/POST /api/settings` | Read / save UI settings (target positions, keywords, salary floor, custom feeds, disabled sources) |
| `POST /api/ingest` | `{"source": "name", "jobs": [...]}` replaces `data/external/<name>.json` |
| `POST /api/hide`, `/unhide`, `/unhide_all` | Skip / unskip jobs (`{"url": ...}`) |
| `POST /api/apply`, `/unapply` | Mark / unmark a job as applied |
| `POST /api/block_source`, `/unblock_source` | Block / unblock a whole source |
| `GET /api/hidden`, `/applied`, `/blocked`, `/profile` | Current state |

## Troubleshooting

- **The list is empty on the first load**: the first fetch takes about 10 seconds; click **Refresh**. If it stays empty, check whether jobs are hidden by "skipped", "applied" or a blocked site, and whether your salary floor is excluding hybrid/on-site roles.
- **A source shows no jobs**: free feeds can rate-limit (Jobicy) or sit behind a bot check (Himalayas). Errors are returned as `source_errors` in `/api/jobs`.
- **MCP server not found in Claude Code**: make sure `.mcp.json` exists and its `command` is a Python with `mcp` and `httpx` installed (`pip install -r server/requirements.txt`).
- **A collector returns nothing**: the site changed its markup; open the script and adjust the selectors. Make sure you are on that site's own domain, and signed in if the site needs it.
- **Clipboard ingest on Linux/Windows**: `tools/ingest.py` reads the clipboard with macOS `pbpaste`; elsewhere save the JSON to a file and pass its path.

## Project layout

```
server/job_server.py      MCP server and feed fetching/normalising logic
web/app.py                Local web server, scoring, persistence, JSON API
web/index.html            Single-page UI (vanilla JS)
.claude/commands/         /find-jobs slash command
profile.example.json      Template profile (copy to profile.json)
.mcp.json.example         Template MCP config (copy to .mcp.json)
collectors/               Browser-console scripts that collect listings from job boards
tools/ingest.py           Merges collected JSON into data/external/
docs/                     Example snapshot format
data/, results/           Local state, settings and saved results (git-ignored)
```

## Notes and limitations

- Indeed, Himalayas web pages and some other sites sit behind CAPTCHAs / Cloudflare checks. This tool does not try to bypass them.
- Free feeds contain relatively few Laravel / PHP / WordPress / jQuery roles; the extra boards fill most of that gap.
- Salary is shown only when the listing discloses it. Hybrid/on-site roles with no listed salary are filtered out by design.
- Collectors are provided as starting points: JobStreet's parsing was checked against the live site, the others may need selector tweaks as sites change.
- Respect each site's terms of service when collecting listings; use your own account and your own browser session for sites that require login.

## Privacy

`profile.json`, `.mcp.json`, `data/` and `results/` are git-ignored so personal details, your applied/skipped history and collected listings are never committed.

## Contributing

Issues and pull requests are welcome, especially new collectors in `collectors/` and fixes for sites whose markup has changed. Please keep personal data (profiles, listings snapshots, `data/`) out of commits.

## License

MIT, see [LICENSE](LICENSE).
