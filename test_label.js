// node test_label.js : the replay page must not show what happens after the touch
const assert = require('assert');
const src = require('fs').readFileSync(__dirname + '/label.html', 'utf8');
const m = src.match(/\/\/ <pure>([\s\S]*?)\/\/ <\/pure>/);
assert(m, 'no <pure> block in label.html');
const { pendingAt, viewCandle, seenUpto, outcome } = new Function(m[1] + 'return { pendingAt, viewCandle, seenUpto, outcome };')();

// bar 2 rallies into a short level at 120, spikes to 150, closes back at 90
const c = { id: 'x', c: [[100, 105, 95, 100], [130, 130, 100, 100], [100, 150, 80, 90], [90, 92, 20, 30]],
            setups: [[2, 1, 'short', 130], [2, 0, 'short', 120]] };

// undecided: nearest level to the open comes first, candle stops at the touch
assert.deepStrictEqual(pendingAt(c, 2, {}).map(s => s[3]), [120, 130]);
assert.deepStrictEqual(viewCandle(c, 2, 2, {}), [100, 120, 100, 120]);
assert.strictEqual(seenUpto(c, 2, {}), 1);
// first decided: price runs on to the second level only
assert.deepStrictEqual(viewCandle(c, 2, 2, { 'x-0': {} }), [100, 130, 100, 130]);
// both decided: the whole candle
assert.deepStrictEqual(viewCandle(c, 2, 2, { 'x-0': {}, 'x-1': {} }), c.c[2]);
assert.strictEqual(seenUpto(c, 2, { 'x-0': {}, 'x-1': {} }), 2);
// earlier candles are always whole
assert.deepStrictEqual(viewCandle(c, 1, 2, {}), c.c[1]);

// a limit fill can be stopped on its own candle; a fill at the close cannot
const t = { direction: 'short', entry: 90, stop: 140, retraceBar: 2 };
assert.strictEqual(outcome(c, t, 3).result, 'stop');
assert.strictEqual(outcome(c, { ...t, fill: 'close' }, 3).result, 'tp');
console.log('label page ok');
