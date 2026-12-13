const test = require('node:test')
const assert = require('node:assert/strict')
const {buildRange, rangePosition, decide, ACTION, MAX_BINS_PER_POSITION} = require('./strategy')
test('both bin endpoints are in range', () => {
  const range = buildRange(10, 2, 4)
  for (const activeBinId of [8, 14]) assert.equal(rangePosition({...range, activeBinId}), 'in')
})
test('range includes active bin when checking limits', () => {
  assert.throws(() => buildRange(10, MAX_BINS_PER_POSITION, 0))
})
test('downside exit wins over rebalance', () => {
  const state = {activeBinId: 20, lowerBinId: 1, upperBinId: 10, depositValueUsd: 100, positionValueUsd: 80}
  const cfg = {autoRebalance: {enabled: true}, stopLoss: {enabled: true, triggerPct: -0.1}}
  assert.equal(decide(state, cfg, 1000).action, ACTION.STOP_LOSS)
})
