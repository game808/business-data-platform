import io
import json
import tempfile
import unittest
from http.client import HTTPResponse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import account_store
import app
import storage


class LocalRequest:
    """Exercise the HTTP handler without opening a network port."""
    def __init__(self, raw):
        self.input = io.BytesIO(raw)
        self.output = io.BytesIO()

    def settimeout(self, _timeout):
        pass

    def makefile(self, _mode, *_args):
        return self.input

    def sendall(self, value):
        self.output.write(value)


class AccountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        db = patch.object(storage, 'DB_PATH', Path(temp.name)/'business.db')
        db.start()
        self.addCleanup(db.stop)
        failures = patch.object(account_store, '_failures', [])
        failures.start()
        self.addCleanup(failures.stop)
        account_store.initialize()

    def request(self, path, method='GET', body=None, cookie='', authorized_origin=True, address='127.0.0.1'):
        payload = json.dumps(body).encode() if body is not None else b''
        lines = [f'{method} {path} HTTP/1.1', 'Host: 127.0.0.1:8766']
        if authorized_origin and method != 'GET':
            lines += ['X-Dashboard-Request: 1', 'Origin: http://127.0.0.1:8766']
        if cookie:
            lines.append('Cookie: '+cookie)
        if payload:
            lines.append(f'Content-Length: {len(payload)}')
        socket = LocalRequest('\r\n'.join(lines).encode()+b'\r\n\r\n'+payload)
        server = SimpleNamespace(server_port=8766, server_address=('127.0.0.1', 8766))
        with patch.object(app.DashboardHandler, 'log_message'):
            app.DashboardHandler(socket, (address, 12345), server)
        response = HTTPResponse(LocalRequest(socket.output.getvalue()))
        response.begin()
        raw = response.read()
        data = json.loads(raw) if response.headers.get_content_type() == 'application/json' else raw
        return response.status, response.headers, data

    def new_admin(self):
        setup = self.request('/api/auth/status')[2]
        self.assertTrue(setup['setup'])
        key = Path(setup['setupFile'])
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        payload = {'code': key.read_text().strip(), 'username': 'Admin', 'password': 'secure-example-password'}
        self.assertEqual(self.request('/api/auth/setup', 'POST', payload, address='192.0.2.1')[0], 403)
        status, headers, _ = self.request('/api/auth/setup', 'POST', payload)
        self.assertEqual(status, 200)
        self.assertFalse(key.exists())
        self.assertEqual(self.request('/api/auth/setup', 'POST', payload)[0], 400)
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        return headers['Set-Cookie'].split(';')[0]

    def login(self, username, password='secure-example-password'):
        status, headers, _ = self.request('/api/auth/login', 'POST', {'username': username, 'password': password})
        self.assertEqual(status, 200)
        return headers['Set-Cookie'].split(';')[0]

    def test_server_permissions_and_role_change_revocation(self):
        self.assertEqual(self.request('/api/health')[0], 200)
        self.assertEqual(self.request('/api/business-analysis')[0], 401)
        self.assertEqual(self.request('/?next=1')[0], 401)
        self.assertEqual(self.request('/api/upload', 'POST', {})[0], 401)
        admin = self.new_admin()
        self.assertEqual(self.request('/api/auth/accounts', cookie=admin)[2]['accounts'],
                         [{'username': 'admin', 'role': 'admin', 'enabled': True,
                           'sections': list(account_store.ROLE_SECTIONS['admin'])}])
        self.assertEqual(self.request('/api/auth/accounts/update', 'POST',
                                      {'username': 'admin', 'role': 'viewer'}, admin)[0], 400)
        user = {'username': 'reader', 'role': 'viewer', 'password': 'secure-example-password'}
        self.assertEqual(self.request('/api/auth/accounts/create', 'POST', user, admin, False)[0], 403)
        self.assertEqual(self.request('/api/auth/accounts/create', 'POST', user, admin)[0], 200)
        reader = self.login('reader')
        self.assertEqual(self.request('/rights-workspace?next=1', cookie=reader)[0], 200)
        self.assertEqual(self.request('/api/auth/accounts', cookie=reader)[0], 403)
        self.assertEqual(self.request('/api/auth/accounts/update', 'POST', {'role': 'admin'}, reader)[0], 403)
        self.assertEqual(self.request('/api/settlement', cookie=reader)[0], 403)
        self.assertEqual(self.request('/api/upload', 'POST', {}, reader)[0], 403)
        self.assertEqual(self.request('/api/dataset?id=one', 'DELETE', cookie=reader)[0], 403)
        self.assertEqual(self.request('/api/auth/accounts/update', 'POST',
                                      {'username': 'reader', 'role': 'operator'}, admin)[0], 200)
        self.assertIsNone(self.request('/api/auth/status', cookie=reader)[2]['account'])
        operator = self.login('reader')
        self.assertEqual(self.request('/api/configuration', cookie=operator)[0], 403)
        self.assertEqual(self.request('/api/configuration', 'POST', {}, operator)[0], 403)
        self.assertEqual(self.request('/api/upload', 'POST', cookie=operator)[0], 400)
        self.assertEqual(self.request('/api/auth/accounts/update', 'POST',
                                      {'username': 'reader', 'role': 'operator', 'enabled': False}, admin)[0], 200)
        self.assertIsNone(self.request('/api/auth/status', cookie=operator)[2]['account'])
        self.assertEqual(self.request('/api/auth/login', 'POST', user)[0], 403)

    def test_section_permissions_filter_dashboards_and_revoke_sessions(self):
        admin = self.new_admin()
        payload = {'username': 'limited', 'role': 'operator',
                   'password': 'secure-example-password', 'sections': ['/', '/qinghai', '/upload']}
        create = '/api/auth/accounts/create'
        update = '/api/auth/accounts/update'
        self.assertEqual(self.request(create, 'POST', {**payload, 'sections': ['/configuration']}, admin)[0], 400)
        self.assertEqual(self.request(create, 'POST', payload, admin)[0], 200)
        user = self.login('limited')
        with patch.object(app, '_cached_latest_dashboard', side_effect=lambda kind, _: {'type': kind}), \
             patch.object(app, '_cached_business_analysis', side_effect=lambda kind: {'type': kind}):
            for endpoint in ['/api/fixed-dashboards', '/api/business-analysis']:
                self.assertEqual(self.request(endpoint, cookie=user)[2]['dashboards'],
                                 {'qinghai_topup': {'type': 'qinghai_topup'}})
                self.assertEqual(self.request(endpoint + '?businessType=micro_topup', cookie=user)[0], 403)
        for endpoint in ['/rights-workspace?next=1', '/?next=1', '/api/monthly-datasets',
                         '/api/settlement', '/api/calculation-details?businessType=rights_product',
                         '/api/export-summary?businessType=micro_topup']:
            self.assertEqual(self.request(endpoint, cookie=user)[0], 403, endpoint)
        self.assertEqual(self.request('/api/upload', 'POST', cookie=user)[0], 400)
        self.assertEqual(self.request('/api/refund-review', 'POST', {}, user)[0], 403)
        update_payload = {'username': 'limited', 'role': 'operator', 'sections': []}
        self.assertEqual(self.request(update, 'POST', update_payload, user)[0], 403)
        self.assertEqual(self.request(update, 'POST', update_payload, admin)[0], 200)
        self.assertEqual(self.request('/api/ui-info', cookie=user)[0], 401)
        user = self.login('limited')
        self.assertEqual(self.request('/api/auth/status', cookie=user)[2]['account']['sections'], [])
        self.assertEqual(self.request('/api/business-analysis', cookie=user)[2]['dashboards'], {})
        self.assertEqual(self.request('/api/upload', 'POST', cookie=user)[0], 403)

    def test_password_change_revokes_other_sessions_and_logout(self):
        admin = self.new_admin()
        other = self.login('admin')
        status, headers, _ = self.request('/api/auth/password', 'POST',
                                           {'currentPassword': 'secure-example-password',
                                            'password': 'new-secure-example-password'}, admin)
        self.assertEqual(status, 200)
        replacement = headers['Set-Cookie'].split(';')[0]
        for cookie in [admin, other]:
            self.assertIsNone(self.request('/api/auth/status', cookie=cookie)[2]['account'])
        self.assertEqual(self.request('/api/auth/status', cookie=replacement)[2]['account']['username'], 'admin')
        status, headers, _ = self.request('/api/auth/logout', 'POST', {}, replacement)
        self.assertEqual(status, 200)
        self.assertIn('Max-Age=0', headers['Set-Cookie'])
        self.assertIsNone(self.request('/api/auth/status', cookie=replacement)[2]['account'])
        self.assertTrue(self.login('admin', 'new-secure-example-password'))
