/**
 * 一键批量更新 GitHub 仓库的 Description 与 Topics
 * 使用说明：
 * 1. 在 GitHub 创建一个拥有 repo 权限的 Personal Access Token (PAT)
 *    地址: https://github.com/settings/tokens
 * 2. 运行: node update_github_metadata.js <YOUR_GITHUB_TOKEN>
 */

const https = require('https');
const fs = require('fs');
const path = require('path');

const token = process.argv[2] || process.env.GITHUB_TOKEN;

if (!token) {
  console.log('------------------------------------------------------------');
  console.log('【使用提示】: 请提供 GitHub Token 执行一键同步！');
  console.log('命令格式: node update_github_metadata.js ghp_xxxxxxxxxxxxxxxxxxxx');
  console.log('或设置环境变量: set GITHUB_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx');
  console.log('------------------------------------------------------------');
  process.exit(1);
}

const configPath = path.join(__dirname, 'REPOS_OPTIMIZATION_CONFIG.json');
const repos = JSON.parse(fs.readFileSync(configPath, 'utf-8'));

function githubRequest(url, method, data) {
  return new Promise((resolve, reject) => {
    const urlObj = new URL(url);
    const bodyStr = data ? JSON.stringify(data) : '';
    const options = {
      hostname: urlObj.hostname,
      path: urlObj.pathname,
      method: method,
      headers: {
        'User-Agent': 'mountopjh-GitHub-Optimizer',
        'Authorization': `Bearer ${token}`,
        'Accept': 'application/vnd.github.v3+json',
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(bodyStr)
      }
    };

    const req = https.request(options, (res) => {
      let resData = '';
      res.on('data', chunk => resData += chunk);
      res.on('end', () => {
        try {
          resolve({ status: res.statusCode, body: JSON.parse(resData) });
        } catch (e) {
          resolve({ status: res.statusCode, raw: resData });
        }
      });
    });

    req.on('error', (err) => reject(err));
    if (bodyStr) req.write(bodyStr);
    req.end();
  });
}

async function run() {
  console.log(`🚀 开始批量优化 mountopjh 的 ${repos.length} 个仓库元数据...\n`);

  for (const item of repos) {
    const repoName = item.repo;
    console.log(`▶ 正在更新 [${repoName}]...`);

    // 1. 更新 Description
    const repoUrl = `https://api.github.com/repos/mountopjh/${repoName}`;
    const patchRes = await githubRequest(repoUrl, 'PATCH', {
      description: item.suggested_description
    });

    if (patchRes.status >= 200 && patchRes.status < 300) {
      console.log(`  ✅ 描述已更新: ${item.suggested_description}`);
    } else {
      console.log(`  ❌ 描述更新失败 (${patchRes.status}):`, patchRes.body?.message || patchRes.body);
    }

    // 2. 更新 Topics
    const topicsUrl = `https://api.github.com/repos/mountopjh/${repoName}/topics`;
    const topicsRes = await githubRequest(topicsUrl, 'PUT', {
      names: item.suggested_topics
    });

    if (topicsRes.status >= 200 && topicsRes.status < 300) {
      console.log(`  ✅ 标签 Topics 已更新: [${item.suggested_topics.join(', ')}]`);
    } else {
      console.log(`  ❌ 标签 Topics 更新失败 (${topicsRes.status}):`, topicsRes.body?.message || topicsRes.body);
    }

    console.log('');
  }

  console.log('🎉 全部更新完成！请前往 GitHub 个人主页刷新查看效果。');
}

run();
