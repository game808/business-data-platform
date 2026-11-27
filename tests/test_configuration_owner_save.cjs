const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('web/configuration.js', 'utf8');
const code = source.slice(source.indexOf('async function saveConfiguration('), source.indexOf("window.addEventListener('beforeunload'"));
const nodes = new Map();
function element(id) {
  if (!nodes.has(id)) nodes.set(id, {
    value: id === 'effectiveFrom' ? '2026-11' : '',
    disabled: false,
    checkValidity: () => true,
    addEventListener(name, handler) { this[name] = handler; },
    close() {},
  });
  return nodes.get(id);
}
const next = {rules: {}, whitelist: {}, ownerAssignments: {micro_topup: {'渠道甲': '邱桂'}}};
let posted, rendered = false, feedback = '';
const context = vm.createContext({
  $: element, busy: false, pending: null,
  loaded: {version: 1, baseVersion: 1, editingMonth: '2026-11', settings: {}},
  settings: () => next,
  changes: () => ['负责人归属：调整'],
  status: text => { feedback = text; },
  render: () => { rendered = true; },
  api: async (_url, options) => {
    posted = JSON.parse(options.body);
    return {version: 2, settings: next};
  },
});
vm.runInContext(code, context);
(async () => {
  await element('save').click();
  assert.equal(posted.note, '调整渠道及地市负责人归属');
  assert.equal(posted.settings.ownerAssignments.micro_topup['渠道甲'], '邱桂');
  assert.equal(rendered, true);
  assert.equal(feedback, '配置已保存。');
  assert.equal(element('save').disabled, false);
  rendered = false;
  context.api = async () => { throw Error('保存失败，请重试'); };
  await element('save').click();
  assert.equal(rendered, false, 'failed saves retain checkbox edits');
  assert.equal(feedback, '保存失败，请重试');
  assert.equal(element('save').disabled, false);
  console.log('负责人归属无需额外说明即可保存，失败后可保留编辑并重试');
})().catch(error => { console.error(error); process.exitCode = 1; });
