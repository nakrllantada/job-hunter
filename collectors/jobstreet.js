// JobStreet Philippines collector.
// Run in the DevTools console while on https://ph.jobstreet.com (any page).
// Copies a JSON array to your clipboard; save it with: python3 tools/ingest.py jobstreet
(async () => {
  const kws = ['laravel','php','react','vue','wordpress','javascript','jquery','full-stack','nodejs','aws','devops','solutions-architect','web-developer','software-engineer'];
  const out = {};
  for (const k of kws) {
    for (const path of [`/${k}-jobs/in-Philippines?sortmode=ListedDate`, `/work-from-home-${k}-jobs?sortmode=ListedDate`]) {
      try {
        const d = new DOMParser().parseFromString(await (await fetch(path, {credentials: 'include'})).text(), 'text/html');
        d.querySelectorAll('article').forEach(a => {
          const l = a.querySelector('a[href*="/job/"]'); if (!l) return;
          const id = (l.getAttribute('href').match(/\/job\/(\d+)/) || [])[1]; if (!id || out[id]) return;
          const t = a.innerText.replace(/\s+/g, ' ');
          const m = t.match(/Listed (.*?) ago(.*?)at (.+?)(?:Be an early applicant|Urgently hiring|This is a)/);
          const sel = x => ((a.querySelector(x) || {}).textContent || '').trim();
          const setup = /\(Remote\)/.test(t) ? 'Remote' : /\(Hybrid\)/.test(t) ? 'Hybrid' : /\(On-?site\)/i.test(t) ? 'On-site' : '';
          out[id] = {
            title: sel('[data-automation="jobTitle"]') || (m ? m[2].trim() : ''), company: sel('[data-automation="jobCompany"]') || (m ? m[3].trim() : ''),
            location: (a.querySelector('[data-automation="jobLocation"]') || {}).textContent || '',
            salary: (a.querySelector('[data-automation="jobSalary"]') || {}).textContent || '',
            posted: m ? m[1] + ' ago' : '', setup, type: (t.match(/This is a (.*?) job/) || [])[1] || '',
            snippet: t.slice(0, 300), url: 'https://ph.jobstreet.com/job/' + id,
          };
        });
      } catch (e) { console.warn(path, e); }
    }
  }
  const rows = Object.values(out);
  copy(JSON.stringify(rows));
  console.log(rows.length + ' jobs copied to clipboard');
})();
