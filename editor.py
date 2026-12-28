"""Local configuration editor. Never expose this server to the network."""
import argparse
import html
import json
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from monitor import validate_config


def render(config, token, message=''):
    return ('<!doctype html><html lang="en"><meta charset="utf-8">'
            '<title>Open Automation Hub</title>'
            '<style>body{font:16px system-ui;max-width:850px;margin:40px auto;padding:20px}'
            'textarea{width:100%;min-height:340px;font:14px monospace}button{padding:12px}</style>'
            '<h1>Open Automation Hub</h1><h2>Local configuration</h2>'
            '<p>' + html.escape(message) + '</p><form method="post">'
            '<input type="hidden" name="token" value="' + html.escape(token) + '">'
            '<label for="config">Workflow configuration (JSON)</label>'
            '<textarea id="config" name="config">' + html.escape(json.dumps(config, indent=2)) +
            '</textarea><button>Validate and save</button></form></html>')


def handler_for(path, token, host):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, message=''):
            config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'urls': ['https://example.com'], 'interval_seconds': 300}
            body = render(config, token, message).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get('Host') != host or self.path != '/':
                self.send_error(403)
                return
            self.respond(200)

        def do_POST(self):
            if self.headers.get('Host') != host or self.path != '/':
                self.send_error(403)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1000000:
                    raise ValueError()
                form = parse_qs(self.rfile.read(length).decode(), max_num_fields=2)
                if not secrets.compare_digest(form.get('token', [''])[0], token):
                    self.send_error(403)
                    return
                config = json.loads(form['config'][0])
                validate_config(config)
                temp = path.with_name(path.name + '.tmp')
                temp.write_text(json.dumps(config, indent=2), encoding='utf-8')
                temp.replace(path)
            except (ValueError, KeyError, TypeError, OverflowError):
                self.respond(400, 'Invalid configuration. Nothing saved.')
                return
            self.respond(200, 'Configuration saved. Restart the monitor to apply it.')
    return Handler


def main():
    parser = argparse.ArgumentParser(description='Local configuration editor')
    parser.add_argument('--config', type=Path, default=Path('config.json'))
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    host = f'127.0.0.1:{args.port}'
    server = HTTPServer(('127.0.0.1', args.port), handler_for(args.config, secrets.token_hex(32), host))
    print(f'Open http://{host}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
