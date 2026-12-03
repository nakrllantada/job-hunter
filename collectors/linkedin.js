// LinkedIn collector (read-only). Uses YOUR signed-in browser session, one search page at a time.
// 1. Open a LinkedIn Jobs search, e.g.
//    https://www.linkedin.com/jobs/search-results/?keywords=laravel&geoId=103121230&f_WT=2&f_TPR=r604800
//    (geoId 103121230 = Philippines, f_WT=2 = remote, f_TPR=r604800 = past week)
// 2. Scroll the result list so the cards load, then run this in the DevTools console.
// 3. Run it again for other keywords: results are appended to the clipboard array each time you
//    paste into a file, so save each run with: python3 tools/ingest.py linkedin   (merges by URL)
// Go slowly: LinkedIn rate-limits automated requests and its terms restrict scraping. Keep this to
// your own account, a few searches per session.
(() => {
  const rows = [], seen = new Set();
  document.querySelectorAll('a[href*="/jobs/view/"]').forEach(a => {
    const id = (a.href.match(/view\/(\d+)/) || [])[1]; if (!id || seen.has(id)) return; seen.add(id);
    const card = a.closest('li') || a.parentElement.parentElement;
    const t = card.innerText.replace(/\s+/g, ' ');
    rows.push({
      title: a.innerText.split('\n')[0].trim(), company: '', location: 'Philippines',
      salary: (t.match(/(?:₱|\$)[\d,.]+K?(?:\/[a-z]+)?(?: ?- ?(?:₱|\$)?[\d,.]+K?(?:\/[a-z]+)?)?(?: PHP\/month)?|\d+K PHP\/month(?: - \d+K PHP\/month)?/) || [''])[0],
      posted: (t.match(/(\d+ (?:minutes?|hours?|days?|weeks?) ago)/) || [''])[0],
      setup: /\(Remote\)|\bRemote\b/.test(t) ? 'Remote' : /\(Hybrid\)|\bHybrid\b/.test(t) ? 'Hybrid' : /\(On-site\)|On-site/.test(t) ? 'On-site' : '',
      type: '', snippet: t.slice(0, 300), url: 'https://www.linkedin.com/jobs/view/' + id,
    });
  });
  copy(JSON.stringify(rows));
  console.log(rows.length + ' jobs copied to clipboard');
})();
