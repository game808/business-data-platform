// 共享可访问性脚本的回归：滚动区可聚焦、表格有名称、表头有 scope。
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');

function makeElement(tag, attrs = {}) {
  const element = {
    nodeType: 1,
    tagName: tag.toUpperCase(),
    dataset: {},
    attributes: new Map(Object.entries(attrs)),
    children: [],
    parent: null,
    textContent: attrs.text || '',
    matches(selector) {
      return selector.split(',').some((part) => {
        const name = part.trim();
        if (name.startsWith('.')) return (this.className || '').split(/\s+/).includes(name.slice(1));
        return this.tagName === name.toUpperCase();
      });
    },
    closest(selector) {
      let node = this;
      while (node) {
        if (node.matches && node.matches(selector)) return node;
        node = node.parent;
      }
      return null;
    },
    hasAttribute(name) { return this.attributes.has(name); },
    getAttribute(name) { return this.attributes.has(name) ? this.attributes.get(name) : null; },
    setAttribute(name, value) { this.attributes.set(name, String(value)); },
    querySelectorAll(selector) {
      const found = [];
      const walk = (node) => {
        for (const child of node.children) {
          if (child.matches && child.matches(selector)) found.push(child);
          walk(child);
        }
      };
      walk(this);
      return found;
    },
    querySelector(selector) { return this.querySelectorAll(selector)[0] || null; },
    append(child) { child.parent = this; this.children.push(child); return child; },
  };
  if (attrs.class) element.className = attrs.class;
  return element;
}

const documentElement = makeElement('html');
const body = makeElement('body');
documentElement.append(body);

const card = body.append(makeElement('section', { class: 'card', 'aria-label': '山西产品退费情况' }));
const heading = card.append(makeElement('h2', { text: '山西产品退费情况' }));
const scrollBox = card.append(makeElement('div', { class: 'table-scroll' }));
const table = scrollBox.append(makeElement('table'));
const thead = table.append(makeElement('thead'));
const row = thead.append(makeElement('tr'));
row.append(makeElement('th', { text: '月份' }));
row.append(makeElement('th', { text: '金额' }));

const observers = [];
const context = {
  document: {
    documentElement,
    body,
    querySelectorAll: (selector) => documentElement.querySelectorAll(selector),
  },
  MutationObserver: class {
    constructor(callback) { this.callback = callback; observers.push(this); }
    observe() {}
  },
};
context.window = context;
vm.createContext(context);
new vm.Script(fs.readFileSync(path.join(__dirname, '../web/table-a11y.js'), 'utf8')).runInContext(context);

assert.equal(scrollBox.getAttribute('tabindex'), '0', '滚动容器必须可聚焦（WCAG 2.1.1）');
assert.equal(scrollBox.getAttribute('role'), 'region', '滚动容器应有 region 角色');
assert.match(scrollBox.getAttribute('aria-label') || '', /退费/, '滚动容器应有可读名称');
assert.equal(table.getAttribute('aria-label'), '山西产品退费情况', '表格应有可访问名称');
assert.ok(table.dataset.a11y === '1', '表格应标记为已处理，避免重复增强');
for (const header of row.children) {
  assert.equal(header.getAttribute('scope'), 'col', '表头需要 scope="col"');
}

// 动态插入的表格也要被补齐
const lateCard = body.append(makeElement('section', { class: 'card', 'aria-label': '动态卡片' }));
const lateTable = lateCard.append(makeElement('div', { class: 'table-scroll' })).append(makeElement('table'));
lateTable.append(makeElement('thead')).append(makeElement('tr')).append(makeElement('th', { text: '期间' }));
const observer = observers[0];
observer.callback([{ addedNodes: [lateCard] }]);
assert.ok(lateTable.dataset.a11y === '1', '动态插入的表格应被增强');
assert.equal(lateCard.querySelector('.table-scroll').getAttribute('tabindex'), '0', '动态滚动容器也应可聚焦');

console.log('table a11y guards: scroll regions focusable, tables named, header scope passed.');
