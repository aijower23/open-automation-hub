"""Local configuration editor. Never expose this server to the network."""
import argparse
import html
import json
import secrets
import re
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from monitor import validate_config


def add_workflow(config, url, mode, expression):
    if url in config.get('urls', []):
        raise ValueError('URL already configured')
    config.setdefault('urls', []).append(url)
    if mode == 'regex':
        config.setdefault('patterns', {})[url] = expression
    elif mode == 'json':
        config.setdefault('json_paths', {})[url] = json.loads(expression)
    elif mode == 'feed':
        config.setdefault('feeds', []).append(url)
        config.setdefault('new_items', []).append(url)
    elif mode != 'website':
        raise ValueError('Unknown source type')
    validate_config(config)
    return config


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
            '</textarea><button>Validate and save</button></form>'
            '<h2>Add a workflow</h2><p>Source → extraction → change detection → notification</p>'
            '<form method="post"><input type="hidden" name="token" value="' + html.escape(token) + '">'
            '<label>Source URL <input name="url" type="url" required></label> '
            '<label>Source type <select name="mode"><option value="website">Website</option>'
            '<option value="regex">Text pattern</option><option value="json">JSON API</option>'
            '<option value="feed">RSS / Atom new entries</option></select></label>'
            '<p><label>Regex or JSON path (e.g. ["status"]) <input name="expression"></label></p>'
            '<button>Add workflow</button></form></html>')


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
                form = parse_qs(self.rfile.read(length).decode(), max_num_fields=5)
                if not secrets.compare_digest(form.get('token', [''])[0], token):
                    self.send_error(403)
                    return
                if 'config' in form:
                    config = json.loads(form['config'][0])
                else:
                    config = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'urls': []}
                    config = add_workflow(config, form['url'][0], form['mode'][0],
                                          form.get('expression', [''])[0])
                validate_config(config)
                temp = path.with_name(path.name + '.tmp')
                temp.write_text(json.dumps(config, indent=2), encoding='utf-8')
                temp.replace(path)
            except (ValueError, KeyError, TypeError, OverflowError, re.error):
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
