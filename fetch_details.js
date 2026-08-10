const https = require('https');
const fs = require('fs');

async function fetchFile(repo, path) {
  const url = `https://api.github.com/repos/mountopjh/${repo}/contents/${path}`;
  const options = {
    headers: { 'User-Agent': 'Mozilla/5.0' }
  };
  return new Promise((resolve) => {
    https.get(url, options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try {
          const parsed = JSON.parse(data);
          if (parsed.content) {
            const buf = Buffer.from(parsed.content, 'base64').toString('utf-8');
            resolve(buf);
          } else {
            resolve(null);
          }
        } catch (e) {
          resolve(null);
        }
      });
    }).on('error', () => resolve(null));
  });
}

async function run() {
  const agents = await fetchFile('Agents.md', 'AGENTS.md');
  const rules = await fetchFile('RulsForMe', 'RulsForMe.md');
  const htmlblIndex = await fetchFile('Htmlbl', 'index.html');
  
  fs.writeFileSync('details_dump.json', JSON.stringify({
    agents: agents ? agents.slice(0, 1000) : null,
    rules: rules ? rules.slice(0, 1000) : null,
    htmlblIndex: htmlblIndex ? htmlblIndex.slice(0, 1000) : null
  }, null, 2), 'utf-8');
  console.log('Saved details_dump.json');
}

run();
