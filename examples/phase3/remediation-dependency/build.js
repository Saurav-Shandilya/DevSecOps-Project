const { mkdirSync, writeFileSync } = require('node:fs');
const locked = require('./package-lock.json').packages['node_modules/lodash'];
mkdirSync('dist', { recursive: true });
writeFileSync('dist/dependencies.json', JSON.stringify({ lodash: locked.version }));
