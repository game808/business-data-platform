import re
import unittest
from pathlib import Path


class DesignTokenTests(unittest.TestCase):
    def test_font_glow_and_shared_icon_references(self):
        from xml.etree import ElementTree as ET
        root = Path('web')
        theme = (root/'ui-tokens.css').read_text()
        self.assertIn('--font-sans:',(root/'ui-tokens.css').read_text())
        self.assertIn('"Microsoft YaHei"',(root/'ui-tokens.css').read_text())
        self.assertEqual(theme.count('--bg-glow:'),2)
        icons = ET.fromstring((root/'icons.svg').read_text())
        ids = {node.attrib['id'] for node in icons if 'id' in node.attrib}
        self.assertTrue({'icon-plus','icon-minus','icon-chevron','icon-rights','icon-qinghai','icon-micro','icon-manager','icon-calendar','icon-arrow-right'} <= ids)
        for name in ['rights-workspace.html','dashboard.js','settlement.html','settlement-layout.js','settlement-enhancements.js']:
            refs = re.findall(r'/icons\.svg#([\w-]+)',(root/name).read_text())
            self.assertTrue(set(refs) <= ids,name)
        for name in ['dashboard.css','settlement.css','settlement-prices.html','settlement-statements.html']:
            source = (root/name).read_text()
            self.assertIn('var(--font-sans)',source)
            self.assertNotRegex(source,r'font(?:-family)?:[^;{}]*system-ui',name)

    def test_radius_roles_match_across_dashboard_and_settlement(self):
        tokens = Path('web/ui-tokens.css').read_text()
        shared = Path('web/theme.css').read_text()
        for role, radius in [('card', 'md'), ('button', 'sm'), ('dialog', 'lg')]:
            self.assertIn(f'--{role}-radius:var(--radius-{radius})', tokens)
            self.assertIn(f'border-radius:var(--{role}-radius)', shared)
        self.assertIn('#rightsDocumentPreview{', shared)
        for path in Path('web').iterdir():
            if path.suffix in {'.css','.html','.js'}:
                self.assertNotRegex(path.read_text(),r'border-radius:\s*\d+px',path.name)

    def test_both_themes_keep_primary_text_and_brand_buttons_readable(self):
        source = Path('web/ui-tokens.css').read_text()
        def declarations(block):
            return dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', block))
        base = {}
        for block in re.findall(r'^:root\s*\{([^}]+)', source, re.M):
            base.update(declarations(block))
        dark = {**base, **declarations(re.search(r':root\[data-theme="dark"\]\s*\{([^}]+)', source)[1])}
        def resolve(tokens, name):
            value = tokens['--' + name]
            while value.startswith('var(--'):
                value = tokens[value[4:-1]]
            return value
        def luminance(color):
            rgb = [int(color[i:i+2],16)/255 for i in (1,3,5)]
            values = [v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4 for v in rgb]
            return sum(v*w for v,w in zip(values,(.2126,.7152,.0722)))
        for tokens in [base,dark]:
            rising = resolve(tokens, 'trend-up')
            falling = resolve(tokens, 'trend-down')
            self.assertGreater(int(rising[1:3], 16), int(rising[3:5], 16))
            self.assertGreater(int(falling[3:5], 16), int(falling[1:3], 16))
            def contrast(foreground, background):
                light, shade = sorted((luminance(resolve(tokens, foreground)), luminance(resolve(tokens, background))), reverse=True)
                return (light + .05) / (shade + .05)
            for foreground, background in [
                ('ink', 'paper'), ('ink', 'canvas'), ('ink', 'table-row-alt'), ('on-brand', 'brand'),
                ('danger', 'danger-soft'), ('success', 'success-soft'), ('button-primary-text', 'button-primary-bg'),
                ('warning-text', 'warning-bg'), ('trend-up', 'trend-up-bg'), ('trend-down', 'trend-down-bg'),
                ('trend-neutral', 'trend-neutral-bg'), ('tooltip-text', 'tooltip-bg'), ('notice-text', 'notice-bg'),
            ]:
                self.assertGreaterEqual(contrast(foreground, background), 4.5, (foreground, background))
            for surface in ['paper', 'canvas', 'subtle']:
                self.assertGreaterEqual(contrast('focus-ring', surface), 3, surface)
        self.assertEqual(base['--document-paper'],dark['--document-paper'])

    def test_zebra_rows_are_theme_aware_and_do_not_style_nested_descendants(self):
        css = Path('web/dashboard.css').read_text()
        stripes = re.findall(r'([^{}]+nth-child\(even\)[^{}]+)\{([^}]+)\}', css)
        self.assertTrue(stripes)
        for selector, declarations in stripes:
            self.assertIn('background:var(--table-row-alt)',declarations)
            self.assertIn('> td',selector)
        self.assertNotIn('tbody tbody',css)
        self.assertIn('.refund-audit-over > td:first-child {border-inline-start-color:var(--refund-audit-over-color)}',css)
        self.assertIn('.refund-audit-pending > td:first-child {border-inline-start-color:var(--refund-audit-pending-color)}',css)

    def test_single_semantic_token_source(self):
        root = Path('web')
        tokens = (root/'ui-tokens.css').read_text()
        declarations = re.findall(r'(--[\w-]+)\s*:', tokens)
        for block in re.findall(r':root(?:\[data-theme="dark"\])?\s*\{([^}]+)', tokens):
            names = re.findall(r'(--[\w-]+)\s*:', block)
            self.assertEqual(len(names), len(set(names)))
        self.assertEqual(tokens.count('[data-theme='), 1)
        self.assertIn('color-scheme:light;', tokens)
        self.assertIn('color-scheme:dark;', tokens)
        for path in [*root.glob('*.css'), Path('frontend-next/src/styles.css')]:
            source = path.read_text()
            self.assertNotIn('prefers-color-scheme', source, path.name)
            self.assertNotIn('data-next-theme', source, path.name)
            if path.name != 'ui-tokens.css':
                self.assertNotIn('color-scheme:', source, path.name)
        for name in ['brand','brand-strong','brand-soft','danger','warning','success','ink','muted','line','paper','canvas','radius-sm','radius-md','radius-lg','shadow-1','shadow-2']:
            self.assertIn('--'+name, declarations)
        declared = set(declarations) | {'--heat','--mac-spring'}
        for path in root.iterdir():
            if path.suffix not in {'.css','.js','.html'}:
                continue
            source = path.read_text()
            self.assertNotRegex(source, r'--(?:green(?:-2|-soft)?|red|amber|theme-[\w-]+)(?![\w-])', path.name)
            self.assertTrue(set(re.findall(r'var\((--[\w-]+)', source)) <= declared, path.name)
            if path.name not in {'theme.css','ui-tokens.css'}:
                self.assertNotIn(':root {', source, path.name)
        for name in ['rights-workspace.html','settlement.html','settlement-prices.html','settlement-statements.html']:
            self.assertIn('href="/theme.css"', (root/name).read_text())

    def test_shared_ui_metrics_are_loaded_in_both_interfaces(self):
        tokens=Path('web/ui-tokens.css').read_text()
        self.assertIn('"./ui-tokens.css"',Path('web/theme.css').read_text())
        self.assertIn('@import "../../web/theme.css"',Path('frontend-next/src/styles.css').read_text())
        self.assertEqual(sum(p.read_text().count('--font-sans:') for p in [Path('web/theme.css'),Path('web/ui-tokens.css'),Path('web/next-module.css'),Path('frontend-next/src/styles.css')]),1)
        for role in ['control-height','control-compact','control-touch','text-title','text-section','text-body','text-meta']:
            self.assertIn('--'+role+':',tokens)
        self.assertEqual(set(re.findall(r'--text-[\w-]+:(\d+)px',tokens)), {'12','14','16','20','24','32'})
        self.assertEqual(set(re.findall(r'--weight-[\w-]+:(\d+)',tokens)), {'400','600'})
        self.assertIn('--control-height:40px', tokens)
        self.assertIn('--control-touch:44px', tokens)
        self.assertRegex(tokens, r'@media \(any-pointer:coarse\)\s*\{\s*:root \{ --control-height:var\(--control-touch\)')
        self.assertIn('min-block-size:var(--target-size)', Path('web/theme.css').read_text())

    def test_next_interface_uses_shared_tokens_only(self):
        root = Path('frontend-next/src')
        declared = set(re.findall(r'(--[\w-]+)\s*:', Path('web/ui-tokens.css').read_text()))
        sources = [*root.glob('*.css'), *root.glob('*.ts'), *root.glob('*.tsx'), *root.glob('components/*.tsx')]
        self.assertTrue(sources)
        for path in sources:
            if '.test.' in path.name:
                continue
            source = path.read_text()
            self.assertNotRegex(source, r'#[0-9a-fA-F]{3,8}\b', str(path))
            self.assertNotRegex(source, r'\b(?:rgba?|hsla?)\(\s*\d', str(path))
            runtime = {'--chart-duration', '--dashboard-sidebar-height'}
            self.assertTrue(set(re.findall(r'var\((--[\w-]+)', source)) - runtime <= declared, str(path))
        sheet = (root/'styles.css').read_text()
        self.assertIn('.profit-positive{color:var(--trend-up)}', sheet)
        self.assertIn('.profit-negative{color:var(--trend-down)}', sheet)
        self.assertIn('background:var(--warning-bg)', sheet)
        self.assertIn("'--avatar-fill'", Path('frontend-next/src/components/profile-settings.tsx').read_text())
