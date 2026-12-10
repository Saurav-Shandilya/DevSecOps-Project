const { mkdirSync, writeFileSync } = require('node:fs');
const output = require('./settings.json');
if (output.entries !== 3) throw new Error('Build requires a manifest with exactly 3 entries');
mkdirSync('dist', { recursive: true });
writeFileSync('dist/index.html', '<!doctype html><title>DevSecOps example</title><h1>Verified build</h1>');
console.log('Wrote dist/index.html');
