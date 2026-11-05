import re
import unittest
from pathlib import Path


class DesignTokenTests(unittest.TestCase):
    def test_font_glow_and_shared_icon_references(self):
        from xml.etree import ElementTree as ET
        root = Path('web')
        theme = (root/'theme.css').read_text()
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
        for name in ['dashboard.css','settlement.css']:
            css = (Path('web')/name).read_text()
            card = re.search(r'\.card\s*\{([^}]+)', css)[1]
            self.assertIn('border-radius:var(--radius-md)',card)
        css = Path('web/settlement.css').read_text()
        self.assertRegex(css, r'button,input,select,textarea\{[^}]*border-radius:var\(--radius-sm\)')
        self.assertRegex(css, r'dialog\{[^}]*border-radius:var\(--radius-lg\)')
        preview = Path('web/settlement-enhancements.js').read_text()
        self.assertRegex(preview,r'#rightsDocumentPreview\{[^}]*border-radius:var\(--radius-lg\)')
        for path in Path('web').iterdir():
            if path.suffix in {'.css','.html','.js'}:
                self.assertNotRegex(path.read_text(),r'border-radius:\s*\d+px',path.name)

    def test_both_themes_keep_primary_text_and_brand_buttons_readable(self):
        theme = Path('web/theme.css').read_text()
        blocks = re.findall(r':root\s*\{([^}]+)', theme)
        base = dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', blocks[0]))
        dark = {**base, **dict(re.findall(r'(--[\w-]+)\s*:\s*([^;]+);', blocks[1]))}
        def luminance(color):
            rgb = [int(color[i:i+2],16)/255 for i in (1,3,5)]
            values = [v/12.92 if v<=0.04045 else ((v+0.055)/1.055)**2.4 for v in rgb]
            return sum(v*w for v,w in zip(values,(.2126,.7152,.0722)))
        for tokens in [base,dark]:
            for foreground,background in [('ink','paper'),('ink','canvas'),('ink','table-row-alt'),('on-brand','brand'),('danger','danger-soft'),('success','success-soft')]:
                light,shade = sorted((luminance(tokens['--'+foreground]),luminance(tokens['--'+background])), reverse=True)
                self.assertGreaterEqual((light+.05)/(shade+.05),4.5,(foreground,background))
        self.assertEqual(base['--document-paper'],dark['--document-paper'])

    def test_zebra_rows_are_theme_aware_and_do_not_style_nested_descendants(self):
        css = Path('web/dashboard.css').read_text()
        stripes = re.findall(r'([^{}]+nth-child\(even\)[^{}]+)\{([^}]+)\}', css)
        self.assertTrue(stripes)
        for selector, declarations in stripes:
            self.assertIn('background:var(--table-row-alt)',declarations)
            self.assertIn('> td',selector)
        self.assertNotIn('tbody tbody',css)
        self.assertIn('tbody > tr.refund-audit-over > td{',css)

    def test_single_semantic_token_source(self):
        root = Path('web')
        theme = (root/'theme.css').read_text()
        declarations = re.findall(r'(--[\w-]+)\s*:', theme + (root/'ui-tokens.css').read_text())
        for block in re.findall(r':root\s*\{([^}]+)', theme):
            names = re.findall(r'(--[\w-]+)\s*:', block)
            self.assertEqual(len(names), len(set(names)))
        self.assertIn('prefers-color-scheme: dark', theme)
        self.assertIn('color-scheme: light dark', theme)
        self.assertNotRegex(theme, r'color-scheme:\s*light\s*;')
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
        self.assertIn('"/ui-tokens.css"',Path('web/theme.css').read_text())
        self.assertIn('@import "../../web/ui-tokens.css"',Path('frontend-next/src/styles.css').read_text())
        self.assertEqual(sum(p.read_text().count('--font-sans:') for p in [Path('web/theme.css'),Path('web/ui-tokens.css'),Path('web/next-module.css'),Path('frontend-next/src/styles.css')]),1)
        for role in ['control-height','control-compact','control-touch','text-title','text-section','text-body','text-meta']:
            self.assertIn('--'+role+':',tokens)
        # Auxiliary text must remain readable on the tinted overview cards as well as white.
        def lum(color):
            values=[int(color[i:i+2],16)/255 for i in (1,3,5)]
            values=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in values]
            return sum(v*w for v,w in zip(values,[.2126,.7152,.0722]))
        ink=re.search(r'--ui-muted-light:(#[0-9a-f]+)',tokens)[1]
        for background in ['#ffffff','#f0edfa','#eaf6f4']:
            self.assertGreaterEqual((lum(background)+.05)/(lum(ink)+.05),4.5)
