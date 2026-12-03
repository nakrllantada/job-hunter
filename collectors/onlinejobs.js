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
        const lines = a.innerText.split('\n').map(x => x.trim()).filter(Boolean);
        const t = lines.join(' ');
        const pi = lines.findIndex(x => /^Posted on /.test(x));
        const posted = ((lines[pi] || '').match(/(\d{4}-\d\d-\d\d)/) || [])[1] || '';
        const salary = pi >= 0 ? (lines[pi + 1] || '') : '';
        out[url] = {
          title: l.textContent.trim().split(/\s{3,}/)[0], company: '', location: 'Remote (Philippines)', salary: salary.length < 60 ? salary : '', posted,
          setup: 'Remote', type: (t.match(/\b(Full Time|Part Time|Gig)\b/) || [])[1] || '', snippet: lines.slice(pi + 2).join(' ').slice(0, 300), url,
        };
      });
    } catch (e) { console.warn(k, e); }
  }
  const rows = Object.values(out);
  copy(JSON.stringify(rows));
  console.log(rows.length + ' jobs copied to clipboard');
})();
