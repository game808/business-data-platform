import base64
import hashlib
import unittest
from pathlib import Path
from web_security import page_csp


class WebPolicyTests(unittest.TestCase):
    def test_script_hash_is_exact_and_handlers_eval_not_allowed(self):
        script = 'console.log("ready");'
        policy = page_csp(('<script>'+script+'</script>').encode())
        expected = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("'sha256-"+expected+"'", policy)
        self.assertIn("script-src-attr 'none'", policy)
        self.assertNotIn('unsafe-eval', policy)
        self.assertNotIn('unsafe-inline', policy.split('script-src ')[1].split(';')[0])
        self.assertIn("frame-ancestors 'self'", policy)

    def test_home_has_external_assets_without_inline_scripts(self):
        html = Path('web/rights-workspace.html').read_text()
        self.assertIn('type="module" src="/dashboard.js"', html)
        self.assertNotIn('<style>', html)
        self.assertNotIn('<script>', html)
        self.assertNotIn('sha256-', page_csp(html.encode()))
