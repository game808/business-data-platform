"""删除完全未被引用的 CSS 类规则（带动态类名保护）。

判定一个类名"未被引用"必须同时满足：
1) 该完整类名没有出现在任何 HTML / JS / TS / TSX 源码里；
2) 不存在可能拼接出它的动态前缀，例如 `business-${type}`、`'state-' + value`。

只删除选择器里所有类都判定为未引用的规则；含标签、属性选择器或伪类的规则一律保留。
"""
import re
import sys
from pathlib import Path

SOURCE_GLOBS = [('web', '*.html'), ('web', '*.js'), ('frontend-next/src', '*.tsx'), ('frontend-next/src', '*.ts')]


def source_text():
    parts = []
    for folder, pattern in SOURCE_GLOBS:
        for path in Path(folder).rglob(pattern):
            if 'node_modules' in str(path):
                continue
            parts.append(path.read_text(errors='ignore'))
    return '\n'.join(parts)


def dynamic_prefixes(text):
    prefixes = set()
    for match in re.finditer(r'([A-Za-z][\w-]*?)\$\{', text):
        prefixes.add(match.group(1))
    for match in re.finditer(r"['\"]([A-Za-z][\w-]*?-)['\"]\s*\+", text):
        prefixes.add(match.group(1))
    return prefixes


def rules_of(text):
    out, index = [], 0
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
        out.append((head.strip(), text[index:cursor + 1], text[brace + 1:cursor], index, cursor + 1))
        index = cursor + 1
    return out


def is_dead(selector, text, prefixes):
    if not selector or selector.startswith('@'):
        return False
    for part in selector.split(','):
        part = part.strip()
        classes = re.findall(r'\.([A-Za-z][\w-]{2,})', part)
        if not classes:
            return False
        leftover = re.sub(r'\.[A-Za-z][\w-]{2,}', '', part)
        if re.search(r'[#\[\]:>+~]', leftover):
            return False
        for name in classes:
            if name in text:
                return False
            if any(name.startswith(prefix) and len(prefix) >= 4 for prefix in prefixes):
                return False
    return True


def main(files):
    text = source_text()
    prefixes = dynamic_prefixes(text)
    removed_rules = removed_lines = 0
    for name in files:
        path = Path(name)
        original = path.read_text()
        rules = rules_of(original)
        keep, cursor = [], 0
        for selector, block, body, start, end in rules:
            if not selector.startswith('@') and is_dead(selector, text, prefixes):
                keep.append(original[cursor:start])
                cursor = end
                removed_rules += 1
                removed_lines += block.count('\n') or 1
        keep.append(original[cursor:])
        cleaned = ''.join(keep)
        if cleaned != original:
            path.write_text(cleaned)
        before, after = len(original.splitlines()), len(cleaned.splitlines())
        print(f'{path.name}: 删除 {removed_rules and ""}{before - after} 行（{before} → {after}）')
    print(f'合计删除 {removed_rules} 条未引用规则，约 {removed_lines} 行')


if __name__ == '__main__':
    main(sys.argv[1:])
