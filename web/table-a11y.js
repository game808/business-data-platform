/* 数据表的可访问性增强：背景：
   - 滚动容器（.table-scroll）需要 tabindex 才能被键盘滚动（WCAG 2.1.1）；
   - 表格需要可访问名称（aria-label 或 caption），否则屏幕阅读器无法区分（WCAG 1.3.1/2.4.6）；
   - 表头需要 scope="col"（WCAG 1.3.1）。
   该脚本由全部旧模块页面共用，避免每个页面各写一份。动态插入的表格通过
   MutationObserver 补齐，因此不需要在渲染函数里重复设置。 */
(function () {
  const MAX_LABEL = 60;

  function textOf(node) {
    return (node && node.textContent ? node.textContent : '').replace(/\s+/g, ' ').trim().slice(0, MAX_LABEL);
  }

  function labelFor(element) {
    const region = element.closest('[aria-label]') || element.closest('.report-section, .card, section, main');
    if (!region) return '';
    const explicit = region.getAttribute('aria-label');
    if (explicit) return explicit.trim().slice(0, MAX_LABEL);
    const heading = region.querySelector('h1, h2, h3, h4, .dash-group-title');
    return textOf(heading);
  }

  function enhanceTable(table) {
    if (table.dataset.a11y === '1') return;
    table.dataset.a11y = '1';
    if (!table.hasAttribute('aria-label') && !table.querySelector('caption')) {
      const label = labelFor(table);
      if (label) table.setAttribute('aria-label', label);
    }
    table.querySelectorAll('th').forEach((header) => {
      if (!header.getAttribute('scope')) header.setAttribute('scope', 'col');
    });
  }

  function enhanceScrollRegion(box) {
    if (!box.hasAttribute('tabindex')) box.setAttribute('tabindex', '0');
    if (!box.hasAttribute('role')) box.setAttribute('role', 'region');
    if (!box.hasAttribute('aria-label')) {
      const label = labelFor(box);
      box.setAttribute('aria-label', label ? label + '（可滚动）' : '数据表（可滚动）');
    }
  }

  function enhance(root) {
    if (!root || root.nodeType !== 1 || root.dataset.a11y === 'done') return;
    root.dataset.a11y = 'done';
    if (root.matches && root.matches('table')) enhanceTable(root);
    if (root.matches && root.matches('.table-scroll')) enhanceScrollRegion(root);
    root.querySelectorAll ? root.querySelectorAll('table').forEach(enhanceTable) : null;
    root.querySelectorAll ? root.querySelectorAll('.table-scroll').forEach(enhanceScrollRegion) : null;
  }

  enhance(document.documentElement);

  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node.nodeType === 1) enhance(node);
      }
    }
  }).observe(document.body, { childList: true, subtree: true });
})();
