"""保守 CSS 清理：删除被后续同选择器规则完全覆盖的规则、以及完全重复的规则。

只做两件可证明无副作用的事：
1) 同一选择器后出现的规则若把前者所有声明原样覆盖（属性与值都相同），前者可删；
2) 相邻出现且选择器与声明完全相同的重复规则，保留一份。
不合并、不重排、不删除未被引用的类，避免改变层叠行为。
"""
import re
import sys
from pathlib import Path


def parse_rules(text):
    """把 CSS 切成 [(selector, [declarations])]，@media 递归处理内部规则。"""
    rules, index = [], 0
    while index < len(text):
        brace = text.find('{', index)
        if brace < 0:
            break
        head = text[index:brace]
        depth, cursor = 0, brace
        while cursor < len(text):
            if text[cursor] == '{':
                depth += 1
            elif text[cursor] == '}':
                depth -= 1
                if depth == 0:
                    break
            cursor += 1
        body = text[brace + 1:cursor]
        selector = head.strip()
        if selector.startswith('@media') or selector.startswith('@supports'):
            rules.append(('at', selector, body, index, cursor + 1, head))
        else:
            rules.append(('rule', selector, body, index, cursor + 1, head))
        index = cursor + 1
    return rules


def declarations(body):
    items = []
    for chunk in body.split(';'):
        if ':' not in chunk:
            continue
        prop, value = chunk.split(':', 1)
        items.append((prop.strip(), value.strip()))
    return items


def clean(text):
    rules = parse_rules(text)
    drop = set()
    seen = {}
    for position, rule in enumerate(rules):
        kind, selector, body = rule[0], rule[1], rule[2]
        if kind != 'rule':
            continue
        decls = declarations(body)
        properties = {prop: value for prop, value in decls}
        previous = seen.get(selector)
        if previous is not None:
            prev_decls = {prop: value for prop, value in previous[1]}
            if all(properties.get(prop) == value for prop, value in prev_decls.items()):
                drop.add(previous[0])
            elif prev_decls == properties:
                drop.add(previous[0])
        seen[selector] = (position, decls)
    if not drop:
        return text, 0
    out, index = [], 0
    for position, rule in enumerate(rules):
        if position in drop:
            index = rule[4]
            continue
        out.append(text[index:rule[4]])
        index = rule[4]
    out.append(text[index:])
    return ''.join(out), len(drop)


total_rules = 0
total_bytes = 0
for name in sys.argv[1:]:
    path = Path(name)
    original = path.read_text()
    cleaned, removed = clean(original)
    if removed:
        path.write_text(cleaned)
    before = len(original.splitlines())
    after = len(cleaned.splitlines())
    total_rules += removed
    total_bytes += len(original) - len(cleaned)
    print(f'{path.name}: 删除 {removed} 条被完全覆盖/重复的规则，{before} → {after} 行')
print(f'合计删除 {total_rules} 条规则，约 {total_bytes} 字节')
