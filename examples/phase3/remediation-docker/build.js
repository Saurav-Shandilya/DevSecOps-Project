const { mkdirSync, writeFileSync } = require('node:fs');
mkdirSync('dist', { recursive: true });
writeFileSync('dist/index.html', '<!doctype html><title>DevSecOps example</title><h1>Verified build</h1>');
console.log('Wrote dist/index.html');
