"""Offline demo: local catalog, numeric filter, console action, history."""
import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = Path(__file__).resolve().parents[1]


class Catalog(BaseHTTPRequestHandler):
    items = [{'name': 'Sample keyboard', 'price': 120}]

    def do_GET(self):
        data = json.dumps({'items': type(self).items}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def main():
    Catalog.items = [{'name': 'Sample keyboard', 'price': 120}]
    with tempfile.TemporaryDirectory() as folder, HTTPServer(('127.0.0.1', 0), Catalog) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}/catalog'
            config, state = Path(folder) / 'config.json', Path(folder) / 'state.json'
            config.write_text(json.dumps({
                'urls': [url], 'json_paths': {url: ['items']},
                'new_items': [url], 'include_details': True,
                'numeric_filters': {url: {'path': ['price'], 'op': 'lt', 'value': 100}},
                'actions': {url: ['console']},
            }), encoding='utf-8')

            def poll():
                result = subprocess.run([sys.executable, str(ROOT / 'monitor.py'), '--once',
                                         '--config', str(config), '--state', str(state)],
                                        capture_output=True, text=True, timeout=10, check=True)
                return result.stdout.strip()

            if poll():
                raise RuntimeError('Initial baseline unexpectedly notified')
            print('1. Baseline established (no matching items).')
            Catalog.items.append({'name': 'Sample mouse', 'price': 45})
            message = poll()
            if 'New entries (1)' not in message or 'Sample mouse' not in message:
                raise RuntimeError('Expected notification was missing')
            print('2. New matching item detected:')
            print(message)
            if poll():
                raise RuntimeError('Duplicate notification')
            history = json.loads(state.with_name(state.name + '.history.json').read_text())
            if [row['status'] for row in history] != ['baseline', 'notified', 'unchanged']:
                raise RuntimeError('Unexpected history')
            print('3. Unchanged check: no duplicate notification.')
            print('Demo passed. No external website or credentials used.')
        finally:
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
