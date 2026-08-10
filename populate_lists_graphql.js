const https = require('https');

const token = process.argv[2] || process.env.GITHUB_TOKEN || '';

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

const targetRepos = [
  // AI-Agents & Workflows
  { repo: 'mountopjh/three-role-orchestrator', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'mountopjh/automation', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'mountopjh/workflow', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'mountopjh/Agents.md', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'mountopjh/RulsForMe', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'mountopjh/human_workflow', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'multica-ai/andrej-karpathy-skills', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'github/spec-kit', listId: 'UL_kwDOC4z8k84Ahdk_' },
  { repo: 'Nagi-ovo/voyager', listId: 'UL_kwDOC4z8k84Ahdk_' },

  // FinTech & Flow Intelligence
  { repo: 'mountopjh/jianxiaohe_workflow', listId: 'UL_kwDOC4z8k84AhdlG' },
  { repo: 'mountopjh/jixiaohe2026', listId: 'UL_kwDOC4z8k84AhdlG' },
  { repo: 'mountopjh/WPS_jixiaohe', listId: 'UL_kwDOC4z8k84AhdlG' },
  { repo: 'mountopjh/CPBank-2026', listId: 'UL_kwDOC4z8k84AhdlG' },
  { repo: 'CMTSA/fund-flow-analysis', listId: 'UL_kwDOC4z8k84AhdlG' },

  // Desktop Tools & Portals
  { repo: 'mountopjh/jinghe', listId: 'UL_kwDOC4z8k84AhdlK' },
  { repo: 'mountopjh/wechat-file-sync', listId: 'UL_kwDOC4z8k84AhdlK' },
  { repo: 'mountopjh/Htmlbl', listId: 'UL_kwDOC4z8k84AhdlK' },

  // Coze Ecosystem & Quant
  { repo: 'mountopjh/Kiro_kezhuanzhai', listId: 'UL_kwDOC4z8k84AhdlQ' },
  { repo: 'Hammer1/cozeworkflows', listId: 'UL_kwDOC4z8k84AhdlQ' },
  { repo: 'zprial/cozeworkflows', listId: 'UL_kwDOC4z8k84AhdlQ' },
  { repo: 'Narrator-AI/Narrator-AI-Master-Coze', listId: 'UL_kwDOC4z8k84AhdlQ' },
  { repo: 'xdimtech/coze-workflow-example', listId: 'UL_kwDOC4z8k84AhdlQ' }
];

async function main() {
  console.log('Fetching repository IDs and starring/adding to lists...');
  for (const item of targetRepos) {
    const [owner, name] = item.repo.split('/');
    
    // Query repository ID
    const repoQuery = `
      query($owner: String!, $name: String!) {
        repository(owner: $owner, name: $name) {
          id
          viewerHasStarred
        }
      }
    `;
    const repoRes = await graphqlRequest(repoQuery, { owner, name });
    const repoData = repoRes.data?.repository;
    if (!repoData) {
      console.log(`❌ Could not fetch repo: ${item.repo}`);
      continue;
    }

    const repoId = repoData.id;
    
    // Ensure repo is starred
    if (!repoData.viewerHasStarred) {
      const starMutation = `
        mutation($starrableId: ID!) {
          addStar(input: { starrableId: $starrableId }) {
            starrable { id }
          }
        }
      `;
      await graphqlRequest(starMutation, { starrableId: repoId });
      console.log(`  ⭐ Starred ${item.repo}`);
    }

    // Mutation to add repository to user list
    // In GitHub GraphQL API, adding to a user list is done via:
    // mutation { addListEntry(input: { listId: "...", itemId: "..." }) } or updateUserList
    // Let's test `addListEntry` or `updateUserList` or `addStarListEntry`
    const listMutation = `
      mutation($listId: ID!, $itemId: ID!) {
        addListEntry(input: { listId: $listId, itemId: $itemId }) {
          userList { id name }
        }
      }
    `;
    const listRes = await graphqlRequest(listMutation, { listId: item.listId, itemId: repoId });
    if (listRes.errors) {
      // try alternative mutation name if addListEntry fails
      const altMutation = `
        mutation($listId: ID!, $itemId: ID!) {
          addStarListEntry(input: { listId: $listId, itemId: $itemId }) {
            clientMutationId
          }
        }
      `;
      const altRes = await graphqlRequest(altMutation, { listId: item.listId, itemId: repoId });
      if (altRes.errors) {
        console.log(`❌ List add failed for ${item.repo}:`, JSON.stringify(listRes.errors || altRes.errors));
      } else {
        console.log(`  ✅ Added ${item.repo} to list`);
      }
    } else {
      console.log(`  ✅ Added ${item.repo} to list`);
    }
  }
}

main();
