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

// 4 Target Lists mapping
const listMapping = {
  'AI-Agents & Workflows': 'UL_kwDOC4z8k84Ahdk_',
  'FinTech & Flow Intelligence': 'UL_kwDOC4z8k84AhdlG',
  'Desktop Tools & Portals': 'UL_kwDOC4z8k84AhdlK',
  'Coze Ecosystem & Quant': 'UL_kwDOC4z8k84AhdlQ'
};

const repoAssignments = [
  // 🤖 AI-Agents & Workflows (9)
  { repo: 'mountopjh/three-role-orchestrator', listName: 'AI-Agents & Workflows' },
  { repo: 'mountopjh/automation', listName: 'AI-Agents & Workflows' },
  { repo: 'mountopjh/workflow', listName: 'AI-Agents & Workflows' },
  { repo: 'mountopjh/Agents.md', listName: 'AI-Agents & Workflows' },
  { repo: 'mountopjh/RulsForMe', listName: 'AI-Agents & Workflows' },
  { repo: 'mountopjh/human_workflow', listName: 'AI-Agents & Workflows' },
  { repo: 'multica-ai/andrej-karpathy-skills', listName: 'AI-Agents & Workflows' },
  { repo: 'github/spec-kit', listName: 'AI-Agents & Workflows' },
  { repo: 'Nagi-ovo/voyager', listName: 'AI-Agents & Workflows' },

  // 💼 FinTech & Flow Intelligence (5)
  { repo: 'mountopjh/jianxiaohe_workflow', listName: 'FinTech & Flow Intelligence' },
  { repo: 'mountopjh/jixiaohe2026', listName: 'FinTech & Flow Intelligence' },
  { repo: 'mountopjh/WPS_jixiaohe', listName: 'FinTech & Flow Intelligence' },
  { repo: 'mountopjh/CPBank-2026', listName: 'FinTech & Flow Intelligence' },
  { repo: 'CMTSA/fund-flow-analysis', listName: 'FinTech & Flow Intelligence' },

  // 🛠️ Desktop Tools & Portals (3)
  { repo: 'mountopjh/jinghe', listName: 'Desktop Tools & Portals' },
  { repo: 'mountopjh/wechat-file-sync', listName: 'Desktop Tools & Portals' },
  { repo: 'mountopjh/Htmlbl', listName: 'Desktop Tools & Portals' },

  // ⚡ Coze Ecosystem & Quant (5)
  { repo: 'mountopjh/Kiro_kezhuanzhai', listName: 'Coze Ecosystem & Quant' },
  { repo: 'Hammer1/cozeworkflows', listName: 'Coze Ecosystem & Quant' },
  { repo: 'zprial/cozeworkflows', listName: 'Coze Ecosystem & Quant' },
  { repo: 'Narrator-AI/Narrator-AI-Master-Coze', listName: 'Coze Ecosystem & Quant' },
  { repo: 'xdimtech/coze-workflow-example', listName: 'Coze Ecosystem & Quant' }
];

async function run() {
  console.log('🚀 开始通过 GitHub GraphQL API 批量向 Lists 归档仓库...\n');

  for (const item of repoAssignments) {
    const [owner, name] = item.repo.split('/');
    const listId = listMapping[item.listName];

    // 1. 获取 Repository ID 和 Star 状态
    const getRepoQuery = `
      query($owner: String!, $name: String!) {
        repository(owner: $owner, name: $name) {
          id
          viewerHasStarred
        }
      }
    `;

    const repoRes = await graphqlRequest(getRepoQuery, { owner, name });
    const repoData = repoRes.data?.repository;

    if (!repoData) {
      console.log(`❌ 无法查找到仓库: ${item.repo}`);
      continue;
    }

    const repoId = repoData.id;

    // 2. 如果未 Star，则先 Add Star
    if (!repoData.viewerHasStarred) {
      const addStarMutation = `
        mutation($starrableId: ID!) {
          addStar(input: { starrableId: $starrableId }) {
            starrable { id }
          }
        }
      `;
      await graphqlRequest(addStarMutation, { starrableId: repoId });
      console.log(`  ⭐ 已点赞 Star: ${item.repo}`);
    }

    // 3. 将仓库分配至指定 List (updateUserListsForItem)
    const updateListsMutation = `
      mutation($itemId: ID!, $listIds: [ID!]!) {
        updateUserListsForItem(input: { itemId: $itemId, listIds: $listIds }) {
          clientMutationId
        }
      }
    `;

    const updateRes = await graphqlRequest(updateListsMutation, {
      itemId: repoId,
      listIds: [listId]
    });

    if (updateRes.errors) {
      console.log(`  ❌ 分配 [${item.repo}] 到 [${item.listName}] 失败:`, updateRes.errors[0].message);
    } else {
      console.log(`  ✅ [${item.repo}] 成功添加至 📁 [${item.listName}]`);
    }
  }

  // 4. 验证最新 Lists 状态
  console.log('\n========================================');
  console.log('📊 正在验证最终 GitHub Lists 归档状态...\n');

  const verifyQuery = `
    query {
      viewer {
        login
        lists(first: 10) {
          nodes {
            name
            description
            items(first: 30) {
              totalCount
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

  const verifyRes = await graphqlRequest(verifyQuery);
  const lists = verifyRes.data?.viewer?.lists?.nodes || [];

  for (const l of lists) {
    console.log(`📂 List: ${l.name} (${l.items?.totalCount || 0} 个仓库)`);
    console.log(`   描述: ${l.description}`);
    const itemNames = (l.items?.nodes || []).map(n => n.nameWithOwner).join(', ');
    console.log(`   收录: [ ${itemNames} ]\n`);
  }

  console.log('🎉 GitHub Lists 整理全量完成！请刷新 GitHub 查看：https://github.com/mountopjh?tab=stars');
}

run();
