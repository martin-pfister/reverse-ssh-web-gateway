import importlib.util
import os
from pathlib import Path
import re
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch


APP_PATH = Path(__file__).resolve().parents[1] / 'adminwebapp' / 'app.py'
BASE_URL = 'https://gateway.example.com'
PASSWORD = 'test-only-password-ä-with-enough-length'


def load_app(password=PASSWORD):
    env = dict(os.environ)
    if password is None:
        env.pop('CLOUDSERVER_ADMIN_PASSWORD', None)
    else:
        env['CLOUDSERVER_ADMIN_PASSWORD'] = password
    spec = importlib.util.spec_from_file_location('gateway_test_app', APP_PATH)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, env, clear=True):
        spec.loader.exec_module(module)
    module.app.config['TESTING'] = True
    return module


class AdminAuthTests(unittest.TestCase):
    def setUp(self):
        self.module = load_app()
        self.client = self.module.app.test_client()

    def get(self, client=None, path='/list-tunnels/'):
        return (client or self.client).get(path, base_url=BASE_URL)

    def csrf(self, client=None):
        response = self.get(client)
        return re.search(
            r'name="csrf_token" value="([^"]+)"',
            response.get_data(as_text=True),
        ).group(1)

    def login(self, password=PASSWORD, client=None, token=None):
        client = client or self.client
        token = token if token is not None else self.csrf(client)
        return client.post(
            '/list-tunnels/', base_url=BASE_URL,
            data={'password': password, 'csrf_token': token},
        )

    def test_invalid_configuration_prevents_startup(self):
        for password in (None, '', ' \t', 'CHANGE_ME',
                         'BvAlUKZrv18g9n6xOVJ6koVDHVFCmgku'):
            with self.subTest(password=password):
                with self.assertRaisesRegex(RuntimeError, 'CLOUDSERVER_ADMIN_PASSWORD'):
                    load_app(password)

    def test_unauthenticated_requests_do_not_list_tunnels(self):
        with patch.object(self.module.os, 'listdir') as listdir:
            response = self.get()
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'Please enter the password', response.data)
            self.assertEqual(
                self.get(path='/list-tunnels/?refresh=1').status_code, 401,
            )
            for password in ('', 'wrong', 'incorrect-ä'):
                self.assertEqual(self.login(password).status_code, 401)
            listdir.assert_not_called()

    def test_login_requires_csrf_token_from_same_browser(self):
        other_client = self.module.app.test_client()
        foreign_token = self.csrf(other_client)
        for token in ('', 'invalid', foreign_token):
            with self.subTest(token=token):
                self.assertEqual(self.login(token=token).status_code, 400)
        self.assertEqual(self.get(path='/list-tunnels/?refresh=1').status_code, 401)

    def test_login_cookie_and_password_free_refresh(self):
        response = self.login()
        self.assertEqual(response.status_code, 303)
        cookie = response.headers['Set-Cookie']
        for attribute in ('Secure', 'HttpOnly', 'SameSite=Strict', 'Path=/list-tunnels/'):
            self.assertIn(attribute, cookie)
        self.assertNotIn('Expires=', cookie)
        self.assertNotIn('Max-Age=', cookie)
        with self.client.session_transaction(path='/list-tunnels/', base_url=BASE_URL) as session:
            self.assertTrue(session['authenticated'])
            self.assertNotIn('password', session)
            self.assertNotIn(PASSWORD, str(dict(session)))

        with patch.object(self.module.os, 'listdir', return_value=['beta.sock', 'alpha.sock']):
            response = self.get(path='/list-tunnels/?refresh=1')
        self.assertEqual(response.status_code, 200)
        body = response.get_data(as_text=True)
        self.assertLess(body.index('<li>alpha</li>'), body.index('<li>beta</li>'))
        self.assertNotIn(PASSWORD, body)
        self.assertNotIn("formData.append('password'", body)
        self.assertNotIn('Set-Cookie', response.headers)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_cookie_expires_at_flask_default_age(self):
        self.assertEqual(
            self.module.app.permanent_session_lifetime, timedelta(days=31),
        )
        self.login()
        now = time.time()
        with patch('itsdangerous.timed.time.time', return_value=now + 30 * 86400):
            self.assertEqual(self.get(path='/list-tunnels/?refresh=1').status_code, 200)
        with patch('itsdangerous.timed.time.time', return_value=now + 32 * 86400):
            self.assertEqual(self.get(path='/list-tunnels/?refresh=1').status_code, 401)

    def test_process_restart_invalidates_session(self):
        response = self.login()
        cookie = response.headers['Set-Cookie'].split(';', 1)[0]
        restarted = load_app()
        client = restarted.app.test_client(use_cookies=False)
        response = client.get(
            '/list-tunnels/?refresh=1', base_url=BASE_URL,
            headers={'Cookie': cookie},
        )
        self.assertEqual(response.status_code, 401)

    def test_global_rolling_limit_and_authenticated_refresh(self):
        with patch.object(self.module, 'monotonic', return_value=100):
            self.assertEqual(self.login().status_code, 303)
            other_client = self.module.app.test_client()
            token = self.csrf(other_client)
            for _ in range(9):
                self.assertEqual(
                    self.login('wrong', other_client, token).status_code, 401,
                )
            response = self.login(client=other_client, token=token)
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers['Retry-After'], '60')
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertEqual(self.get(other_client).status_code, 200)
            self.assertEqual(self.get(path='/list-tunnels/?refresh=1').status_code, 200)
            # A different browser/IP does not receive a separate allowance.
            fresh_client = self.module.app.test_client()
            self.assertEqual(self.login(client=fresh_client).status_code, 429)
        with patch.object(self.module, 'monotonic', return_value=159.5):
            response = self.login(client=other_client, token=token)
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers['Retry-After'], '1')
        with patch.object(self.module, 'monotonic', return_value=160):
            self.assertEqual(self.login(client=other_client, token=token).status_code, 303)

    def test_concurrent_login_submissions_share_limit(self):
        # Separate clients model Waitress handling concurrent requests.
        def submit(_):
            client = self.module.app.test_client()
            return self.login('wrong', client).status_code

        with patch.object(self.module, 'monotonic', return_value=100):
            with ThreadPoolExecutor(max_workers=12) as executor:
                statuses = list(executor.map(submit, range(30)))
        self.assertEqual(statuses.count(401), 10)
        self.assertEqual(statuses.count(429), 20)

    def test_oversized_login_is_rejected(self):
        self.assertEqual(self.login('x' * (17 * 1024)).status_code, 413)


if __name__ == '__main__':
    unittest.main()
