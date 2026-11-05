import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from web_next import serve_next

class Handler:
 def __init__(self):self.result=None;self.path="/"
 def _send(self,*args):self.result=args
 def _error(self,*args):self.result=args

class WebNextTests(unittest.TestCase):
 def test_optional_routes_and_traversal_protection(self):
  with tempfile.TemporaryDirectory() as folder,patch('web_next.resource_root',return_value=Path(folder)):
   root=Path(folder)/'frontend-next'/'dist';root.mkdir(parents=True);(root/'index.html').write_text('<html>new</html>');(root/'assets').mkdir();(root/'assets'/'ui.js').write_text('export {}')
   h=Handler();self.assertTrue(serve_next(h,'/'));self.assertEqual(h.result[0],302);self.assertEqual(h.result[3]['Location'],'/next/#/')
   serve_next(h,'/index.html');self.assertEqual(h.result[3]['Location'],'/next/#/')
   self.assertTrue(serve_next(h,'/next'));self.assertEqual(h.result[0],302)
   serve_next(h,'/next/');self.assertEqual(h.result[0],200)
   serve_next(h,'/next/assets/ui.js');self.assertIn('javascript',h.result[2])
   for url in ['/next/../app.py','/next/%2e%2e/app.py','/next/%2fetc/passwd','/next/assets/missing.js','/next/pnpm-lock.yaml']:
    serve_next(h,url);self.assertEqual(h.result[0],404,url)

class EmbeddedModulesTest(unittest.TestCase):
    def test_standalone_html_stays_unchanged(self):
        from web_next import embed_module_html
        original=b'<html><head></head><body>original</body></html>'
        self.assertEqual(embed_module_html(original,'/configuration'),original)
        self.assertEqual(embed_module_html(original,'/configuration?next=wrong'),original)

    def test_embedded_assets_are_added_without_touching_inline_scripts(self):
        from web_next import embed_module_html
        original='<html lang="zh-CN"><head></head><body><script>const amount=20.25;</script></body></html>'.encode()
        result=embed_module_html(original,'/configuration?next=1').decode()
        self.assertIn('data-next-embedded="1"',result)
        self.assertIn('/next-module.css',result)
        self.assertIn('/next-module.js',result)
        self.assertIn('<script>const amount=20.25;</script>',result)

    def test_documents_without_head_get_assets(self):
        from web_next import embed_module_html
        self.assertIn(b'/next-module.js',embed_module_html(b'<html><body>ok</body></html>','/settlement?next=1'))

    def test_embedded_dashboard_execution_is_ordered_without_changing_standalone(self):
        from web_next import embed_module_html
        original=b'<html><head></head><script type="module" src="/dashboard.js"></script></html>'
        self.assertIn(b'<script defer src="/dashboard.js">',embed_module_html(original,'/?next=1'))
        self.assertEqual(embed_module_html(original,'/'),original)

class ExistingServerCompatibilityTests(unittest.TestCase):
 def test_embedded_root_and_old_server_file_resolve_to_rights_module(self):
  with tempfile.TemporaryDirectory() as folder,patch('web_next.resource_root',return_value=Path(folder)):
   web=Path(folder)/'web';web.mkdir();(web/'rights-workspace.html').write_bytes(b'<html>rights module</html>')
   h=Handler();h.path='/?next=1'
   self.assertTrue(serve_next(h,'/'))
   self.assertEqual(h.result[0],200)
   self.assertIn(b'rights module',h.result[1])
  self.assertEqual(Path('web/index.html').resolve(),Path('web/rights-workspace.html').resolve())
