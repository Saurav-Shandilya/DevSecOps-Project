const test = require('node:test');
const assert = require('node:assert/strict');
const { total } = require('./calculator.js');
test('total includes the service fee', () => assert.equal(total(19, 23), 42));
test('total preserves an amount without fees', () => assert.equal(total(19, 0), 19));
