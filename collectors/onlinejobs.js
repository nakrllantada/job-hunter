// OnlineJobs.ph collector.
// Run in the DevTools console while on https://www.onlinejobs.ph (any page).
// Copies a JSON array to your clipboard; save it with: python3 tools/ingest.py onlinejobs
(async () => {
  const kws = ['laravel','php','react','vue','wordpress','javascript','jquery','full stack','developer','software engineer','backend'];
  const out = {};
  for (const k of kws) {
    try {
      const d = new DOMParser().parseFromString(await (await fetch('/jobseekers/jobsearch?jobkeyword=' + encodeURIComponent(k), {credentials: 'include'})).text(), 'text/html');
      d.querySelectorAll('.jobpost-cat-box').forEach(a => {
        const l = a.querySelector('a[href*="/jobseekers/job/"]'); if (!l) return;
        const url = 'https://www.onlinejobs.ph' + l.getAttribute('href').split('?')[0];
        if (out[url]) return;
        const t = a.innerText.replace(/\s+/g, ' ');
        const posted = (t.match(/Posted on (\d{4}-\d\d-\d\d)/) || [])[1] || '';
        const after = t.split(/Posted on \d{4}-\d\d-\d\d(?: [\d:]+)?/)[1] || '';
        const salary = (after.trim().match(/^((?:USD|PHP|₱|\$|Php)?\s?[\d,.\-– ktoKTO/a-z$₱]{2,40}?)(?=\s[A-Z]|$)/) || [])[1] || '';
        out[url] = {
          title: l.textContent.trim(), company: '', location: 'Remote (Philippines)', salary: salary.trim(), posted,
          setup: 'Remote', type: (t.match(/\b(Full Time|Part Time|Gig)\b/) || [])[1] || '', snippet: after.trim().slice(0, 300), url,
        };
      });
    } catch (e) { console.warn(k, e); }
  }
  const rows = Object.values(out);
  copy(JSON.stringify(rows));
  console.log(rows.length + ' jobs copied to clipboard');
})();
