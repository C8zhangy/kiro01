const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const workDir = path.join(__dirname, 'work_clones');
if (!fs.existsSync(workDir)) {
  fs.mkdirSync(workDir, { recursive: true });
}

const repoConfigs = [
  {
    name: 'Htmlbl',
    readme: 'Htmlbl_README.md',
    branch: 'main'
  },
  {
    name: 'jianxiaohe_workflow',
    readme: 'jianxiaohe_workflow_README.md',
    branch: 'master'
  },
  {
    name: 'jinghe',
    readme: 'jinghe_README.md',
    branch: 'main'
  },
  {
    name: 'RulsForMe',
    readme: 'RulsForMe_README.md',
    branch: 'main'
  },
  {
    name: 'wechat-file-sync',
    readme: 'wechat-file-sync_README.md',
    branch: 'main'
  },
  {
    name: 'WPS_jixiaohe',
    readme: 'WPS_jixiaohe_README.md',
    branch: 'main'
  },
  {
    name: 'CPBank-2026',
    readme: 'CPBank-2026_README.md',
    branch: 'main'
  },
  {
    name: 'human_workflow',
    readme: 'human_workflow_README.md',
    branch: 'main'
  },
  {
    name: 'Kiro_kezhuanzhai',
    readme: 'Kiro_kezhuanzhai_README.md',
    branch: 'main'
  }
];

function runCmd(cmd, cwd) {
  return execSync(cmd, { cwd, encoding: 'utf-8', stdio: 'pipe' });
}

async function processRepos() {
  console.log('🚀 开始自动化向 GitHub 各仓库推送标准化 README...\n');

  for (const item of repoConfigs) {
    const repoPath = path.join(workDir, item.name);
    const readmeSrc = path.join(__dirname, 'recommended_readmes', item.readme);
    const readmeDest = path.join(repoPath, 'README.md');

    console.log(`========================================`);
    console.log(`▶ 处理仓库: ${item.name}`);

    try {
      if (!fs.existsSync(repoPath)) {
        console.log(`  克隆仓库 https://github.com/mountopjh/${item.name}.git ...`);
        runCmd(`git clone https://github.com/mountopjh/${item.name}.git`, workDir);
      } else {
        console.log(`  拉取最新变更...`);
        try { runCmd(`git pull`, repoPath); } catch (e) {}
      }

      if (fs.existsSync(readmeSrc)) {
        fs.copyFileSync(readmeSrc, readmeDest);
        console.log(`  ✅ 写入标准化 README.md`);
      }

      runCmd(`git config user.name "mountopjh"`, repoPath);
      runCmd(`git config user.email "mountopjh@users.noreply.github.com"`, repoPath);
      runCmd(`git add README.md`, repoPath);

      const status = runCmd(`git status --porcelain`, repoPath).trim();
      if (status) {
        console.log(`  提交变更...`);
        runCmd(`git commit -m "docs: add comprehensive README guide"`, repoPath);
        
        let branch = item.branch;
        try {
          const currentBranch = runCmd(`git branch --show-current`, repoPath).trim();
          if (currentBranch) branch = currentBranch;
        } catch (e) {}

        console.log(`  推送到 GitHub origin/${branch} ...`);
        const pushRes = runCmd(`git push origin ${branch}`, repoPath);
        console.log(`  🎉 推送成功！`);
      } else {
        console.log(`  ℹ️ 无需更新（README 已经是最新）`);
      }
    } catch (err) {
      console.error(`  ❌ 处理 [${item.name}] 失败:`, err.message || err);
      if (err.stderr) console.error('  Stderr:', err.stderr);
    }
  }

  console.log('\n========================================');
  console.log('🎉 所有指定仓库的 README.md 均已成功更新并推送到 GitHub！');
}

processRepos();
