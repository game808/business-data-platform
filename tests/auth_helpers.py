"""Shared auth fixture: run HTTP handler tests as a signed-in admin.

The handler consults ``account_store.current`` for the session, so patching
that single lookup keeps tests focused on endpoint behaviour instead of
cookie plumbing. Tests that exercise rejection paths (bad origin, missing
header, rate limiting) should not use this helper.
"""
from unittest.mock import patch

from account_store import ROLE_SECTIONS

ADMIN_ACCOUNT = {'username': 'tester', 'role': 'admin', 'enabled': True, 'sections': list(ROLE_SECTIONS['admin'])}


def authenticated():
    return patch('account_store.current', return_value=ADMIN_ACCOUNT)
