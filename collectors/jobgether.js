// Jobgether collector (remote jobs; keeps only listings open to the Philippines / Asia / APAC / Anywhere).
// Run in the DevTools console while on https://jobgether.com (any page).
// Copies a JSON array to your clipboard; save it with: python3 tools/ingest.py jobgether
(async () => {
  const kws = ['laravel','php developer','react','vue','wordpress','full stack','javascript','jquery'];
  const urls = new Set();
  for (const k of kws) {
    try {
      const d = new DOMParser().parseFromString(await (await fetch(`/search-offers?keyword=${encodeURIComponent(k)}&remote=true`)).text(), 'text/html');
      d.querySelectorAll('a[href*="/offer/"]').forEach(a => urls.add(a.href.split('?')[0]));
    } catch (e) { console.warn(k, e); }
  }
  const stack = /laravel|php|react|vue|wordpress|full-?stack|javascript|jquery|node|aws|architect|software|web-dev|front|back/i;
  const list = [...urls].filter(u => stack.test(u)), rows = [];
  const check = async u => {
    try {
      const d = new DOMParser().parseFromString(await (await fetch(u)).text(), 'text/html');
      d.querySelectorAll('script,style').forEach(e => e.remove());
      const t = d.body.innerText.replace(/\s+/g, ' ');
      const kf = (t.match(/Key facts (.{0,200}?)(?:Full time|Part time|Fixed term|Contract|Senior|Mid-level|Junior)/) || [])[1] || '';
      const age = (t.match(/(\d+\+? (?:days?|hours?|weeks?) ago)/i) || [''])[0];
      if (!/philippines|anywhere|asia|apac|worldwide|global/i.test(kf) || /30\+/.test(age)) return;
      rows.push({
        title: (d.querySelector('h1') || {}).textContent || u.split('/').pop(), company: 'via Jobgether', location: 'Remote - ' + kf.replace('Remote from:', '').trim(),
        salary: '', posted: age, setup: 'Remote', type: (t.match(/\b(Full time|Part time|Fixed term)\b/) || [])[1] || '', snippet: kf, url: u,
      });
    } catch (e) {}
  };
  for (let i = 0; i < list.length; i += 6) await Promise.all(list.slice(i, i + 6).map(check));
  copy(JSON.stringify(rows));
  console.log(rows.length + ' jobs copied to clipboard');
})();
