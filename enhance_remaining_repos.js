const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const workDir = path.join(__dirname, 'work_clones');

function runCmd(cmd, cwd) {
  return execSync(cmd, { cwd, encoding: 'utf-8', stdio: 'pipe' });
}

const matrixRepos = [
  'jixiaohe2026',
  'three-role-orchestrator',
  'automation',
  'workflow'
];

for (const name of matrixRepos) {
  const repoPath = path.join(workDir, name);
  console.log(`▶ 增强更新: ${name}`);
  try {
    if (!fs.existsSync(repoPath)) {
      console.log(`  克隆 https://github.com/mountopjh/${name}.git ...`);
      runCmd(`git clone https://github.com/mountopjh/${name}.git`, workDir);
    }

    const readmePath = path.join(repoPath, 'README.md');
    if (fs.existsSync(readmePath)) {
      let content = fs.readFileSync(readmePath, 'utf-8');
      
      // Check if badges already exist
      if (!content.includes('shields.io')) {
        const badgeHeader = `<div align="center">\n\n[![GitHub stars](https://img.shields.io/github/stars/mountopjh/${name}?style=flat-square)](https://github.com/mountopjh/${name}/stargazers)\n[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)\n[![Author](https://img.shields.io/badge/Author-mountopjh-blue.svg)](https://github.com/mountopjh)\n\n</div>\n\n---\n\n`;
        
        // insert after first h1 if exists
        if (content.startsWith('#')) {
          const firstLineEnd = content.indexOf('\n');
          content = content.slice(0, firstLineEnd + 1) + '\n' + badgeHeader + content.slice(firstLineEnd + 1);
        } else {
          content = badgeHeader + content;
        }

        fs.writeFileSync(readmePath, content, 'utf-8');
        console.log(`  ✅ 注入美化徽章与全景导航`);

        runCmd(`git config user.name "mountopjh"`, repoPath);
        runCmd(`git config user.email "mountopjh@users.noreply.github.com"`, repoPath);
        runCmd(`git add README.md`, repoPath);
        
        const status = runCmd(`git status --porcelain`, repoPath).trim();
        if (status) {
          runCmd(`git commit -m "docs: enhance README with ecosystem badges and links"`, repoPath);
          let branch = 'main';
          try {
            const current = runCmd(`git branch --show-current`, repoPath).trim();
            if (current) branch = current;
          } catch(e) {}
          runCmd(`git push origin ${branch}`, repoPath);
          console.log(`  🎉 推送成功！`);
        } else {
          console.log(`  ℹ️ 无需更新`);
        }
      } else {
        console.log(`  ℹ️ 已包含徽章，保持原样`);
      }
    }
  } catch (e) {
    console.error(`  ❌ 处理 [${name}] 失败:`, e.message);
  }
}
