---
description: Find apply-able job openings (WFH first) matching my resume (profile.json) and return a table with links
argument-hint: [optional focus, e.g. "aws devops" or "laravel"]
allowed-tools: mcp__job-hunter__get_profile, mcp__job-hunter__search_jobs, mcp__job-hunter__check_urls, mcp__job-hunter__mark_seen, WebSearch, WebFetch, Write, Read
---

Find job openings for me. Focus (optional): $ARGUMENTS

## Steps
1. Call `get_profile`. Use its `target_roles`, `skills`, and `preferences`.
2. Call `search_jobs` once per keyword set in `search_keyword_sets` (or only the sets matching the focus above), with `max_results` of 25. Merge and dedupe by URL.
3. Supplement with `WebSearch` for Philippines-friendly listings the APIs miss, e.g. `senior laravel developer remote philippines`, `site:ph.jobstreet.com work from home laravel`, `site:kalibrr.com solutions architect`, `onlinejobs.ph laravel`. Include a result only if the page shows a real, current job posting; open it with `WebFetch` if the title/setup/salary is unclear. Never guess.
4. Apply my preferences:
   - **WFH**: always keep.
   - **Hybrid / On-site**: keep only if a disclosed salary is at least `accept_hybrid_onsite_if_salary_php_per_month_at_least` PHP/month (convert using `fx_to_php`). If salary is undisclosed, do NOT put it in the main table; list it under "Ask recruiter" instead.
   - Drop roles that clearly require US/EU residency or work authorization.
5. Rank by fit to my profile (Laravel/PHP, React/Vue, AWS/DevOps, AI agents, solution architecture; senior level). Keep the top ~20.
6. Call `check_urls` on the shortlisted URLs and drop any marked `dead`.
7. Output a markdown table with exactly these columns:
   `# | Job title | Company | Setup (WFH/Hybrid/On-site) | Salary | Fit | Part-time/contract-friendly? | Apply URL`
   - Salary: show the listed amount and currency; write `Not listed` when absent. Add the approximate PHP/month in parentheses only when it was computed from a listed amount.
   - Fit: High / Medium plus a few words why.
   - Part-time/contract-friendly: Yes / No / Unknown (based on the posting's job type; never assume).
   - Apply URL: the exact URL returned by the tools or the page you opened.
8. Save the same output to `results/jobs-YYYY-MM-DD.md` (use today's date), then call `mark_seen` with the URLs you showed.

## Rules
- Only report jobs that came from a tool result or a page you actually opened. Never invent a job, URL, salary or setup.
- If a source errored (see `source_errors`), mention it in one line at the end.
- Finish with 2-3 lines: how many jobs per setup, and the single best pick with a one-sentence reason.
