"""Response CSP for local pages; legacy static inline scripts get exact content hashes."""
import base64
import hashlib
from html.parser import HTMLParser


class _Scripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.active = False
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        if tag == 'script':
            self.active = not any(key == 'src' for key, _ in attrs)

    def handle_data(self, data):
        if self.active:
            self.scripts.append(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            self.active = False


def page_csp(payload):
    parser = _Scripts()
    parser.feed(payload.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n'))
    hashes = sorted({"'sha256-" + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode() + "'"
                     for script in parser.scripts if script.strip()})
    return ("default-src 'self'; script-src 'self' " + ' '.join(hashes) +
            "; script-src-attr 'none'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; "
            "frame-src 'self' blob:; object-src 'self'; base-uri 'none'; "
            "form-action 'self'; frame-ancestors 'self'")
