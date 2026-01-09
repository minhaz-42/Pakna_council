import fs from 'fs';
import path from 'path';

function walk(dir){
  const files = [];
  for (const name of fs.readdirSync(dir)){
    const p = path.join(dir,name);
    const st = fs.statSync(p);
    if (st.isDirectory()) files.push(...walk(p));
    else if (/\.(ts|tsx|js|jsx|mjs)$/.test(name)) files.push(p);
  }
  return files;
}

const root = path.resolve('./frontend/src');
const files = walk(root);
let badFiles = [];
for(const f of files){
  const txt = fs.readFileSync(f,'utf8');
  if (txt.includes('useCouncilStore')){
    // check for import { useCouncilStore } or import * as .. or import useCouncilStore from
    const importRegex = /import\s+\{?\s*useCouncilStore\s*\}?\s+from\s+["'][\.\/\w\-]+["']/;
    if (!importRegex.test(txt)) badFiles.push(f);
  }
}

if (badFiles.length === 0){
  console.log('All files that reference useCouncilStore import it properly.');
} else {
  console.log('Files referencing useCouncilStore WITHOUT importing it:');
  console.log(badFiles.join('\n'));
}
