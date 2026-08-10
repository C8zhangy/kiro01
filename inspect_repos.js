const https = require('https');
const fs = require('fs');

function fetchJson(url) {
  return new Promise((resolve, reject) => {
    const options = {
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
      }
    };
    https.get(url, options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try {
          const parsed = JSON.parse(data);
          resolve(parsed);
        } catch (e) {
          resolve({ error: e.message, raw: data });
        }
      });
    }).on('error', (err) => resolve({ error: err.message }));
  });
}

async function run() {
  const reposUrl = 'https://api.github.com/users/mountopjh/repos?per_page=100';
  const repos = await fetchJson(reposUrl);

  if (!Array.isArray(repos)) {
    console.error('Failed to get repos list:', repos);
    return;
  }

  console.log(`Total repos: ${repos.length}`);
  const summary = [];

  for (const r of repos) {
    const name = r.name;
    const desc = r.description || '';
    const lang = r.language || 'None';
    const topics = r.topics || [];
    const stars = r.stargazers_count;
    const size = r.size;
    const url = r.html_url;

    // fetch contents
    const contentsUrl = `https://api.github.com/repos/mountopjh/${name}/contents`;
    const contents = await fetchJson(contentsUrl);
    let files = [];
    if (Array.isArray(contents)) {
      files = contents.map(c => ({ name: c.name, type: c.type, size: c.size }));
    }

    // fetch readme if exists
    const readmeUrl = `https://api.github.com/repos/mountopjh/${name}/readme`;
    const readmeRes = await fetchJson(readmeUrl);
    let readmeSnippet = '';
    if (readmeRes && readmeRes.content) {
      const decoded = Buffer.from(readmeRes.content, 'base64').toString('utf-8');
      readmeSnippet = decoded.slice(0, 300);
    }

    summary.push({
      name,
      description: desc,
      language: lang,
      topics,
      stars,
      size,
      url,
      files,
      readmeSnippet
    });
    console.log(`- ${name} [${lang}] (size: ${size}KB): ${desc}`);
  }

  fs.writeFileSync('repos_full_analysis.json', JSON.stringify(summary, null, 2), 'utf-8');
  console.log('Saved to repos_full_analysis.json');
}

run();
