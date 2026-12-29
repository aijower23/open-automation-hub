"""Integration tests using real HTTP requests and isolated temporary files."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from editor import handler_for

ROOT = Path(__file__).resolve().parents[1]


class Source(BaseHTTPRequestHandler):
    payload = b'old'
    status = 200

    def do_GET(self):
        self.send_response(type(self).status)
        self.end_headers()
        self.wfile.write(type(self).payload)

    def log_message(self, *args):
        pass


class IntegrationTests(unittest.TestCase):
    def start_server(self, handler, server=None):
        server = server or HTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name) / 'config.json'
        self.state = Path(self.temp.name) / 'state.json'

    def test_monitor_cli_change_restart_and_http_failure(self):
        Source.payload, Source.status = b'old', 200
        url = self.start_server(Source)
        self.config.write_text(json.dumps({'urls': [url]}))
        command = [sys.executable, str(ROOT / 'monitor.py'), '--once',
                   '--config', str(self.config), '--state', str(self.state)]
        env = dict(os.environ, OAH_NOTIFICATION_CHANNEL='console')

        def poll():
            return subprocess.run(command, capture_output=True, text=True, env=env, timeout=10)

        first = poll()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, '')
        initial = self.state.read_bytes()
        Source.status = 503
        self.assertEqual(poll().returncode, 1)
        self.assertEqual(self.state.read_bytes(), initial)
        Source.payload, Source.status = b'new', 200
        changed = poll()
        self.assertEqual(changed.returncode, 0, changed.stderr)
        self.assertIn('Website changed:', changed.stdout)
        self.assertNotEqual(initial, self.state.read_bytes())
        self.assertEqual(poll().stdout, '')
        history = json.loads(self.state.with_name(self.state.name + '.history.json').read_text())
        self.assertEqual([r['status'] for r in history], ['baseline','failed','notified','unchanged'])
        self.assertNotIn(url, json.dumps(history))

    def test_cli_preflight_and_version(self):
        command = [sys.executable, str(ROOT / 'monitor.py')]
        version = subprocess.run(command + ['--version'], capture_output=True, text=True, timeout=10)
        self.assertEqual(version.returncode, 0)
        self.assertEqual(version.stdout.strip(), 'Open Automation Hub 0.2.0rc2')
        self.config.write_text(json.dumps({'urls': ['https://example.invalid']}))
        args = command + ['--config', str(self.config), '--state', str(self.state)]
        checked = subprocess.run(args + ['--check-config'], capture_output=True, text=True, timeout=10)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn('Configuration valid.', checked.stdout)
        self.assertFalse(self.state.exists())
        self.config.write_text(json.dumps({'urls': ['https://example.invalid'] * 2}))
        invalid = subprocess.run(args + ['--check-config'], capture_output=True, text=True, timeout=10)
        self.assertEqual(invalid.returncode, 2)
        self.assertFalse(self.state.exists())

    def test_invalid_state_is_not_overwritten(self):
        self.config.write_text(json.dumps({'urls': ['https://example.invalid']}))
        for raw in ('invalid JSON', '[]', '{"url": 3}'):
            with self.subTest(raw=raw):
                self.state.write_text(raw)
                result = subprocess.run([sys.executable, str(ROOT / 'monitor.py'),
                    '--once', '--config', str(self.config), '--state', str(self.state)],
                    capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(self.state.read_text(), raw)

    def test_editor_http_create_update_delete_and_reject(self):
        server = HTTPServer(('127.0.0.1', 0), BaseHTTPRequestHandler)
        host = f'127.0.0.1:{server.server_port}'
        server.RequestHandlerClass = handler_for(self.config, 'test-token', host)
        url = self.start_server(None, server)
        with urlopen(url, timeout=5) as response:
            self.assertIn(b'New workflow', response.read())
        with urlopen(url + '/?template=news', timeout=5) as response:
            self.assertIn(b'value="feed" selected', response.read())
        self.assertFalse(self.config.exists())
        with self.assertRaises(HTTPError) as invalid_template:
            urlopen(url + '/?template=unknown', timeout=5)
        self.assertEqual(invalid_template.exception.code, 400)

        def submit(fields, origin=None):
            headers = {'Origin': origin or url}
            request = Request(url, data=urlencode(fields).encode(), headers=headers)
            try:
                with urlopen(request, timeout=5) as response:
                    return response.status
            except HTTPError as exc:
                return exc.code

        base = {'token': 'test-token', 'action': 'workflow',
                'url': 'https://example.com/api', 'mode': 'json',
                'expression': '["items"]', 'trigger': 'new',
                'numeric_path': '["price"]', 'numeric_op': 'lt', 'numeric_value': '100', 'actions': 'console,email'}
        self.assertEqual(submit(dict(base, token='bad')), 403)
        self.assertEqual(submit(base, 'https://example.org'), 403)
        self.assertFalse(self.config.exists())
        self.assertEqual(submit(base), 200)
        saved = json.loads(self.config.read_text())
        self.assertEqual(saved['numeric_filters'][base['url']]['value'], 100)
        self.assertEqual(saved['actions'][base['url']], ['console', 'email'])
        with urlopen(url + '/editor.js', timeout=5) as response:
            self.assertIn('application/javascript', response.headers['Content-Type'])
            self.assertIn(b'dragstart', response.read())
        old_bytes = self.config.read_bytes()
        self.assertEqual(submit(dict(base, original=base['url'], actions='email,email')), 400)
        self.assertEqual(self.config.read_bytes(), old_bytes)
        self.assertEqual(submit(dict(base, original=base['url'], expression='invalid')), 400)
        self.assertEqual(self.config.read_bytes(), old_bytes)
        self.assertEqual(submit(dict(base, original=base['url'], numeric_value='80')), 200)
        self.assertEqual(json.loads(self.config.read_text())['numeric_filters'][base['url']]['value'], 80)
        other = 'https://example.org'
        self.assertEqual(submit({'token':'test-token','action':'workflow','url':other,'mode':'website'}), 200)
        self.assertEqual(submit({'token':'test-token','action':'delete','original':base['url']}), 200)
        final = json.loads(self.config.read_text())
        self.assertEqual(final['urls'], [other])
        self.assertEqual(final['numeric_filters'], {})
        self.assertEqual(final['new_items'], [])
        self.assertEqual(final['actions'], {})

    def test_partial_delivery_persists_across_restarts(self):
        Source.payload, Source.status = b'old', 200
        url = self.start_server(Source)
        self.config.write_text(json.dumps({'urls': [url], 'actions': {url: ['telegram', 'console']}}))
        env = dict(os.environ)
        for key in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID'):
            env.pop(key, None)
        def poll():
            return subprocess.run([sys.executable, str(ROOT / 'monitor.py'), '--once',
                '--config', str(self.config), '--state', str(self.state)],
                capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual(poll().returncode, 0)
        Source.payload = b'new'
        result = poll()
        self.assertEqual(result.returncode, 1)
        self.assertIn('Website changed:', result.stdout)
        self.assertIn('Actions failed: telegram', result.stderr)
        result = poll()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, '')
        self.assertIn('Actions failed: telegram', result.stderr)

    def test_history_limit_and_invalid_history(self):
        from monitor import record_history, read_history, HISTORY_LIMIT, history_path
        path = history_path(self.state)
        for i in range(HISTORY_LIMIT + 2):
            record_history(path, 'https://example.com/private', 'failed', str(i))
        rows = read_history(path)
        self.assertEqual(len(rows), HISTORY_LIMIT)
        self.assertEqual(rows[0]['detail'], '2')
        path.write_text('{"invalid": true}')
        with self.assertRaises(ValueError):
            read_history(path)
        self.assertEqual(path.read_text(), '{"invalid": true}')
