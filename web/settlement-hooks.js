'use strict';
// Named phases replace function reassignment. Priority is explicit, independent of registration order.
const settlementHooks = (() => {
  const phases = new Map();
  return Object.freeze({
    register(phase, name, priority, run) {
      if (typeof run !== 'function') throw Error('Invalid settlement hook: '+name);
      const hooks = phases.get(phase) || [];
      if (hooks.some(h => h.name === name)) throw Error('Duplicate settlement hook: '+name);
      hooks.push({name, priority, run});
      hooks.sort((a,b) => a.priority-b.priority || a.name.localeCompare(b.name));
      phases.set(phase, hooks);
    },
    run(phase, ...args) { for (const hook of phases.get(phase) || []) hook.run(...args); }
  });
})();
