const https = require('https');

const token = process.argv[2] || process.env.GITHUB_TOKEN || '';

const query = `
query IntrospectMutations {
  __type(name: "Mutation") {
    fields {
      name
      description
      args {
        name
        type {
          name
          kind
        }
      }
    }
  }
}
`;

function graphqlRequest(query) {
  return new Promise((resolve, reject) => {
    const postData = JSON.stringify({ query });
    const options = {
      hostname: 'api.github.com',
      path: '/graphql',
      method: 'POST',
      headers: {
        'User-Agent': 'mountopjh-Introspect',
        'Authorization': `Bearer ${token}`,
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(postData)
      }
    };

    const req = https.request(options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try {
          resolve(JSON.parse(data));
        } catch (e) {
          resolve({ raw: data });
        }
      });
    });

    req.on('error', err => reject(err));
    req.write(postData);
    req.end();
  });
}

async function main() {
  const res = await graphqlRequest(query);
  const fields = res.data?.__type?.fields || [];
  const listMutations = fields.filter(f => f.name.toLowerCase().includes('list') || f.name.toLowerCase().includes('star'));
  console.log('List / Star related mutations:');
  for (const m of listMutations) {
    console.log(`- ${m.name}: ${m.description || 'No desc'}`);
    console.log('  Args:', m.args.map(a => `${a.name}: ${a.type.name || a.type.kind}`).join(', '));
  }
}

main();
