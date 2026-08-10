const https = require('https');
const token = process.argv[2] || process.env.GITHUB_TOKEN || '';

const query = `
query IntrospectInput {
  __type(name: "UpdateUserListsForItemInput") {
    inputFields {
      name
      description
      type {
        name
        kind
        ofType {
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
  console.log('UpdateUserListsForItemInput fields:\n', JSON.stringify(res.data?.__type?.inputFields, null, 2));
}

main();
