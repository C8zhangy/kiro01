const { execSync } = require('child_process');
const fs = require('fs');
const path = require('path');

const baseDir = 'g:\\60 AllProgram';
const entries = fs.readdirSync(baseDir);

console.log('Scanning directories in:', baseDir);

for (const entry of entries) {
  const fullPath = path.join(baseDir, entry);
  try {
    const stat = fs.statSync(fullPath);
    if (stat.isDirectory()) {
      const gitDir = path.join(fullPath, '.git');
      if (fs.existsSync(gitDir)) {
        try {
          const remoteUrl = execSync('git config --get remote.origin.url', { cwd: fullPath, encoding: 'utf-8' }).trim();
          console.log(`[GIT REPO] "${entry}" -> ${remoteUrl}`);
        } catch (e) {
          console.log(`[GIT NO REMOTE] "${entry}"`);
        }
      }
    }
  } catch (e) {}
}
