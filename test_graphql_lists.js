const https = require('https');

const token = process.argv[2] || process.env.GITHUB_TOKEN || '';

// GraphQL query to inspect user lists
const query = `
query {
  viewer {
    login
    lists(first: 10) {
      nodes {
        id
        name
        description
        items(first: 20) {
          nodes {
            ... on Repository {
              nameWithOwner
            }
          }
        }
      }
    }
  }
}
`;

function graphqlRequest(query, variables = {}) {
  return new Promise((resolve, reject) => {
    const postData = JSON.stringify({ query, variables });
    const options = {
      hostname: 'api.github.com',
      path: '/graphql',
      method: 'POST',
      headers: {
        'User-Agent': 'mountopjh-Lists-Manager',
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
          resolve({ raw: data, status: res.statusCode });
        }
      });
    });

    req.on('error', err => reject(err));
    req.write(postData);
    req.end();
  });
}

async function test() {
  console.log('Testing GitHub GraphQL API for User Lists...');
  const res = await graphqlRequest(query);
  console.log('GraphQL Result:\n', JSON.stringify(res, null, 2));
}

test();
