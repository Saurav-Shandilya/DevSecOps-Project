const test = require('node:test');
const assert = require('node:assert/strict');
const descriptor = require('./package.json');
const lock = require('./package-lock.json');
test('locks lodash within the supported major range', () => {
  const package = lock.packages['node_modules/lodash'];
  assert.equal(lock.packages[''].dependencies.lodash, descriptor.dependencies.lodash);
  assert.match(package.version, /^4\.\d+\.\d+$/);
  assert.equal(package.resolved, `https://registry.npmjs.org/lodash/-/lodash-${package.version}.tgz`);
  assert.match(package.integrity, /^sha512-[A-Za-z0-9+/]+=*$/);
});
