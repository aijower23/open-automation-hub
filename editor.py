"""Single-user, loopback-only workflow editor."""
import argparse
import copy
import html
import json
import re
import secrets
import tempfile
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from monitor import CHANNELS, validate_config, history_path, read_history, workflow_id

MODES = {'website': 'Whole website', 'regex': 'Text pattern',
         'json': 'JSON API', 'feed': 'RSS / Atom',
         'html': 'HTML elements (CSS)', 'rendered': 'Dynamic HTML (Chromium)'}
OPERATORS = {'lt': '<', 'le': '≤', 'eq': '=', 'ge': '≥', 'gt': '>'}
MAPS = ('patterns', 'json_paths', 'item_filters', 'numeric_filters', 'html_selectors', 'actions')
LISTS = ('feeds', 'new_items', 'render_js')
TEMPLATES = {
    'updates': {'label': 'Website updates', 'mode': 'website', 'expression': '',
                'trigger': 'change', 'hint': 'Monitor any change on a public page.'},
    'news': {'label': 'News & announcements', 'mode': 'feed', 'expression': '',
             'trigger': 'new', 'hint': 'Enter an RSS or Atom feed URL.'},
    'listings': {'label': 'New listings', 'mode': 'html', 'expression': '.listing-title',
                 'trigger': 'new', 'hint': 'Replace the sample CSS selector with your listing selector.'},
    'price': {'label': 'Price / availability', 'mode': 'html', 'expression': '.price',
              'trigger': 'change', 'hint': 'Replace the sample CSS selector with the price or stock element.'},
    'api': {'label': 'API data', 'mode': 'json', 'expression': '["items"]',
            'trigger': 'new', 'hint': 'Adjust the JSON path to the array you want to monitor.'},
}


def esc(value):
    return html.escape(str(value), quote=True)


def remove_workflow(config, url):
    if url not in config.get('urls', []):
        raise ValueError('Unknown workflow')
    result = copy.deepcopy(config)
    result['urls'].remove(url)
    for field in MAPS:
        result.get(field, {}).pop(url, None)
    for field in LISTS:
        if url in result.get(field, []):
            result[field].remove(url)
    return result


def add_workflow(config, url, mode, expression, *, new_items=None,
                 item_filter='', numeric_path='', numeric_op='lt',
                 numeric_value='', original=None, actions=None):
    result = copy.deepcopy(config)
    position = None
    if original is not None:
        position = result['urls'].index(original)
        if actions is None:
            actions = result.get('actions', {}).get(original)
        result = remove_workflow(result, original)
    if url in result.get('urls', []):
        raise ValueError('URL already configured')
    result.setdefault('urls', [])
    if position is None:
        result['urls'].append(url)
    else:
        result['urls'].insert(position, url)
    if mode == 'regex':
        result.setdefault('patterns', {})[url] = expression
    elif mode == 'json':
        result.setdefault('json_paths', {})[url] = json.loads(expression or '[]')
    elif mode in ('html', 'rendered'):
        result.setdefault('html_selectors', {})[url] = expression
        if mode == 'rendered':
            result.setdefault('render_js', []).append(url)
    elif mode == 'feed':
        result.setdefault('feeds', []).append(url)
    elif mode != 'website':
        raise ValueError('Unknown source type')
    if new_items is None:
        new_items = mode == 'feed'
    if new_items:
        result.setdefault('new_items', []).append(url)
    if item_filter:
        result.setdefault('item_filters', {})[url] = item_filter
    if numeric_value != '':
        result.setdefault('numeric_filters', {})[url] = {
            'path': json.loads(numeric_path or '[]'), 'op': numeric_op,
            'value': float(numeric_value)}
    if actions:
        result.setdefault('actions', {})[url] = actions
    validate_config(result)
    return result


def options(values, current):
    return ''.join(f'<option value="{esc(k)}"{" selected" if k == current else ""}>{esc(v)}</option>'
                   for k, v in values.items())


def workflow_form(config, token, url=None, preset=None):
    existing = url is not None
    url = url or ''
    mode, expression = 'website', ''
    if url in config.get('patterns', {}):
        mode, expression = 'regex', config['patterns'][url]
    elif url in config.get('json_paths', {}):
        mode, expression = 'json', json.dumps(config['json_paths'][url])
    elif url in config.get('html_selectors', {}):
        mode = 'rendered' if url in config.get('render_js', []) else 'html'
        expression = config['html_selectors'][url]
    elif url in config.get('feeds', []):
        mode = 'feed'
    if not existing and preset:
        mode, expression = preset['mode'], preset['expression']
    new = (preset['trigger'] == 'new') if not existing and preset else url in config.get('new_items', [])
    rule = config.get('numeric_filters', {}).get(url, {})
    text_filter = config.get('item_filters', {}).get(url, '')
    original = f'<input type="hidden" name="original" value="{esc(url)}">' if existing else ''
    form_id = 'edit-' + str(config['urls'].index(url)) if existing else 'create'
    return f'''
    <form method="post" action="/" class="builder" id="{form_id}">
      <input type="hidden" name="token" value="{esc(token)}">{original}
      <div class="flow">
        <section><h3>1 · Source</h3><label>URL<input name="url" type="url" required value="{esc(url)}" placeholder="https://example.com"></label>
          <label>Source type<select name="mode">{options(MODES, mode)}</select></label></section>
        <section><h3>2 · Extract</h3><label>CSS selector, regex or JSON path<input name="expression" value="{esc(expression)}" placeholder='["items"]'></label>
          <small>Example CSS: .product-title. Leave blank for whole pages and feeds.</small></section>
        <section><h3>3 · Detect &amp; filter</h3><label>Trigger<select name="trigger">{options({'change': 'Any change', 'new': 'New entries only'}, 'new' if new else 'change')}</select></label>
          <label>Text filter (optional regex)<input name="item_filter" value="{esc(text_filter)}"></label>
          <details {'open' if rule else ''}><summary>Numeric condition (JSON entries)</summary>
            <label>Field path<input name="numeric_path" value="{esc(json.dumps(rule['path']) if rule else '')}" placeholder='["price"]'></label>
            <div class="split"><label>Operator<select name="numeric_op">{options(OPERATORS, rule.get('op', 'lt'))}</select></label>
            <label>Value<input type="number" step="any" name="numeric_value" value="{esc(rule.get('value', ''))}"></label></div>
          </details></section>
        <section><h3>4 · Notify</h3><div class="action-builder" data-channels="{esc(','.join(CHANNELS))}">
          <label class="action-fallback">Actions (comma separated)<input name="actions" value="{esc(','.join(config.get('actions', {}).get(url, [])))}" placeholder="console,telegram"></label>
          <div class="action-controls" hidden></div></div>
          <small>Leave empty to use the process default. Credentials stay in environment variables.</small></section>
      </div>
      <button name="action" value="workflow">{'Save changes' if existing else 'Add workflow'}</button>
      {'<button class="secondary" name="action" value="delete" formnovalidate>Remove workflow</button>' if existing else ''}
    </form>'''


def history_panel(urls, history, history_error=False):
    labels = {'baseline': 'Baseline established', 'unchanged': 'No change',
              'notified': 'Notification sent', 'action_failed': 'Action failed', 'failed': 'Check failed'}
    names = {workflow_id(url): url for url in urls}
    rows = []
    for row in reversed(history or []):
        if row['workflow'] not in names:
            continue
        rows.append(f'<li><span class="run-source">{esc(names[row["workflow"]])}</span>'
                    f'<span class="run-status {esc(row["status"])}">{esc(labels[row["status"]])}</span>'
                    f'<small>{esc(row["time"])}{(" · " + esc(row["detail"])) if row["detail"] else ""}</small></li>')
        if len(rows) >= 20:
            break
    body = '<p>History is unavailable. Check the monitor log.</p>' if history_error else (
        '<ul class="runs">' + ''.join(rows) + '</ul>' if rows else
        '<p>No checks recorded yet. Start the monitor to see its results here.</p>')
    return '<div class="panel"><h2>Recent checks</h2><p><a href="/">Refresh results</a> · Last 20 for configured workflows</p>' + body + '</div>'


def render(config, token, message='', preset=None, history=None, history_error=False):
    # A malformed local configuration can still be repaired in the raw JSON panel.
    try:
        validate_config(config)
        valid = True
    except (ValueError, TypeError, KeyError, OverflowError, re.error):
        valid = False
    if not isinstance(config, dict):
        config = {'urls': []}
    urls = config.get('urls', []) if valid else []
    cards = ''.join(f'<details class="workflow"><summary>{esc(url)}</summary>{workflow_form(config, token, url)}</details>' for url in urls)
    builder = workflow_form(config, token, preset=preset) if valid or config == {'urls': []} else ''
    template_links = ''.join(f'<a href="/?template={key}">{esc(item["label"])}</a>' for key, item in TEMPLATES.items())
    template_links += '<a href="/">Blank workflow</a>'
    hint = f'<p class="template-hint">{esc(preset["hint"])}</p>' if preset else ''
    token_field = f'<input type="hidden" name="token" value="{esc(token)}">'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Open Automation Hub</title><style>
    *{{box-sizing:border-box}}[hidden]{{display:none!important}}body{{margin:0;font:15px/1.5 system-ui,sans-serif;color:#172b39;background:#f2f5f6}}
    header{{background:#173d42;color:white;padding:22px max(18px,calc((100% - 1240px)/2));}}header h1{{margin:0;font-size:25px}}
    main{{max-width:1280px;margin:0 auto;padding:24px}}h2{{font-size:20px;margin:0 0 14px}}h3{{font-size:14px;margin:0 0 12px;color:#20665f}}
    .templates{{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}}.templates a{{color:#196c63;border:1px solid #a4bcbf;border-radius:6px;padding:7px 11px;text-decoration:none}}.templates a:focus-visible{{outline:3px solid #e5a13e;outline-offset:2px}}.template-hint{{color:#526773;font-size:13px}}
    .panel,.workflow{{background:white;border:1px solid #cddbdc;border-radius:12px;padding:20px;margin-bottom:16px}}
    .workflow summary{{font-weight:600;overflow-wrap:anywhere;cursor:pointer}}.workflow .builder{{margin-top:16px}}
    .flow{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:20px;margin-bottom:15px}}
    section{{position:relative;background:#f7faf9;border:1px solid #cddbdc;border-radius:9px;padding:14px;min-width:0}}
    section:not(:last-child)::after{{content:'→';position:absolute;right:-18px;top:18px;color:#447875;font-size:18px}}
    label{{display:block;font-weight:600;font-size:13px;margin:0 0 10px}}input,select,textarea{{display:block;width:100%;margin-top:4px;padding:9px;border:1px solid #a4bcbf;border-radius:6px;font:inherit;background:white;color:#172b39}}
    small{{color:#526773}}section p{{margin:0 0 6px}}.split{{display:flex;gap:8px}}.split label{{min-width:0;flex:1}}
    button{{background:#196c63;color:white;font-weight:600;font:inherit;border:0;border-radius:7px;padding:10px 15px;cursor:pointer;margin-right:8px}}button.secondary{{background:#edf2f2;color:#25474a}}
    button:focus-visible,input:focus-visible,summary:focus-visible,select:focus-visible{{outline:3px solid #e5a13e;outline-offset:2px}}
    textarea{{min-height:250px;font-family:monospace}}.settings{{display:flex;gap:20px;align-items:end;flex-wrap:wrap}}.settings input[type=checkbox]{{display:inline;width:auto;margin-right:8px}}
    .notice{{padding:12px 16px;background:#e4f2ed;border-radius:8px;overflow-wrap:anywhere}}details summary{{cursor:pointer}}
    @media(max-width:950px){{.flow{{grid-template-columns:1fr 1fr}}section::after{{display:none}}}}@media(max-width:540px){{main{{padding:12px}}.flow{{grid-template-columns:1fr}}.panel{{padding:14px}}}}
    .runs{{padding:0;list-style:none;margin:0}}.runs li{{display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;border-top:1px solid #dbe4e4;padding:10px 0}}.run-source{{flex:1 1 300px;overflow-wrap:anywhere;min-width:0}}.run-status{{border-radius:5px;padding:3px 7px;background:#e4f2ed}}.run-status.failed,.run-status.action_failed{{background:#fce5e3;color:#842b26}}.runs small{{flex:0 1 auto;overflow-wrap:anywhere}}
    .action-list{{list-style:none;padding:0;margin:8px 0}}.action-list li{{background:white;border:1px solid #a4bcbf;border-radius:6px;margin-bottom:6px;padding:7px;cursor:grab;overflow-wrap:anywhere}}.action-list li:focus-within{{outline:2px solid #a4bcbf}}.action-list button,.action-controls>button{{font-size:12px;padding:5px 7px;margin:4px 4px 0 0}}.action-controls select{{margin-bottom:4px}}button:disabled{{opacity:.45;cursor:default}}
    </style><script src="/editor.js" defer></script></head><body><header><h1>Open Automation Hub</h1><span>Local workflow editor</span></header>
    <main>{f'<p role="status" class="notice">{esc(message)}</p>' if message else ''}
    <div class="panel"><h2>New workflow</h2>{f'<nav aria-label="Workflow templates" class="templates">{template_links}</nav>{hint}' if builder else ""}{builder or '<p>Repair the configuration in Advanced JSON before adding workflows.</p>'}</div>
    {history_panel(urls, history, history_error)}
    <h2>Saved workflows · {len(urls)}</h2>{cards or '<p>No valid workflows configured.</p>'}
    {f'<div class="panel"><h2>Monitor settings</h2><form method="post" action="/" class="settings">{token_field}<label>Polling interval (seconds)<input type="number" min="30" name="interval" required value="{esc(config.get("interval_seconds",300))}"></label><label><input type="checkbox" name="details" value="yes" {"checked" if config.get("include_details") else ""}>Include entry previews</label><button name="action" value="settings">Save settings</button></form></div>' if valid else ''}
    <details class="panel" {'open' if not valid and config != {'urls': []} else ''}><summary>Advanced JSON</summary><form method="post" action="/">{token_field}
    <label for="config">Workflow configuration</label><textarea id="config" name="config">{esc(json.dumps(config, indent=2))}</textarea>
    <button name="action" value="json">Validate and save</button></form></details>
    <p>Restart the monitor after saving a configuration. The editor does not execute workflows.</p></main></body></html>'''


def read_config(path):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'urls': []}


def save_config(path, config):
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.oah-config-', delete=False) as handle:
            temp = Path(handle.name)
            json.dump(config, handle, indent=2, allow_nan=False)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def handler_for(path, token, host, state_path=None):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(10)

        def respond(self, status, message='', preset=None):
            try:
                config = read_config(path)
            except (ValueError, OSError):
                config = {'urls': []}
                message = message or 'Could not read configuration; save a valid replacement.'
            try:
                history = read_history(history_path(state_path)) if state_path is not None else []
                history_error = False
            except (OSError, ValueError, TypeError):
                history, history_error = [], True
            body = render(config, token, message, preset, history, history_error).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def permitted(self):
            return self.headers.get('Host') == host and self.path == '/'

        def do_GET(self):
            try:
                parts = urlsplit(self.path)
            except ValueError:
                self.send_error(400)
                return
            if self.headers.get('Host') != host or parts.netloc:
                self.send_error(403)
                return
            if parts.path == '/editor.js' and not parts.query:
                try:
                    body = Path(__file__).with_name('editor.js').read_bytes()
                except OSError:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/javascript; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers()
                self.wfile.write(body)
                return
            if parts.path != '/':
                self.send_error(403)
                return
            try:
                query = parse_qs(parts.query, keep_blank_values=True, max_num_fields=1)
                if query and (set(query) != {'template'} or len(query['template']) != 1 or
                              query['template'][0] not in TEMPLATES):
                    raise ValueError('Invalid template')
            except ValueError:
                self.send_error(400)
                return
            self.respond(200, preset=TEMPLATES.get(query['template'][0]) if query else None)

        def do_POST(self):
            if not self.permitted() or self.headers.get('Origin', f'http://{host}') != f'http://{host}':
                self.send_error(403)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1000000:
                    raise ValueError('Invalid form size')
                if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
                    raise ValueError('Unsupported form encoding')
                form = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True, max_num_fields=15)
                if any(len(v) != 1 for v in form.values()):
                    raise ValueError('Repeated form fields')
                get = lambda key, default='': form.get(key, [default])[0]
                if not secrets.compare_digest(get('token'), token):
                    self.send_error(403)
                    return
                action = get('action', 'json' if 'config' in form else 'workflow')
                if action == 'json':
                    config = json.loads(get('config'))
                else:
                    config = read_config(path)
                    if action == 'delete':
                        config = remove_workflow(config, get('original'))
                    elif action == 'settings':
                        config['interval_seconds'] = int(get('interval'))
                        config['include_details'] = get('details') == 'yes'
                    elif action == 'workflow':
                        config = add_workflow(config, get('url'), get('mode'), get('expression'),
                            new_items=get('trigger') == 'new', item_filter=get('item_filter'),
                            numeric_path=get('numeric_path'), numeric_op=get('numeric_op'),
                            numeric_value=get('numeric_value'), original=get('original') or None,
                            actions=[c.strip() for c in get('actions').split(',')] if get('actions').strip() else [])
                    else:
                        raise ValueError('Unknown action')
                validate_config(config)
                save_config(path, config)
            except (ValueError, KeyError, TypeError, OverflowError, re.error, OSError):
                self.respond(400, 'Invalid configuration or save failed. No changes saved.')
                return
            self.respond(200, 'Configuration saved. Restart the monitor to apply it.')
    return Handler


def main():
    parser = argparse.ArgumentParser(description='Local workflow editor')
    parser.add_argument('--config', type=Path, default=Path('config.json'))
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--state', type=Path, default=Path('state.json'))
    parser.add_argument('--open-browser', action='store_true')
    args = parser.parse_args()
    host = f'127.0.0.1:{args.port}'
    with HTTPServer(('127.0.0.1', args.port), handler_for(args.config, secrets.token_hex(32), host, args.state)) as server:
        print(f'Open http://{host}', flush=True)
        if args.open_browser:
            try:
                webbrowser.open(f'http://{host}')
            except webbrowser.Error:
                print('Open the address manually.', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
