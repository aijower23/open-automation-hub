import hashlib
import json
import os
import time
import logging
import re
import argparse
import xml.etree.ElementTree as ET
import operator
import math
import smtplib
import ssl
import tempfile
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlsplit


from html_monitor import extract_text, parse_selector, fetch_rendered

VERSION = '0.2.0rc2.dev0'


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def fetch(url):
    if urlsplit(url).scheme not in ('http', 'https'):
        raise ValueError('Only HTTP and HTTPS URLs are supported')
    with urlopen(Request(url, headers={'User-Agent': f'OpenAutomationHub/{VERSION}'}), timeout=20) as response:
        return response.read(5_000_001)


def notify_telegram(message):
    token, chat = os.getenv('TELEGRAM_BOT_TOKEN'), os.getenv('TELEGRAM_CHAT_ID')
    if not token and not chat:
        print(message, flush=True)
        return
    if not token or not chat:
        raise ValueError('Set both Telegram environment variables')
    payload = urlencode({'chat_id': chat, 'text': message}).encode()
    with urlopen(f'https://api.telegram.org/bot{token}/sendMessage', data=payload, timeout=20) as response:
        if not json.load(response).get('ok'):
            raise RuntimeError('Telegram rejected notification')


def post_json(url, payload):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username is not None:
        raise ValueError('Webhook must be an HTTPS URL without user credentials')
    request = Request(url, data=json.dumps(payload).encode(),
                      headers={'Content-Type': 'application/json'}, method='POST')
    with urlopen(request, timeout=20) as response:
        if not 200 <= response.status < 300:
            raise RuntimeError('Webhook rejected notification')


def notify_email(message):
    host, sender, recipient = (os.environ[k] for k in
                               ('SMTP_HOST', 'SMTP_FROM', 'SMTP_TO'))
    email = EmailMessage()
    email['From'], email['To'], email['Subject'] = sender, recipient, 'Open Automation Hub'
    email.set_content(message)
    with smtplib.SMTP_SSL(host, int(os.getenv('SMTP_PORT', '465')),
                          timeout=20, context=ssl.create_default_context()) as client:
        if os.getenv('SMTP_USER'):
            client.login(os.environ['SMTP_USER'], os.environ['SMTP_PASSWORD'])
        client.send_message(email)


CHANNELS = ('console', 'telegram', 'email', 'discord', 'webhook')


def notify(message, channel=None):
    explicit = channel is not None
    channel = channel if explicit else os.getenv('OAH_NOTIFICATION_CHANNEL', 'telegram')
    if explicit and channel == 'telegram' and not (os.getenv('TELEGRAM_BOT_TOKEN') and os.getenv('TELEGRAM_CHAT_ID')):
        raise ValueError('Explicit Telegram action requires credentials')
    if channel == 'telegram':
        notify_telegram(message)
    elif channel == 'console':
        print(message, flush=True)
    elif channel == 'email':
        notify_email(message)
    elif channel == 'discord':
        post_json(os.environ['DISCORD_WEBHOOK_URL'],
                  {'content': message[:1900], 'allowed_mentions': {'parse': []}})
    elif channel == 'webhook':
        post_json(os.environ['OAH_WEBHOOK_URL'], {'message': message})
    else:
        raise ValueError('Unknown notification channel')


def feed_entries(data):
    if re.search(br'<!\s*(DOCTYPE|ENTITY)', data, re.I) or b'\x00' in data:
        raise ValueError('Unsupported XML declaration or encoding')
    root = ET.fromstring(data)
    if root.tag == 'rss':
        nodes = root.findall('./channel/item')
    elif root.tag == '{http://www.w3.org/2005/Atom}feed':
        nodes = root.findall('{http://www.w3.org/2005/Atom}entry')
    else:
        raise ValueError('Expected RSS 2.0 or Atom feed')
    entries = []
    for node in nodes:
        fields = {child.tag.rsplit('}', 1)[-1]: child.text or child.get('href', '')
                  for child in node}
        entries.append({k: fields[k] for k in ('id', 'guid', 'title', 'link') if k in fields})
    return entries


OPS = {'lt': operator.lt, 'le': operator.le, 'eq': operator.eq,
       'ge': operator.ge, 'gt': operator.gt}


def numeric_match(item, rule):
    try:
        for part in rule['path']:
            item = item[part]
    except (KeyError, IndexError, TypeError):
        return False
    return type(item) in (int, float) and OPS[rule['op']](item, rule['value'])


class ActionDeliveryError(RuntimeError):
    pass


def apply_snapshot(key, snapshot, state, message_for, notifier, actions, action_notifier):
    # Discard baselines of actions removed from this extraction, so re-adding
    # a channel starts from the current observation instead of stale history.
    inactive = [json.dumps(['action', c, key]) for c in CHANNELS if c not in (actions or ())]
    baseline = key not in state
    notified = False
    if not actions:
        if not baseline:
            message = message_for(state[key])
            if message:
                notifier(message)
                notified = True
        state[key] = snapshot
        for action_key in inactive:
            state.pop(action_key, None)
        return 'baseline' if baseline else 'notified' if notified else 'unchanged'
    for action_key in inactive:
        state.pop(action_key, None)
    failed = []
    for channel in actions:
        action_key = json.dumps(['action', channel, key])
        previous = state.get(action_key, state.get(key))
        if previous is not None:
            message = message_for(previous)
            if message:
                try:
                    action_notifier(message, channel)
                    notified = True
                except Exception:
                    state[action_key] = previous
                    failed.append(channel)
                    continue
        state[action_key] = snapshot
    state[key] = snapshot
    if failed:
        raise ActionDeliveryError(', '.join(failed))
    return 'baseline' if baseline else 'notified' if notified else 'unchanged'


def check(url, state, fetcher=fetch, notifier=notify, pattern=None, json_path=None, new_items=False, item_filter=None, include_details=False, feed=False, numeric_filter=None, selector=None, render_js=False, actions=None, action_notifier=notify):
    data = fetch_rendered(url, selector) if render_js else fetcher(url)
    if len(data) > 5_000_000:
        raise ValueError('Response exceeds 5 MB')
    key = url
    if pattern is not None:
        matches = [match.group(0) for match in re.finditer(pattern, data.decode('utf-8'))]
        if not matches and not new_items:
            raise ValueError('Monitoring pattern matched no content')
        data = json.dumps(matches, ensure_ascii=False).encode('utf-8')
        key = json.dumps([url, pattern])
    if json_path is not None:
        value = json.loads(data)
        for part in json_path:
            value = value[part]
        data = json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
        key = json.dumps([url, 'json', json_path])
    if feed:
        items = feed_entries(data)
        data = json.dumps(items, sort_keys=True).encode()
        key = json.dumps([url, 'feed'])
    if selector is not None:
        items = extract_text(data, selector)
        if not items:
            raise ValueError('CSS selector matched no elements')
        data = json.dumps(items, ensure_ascii=False).encode('utf-8')
        key = json.dumps([url, 'html', selector, render_js])
    if new_items:
        if feed or selector is not None:
            pass
        elif json_path is not None:
            items = json.loads(data)
            if not isinstance(items, list):
                raise ValueError('New-item monitoring requires a JSON array')
        elif pattern is not None:
            items = matches
        else:
            raise ValueError('New-item monitoring requires structured extraction')
        if numeric_filter is not None:
            items = [item for item in items if numeric_match(item, numeric_filter)]
            key = json.dumps([key, numeric_filter], sort_keys=True)
        encoded = {json.dumps(item, sort_keys=True, ensure_ascii=False,
                              allow_nan=False) for item in items}
        if item_filter is not None:
            encoded = {item for item in encoded if re.search(item_filter, item)}
        key = json.dumps([key, 'new_items']) if item_filter is None else json.dumps([key, 'new_items', item_filter])
        def new_message(previous):
            added = sorted(encoded - set(previous))
            if added:
                message = f'New entries ({len(added)}): {url}'
                if include_details:
                    details = '\n'.join('- ' + item[:300] for item in added[:10])
                    message = (message + '\n' + details)[:3500]
                return message
            return None
        return apply_snapshot(key, sorted(encoded), state, new_message, notifier, actions, action_notifier)
    digest = fingerprint(data)
    return apply_snapshot(key, digest, state,
                   lambda previous: f'Website changed: {url}' if previous != digest else None,
                   notifier, actions, action_notifier)


def validate_config(config):
    if not isinstance(config, dict):
        raise ValueError('Configuration must be a JSON object')
    interval = config.get('interval_seconds', 300)
    if type(interval) is not int or interval < 30:
        raise ValueError('Interval must be an integer of at least 30 seconds')
    urls = config.get('urls')
    if not isinstance(urls, list) or not urls:
        raise ValueError('Provide a non-empty list of URLs')
    for url in urls:
        if not isinstance(url, str):
            raise ValueError('Each URL must be a string')
        parts = urlsplit(url)
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise ValueError('Each URL must be an absolute HTTP or HTTPS URL')
        if parts.username is not None or parts.password is not None:
            raise ValueError('Credentials in URLs are not supported')
    if len(set(urls)) != len(urls):
        raise ValueError('Duplicate URLs are not supported')
    patterns = config.get('patterns', {})
    if not isinstance(patterns, dict):
        raise ValueError('Patterns must be an object mapping URLs to regex strings')
    for url, pattern in patterns.items():
        if url not in urls or not isinstance(pattern, str) or not pattern:
            raise ValueError('Each pattern must belong to a configured URL')
        re.compile(pattern)
    paths = config.get('json_paths', {})
    if not isinstance(paths, dict):
        raise ValueError('json_paths must be an object')
    for url, path in paths.items():
        if url not in urls or url in patterns or not isinstance(path, list):
            raise ValueError('JSON paths require a configured URL without a regex pattern')
        if any(type(part) not in (str, int) or
               (type(part) is int and part < 0) for part in path):
            raise ValueError('JSON path segments must be strings or non-negative integers')
    feeds = config.get('feeds', [])
    if not isinstance(feeds, list) or any(
            not isinstance(url, str) or url not in urls or url in patterns or url in paths
            for url in feeds):
        raise ValueError('feeds must list configured URLs without other extraction')
    selectors = config.get('html_selectors', {})
    if not isinstance(selectors, dict):
        raise ValueError('html_selectors must be an object')
    for url, selector in selectors.items():
        if url not in urls or url in patterns or url in paths or url in feeds:
            raise ValueError('HTML selectors must use a configured URL without other extraction')
        parse_selector(selector)
    rendered = config.get('render_js', [])
    if not isinstance(rendered, list) or any(
            not isinstance(url, str) or url not in selectors for url in rendered):
        raise ValueError('render_js requires HTML selectors')
    item_urls = config.get('new_items', [])
    if not isinstance(item_urls, list) or any(
            not isinstance(url, str) or (url not in patterns and url not in paths and url not in feeds and url not in selectors)
            for url in item_urls):
        raise ValueError('new_items must list URLs with structured extraction')
    filters = config.get('item_filters', {})
    if not isinstance(filters, dict):
        raise ValueError('item_filters must be an object')
    for url, pattern in filters.items():
        if url not in item_urls or not isinstance(pattern, str) or not pattern:
            raise ValueError('Item filters require new-item monitoring and a regex')
        re.compile(pattern)
    if type(config.get('include_details', False)) is not bool:
        raise ValueError('include_details must be a boolean')
    rules = config.get('numeric_filters', {})
    if not isinstance(rules, dict):
        raise ValueError('numeric_filters must be an object')
    for url, rule in rules.items():
        if (url not in item_urls or url not in paths or not isinstance(rule, dict)
                or not isinstance(rule.get('path'), list)
                or any(type(p) not in (str, int) or (type(p) is int and p < 0) for p in rule['path'])
                or not isinstance(rule.get('op'), str) or rule['op'] not in OPS
                or type(rule.get('value')) not in (int, float)
                or not math.isfinite(rule['value'])):
            raise ValueError('Invalid numeric filter')
    actions = config.get('actions', {})
    if not isinstance(actions, dict):
        raise ValueError('actions must be an object')
    for url, channels in actions.items():
        if (url not in urls or not isinstance(channels, list) or not channels
                or any(not isinstance(c, str) or c not in CHANNELS for c in channels)
                or len(set(channels)) != len(channels)):
            raise ValueError('Actions require a configured URL and unique supported channels')
    return interval


HISTORY_LIMIT = 200
HISTORY_STATUSES = ('baseline', 'unchanged', 'notified', 'action_failed', 'failed')


def history_path(state_path):
    return state_path.with_name(state_path.name + '.history.json')


def workflow_id(url):
    return fingerprint(url.encode('utf-8'))


def read_history(path):
    if not path.exists():
        return []
    with path.open(encoding='utf-8') as handle:
        raw = handle.read(250_001)
    if len(raw) > 250_000:
        raise ValueError('History exceeds size limit')
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) > HISTORY_LIMIT:
        raise ValueError('Invalid history')
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get('workflow'), str)
                or not re.fullmatch(r'[0-9a-f]{64}', row['workflow'])
                or row.get('status') not in HISTORY_STATUSES
                or not isinstance(row.get('time'), str) or len(row['time']) > 40
                or not isinstance(row.get('detail'), str) or len(row['detail']) > 150):
            raise ValueError('Invalid history record')
    return rows


def record_history(path, url, status, detail=''):
    rows = read_history(path)
    rows.append({'workflow': workflow_id(url), 'status': status,
                 'time': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                 'detail': detail[:150]})
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix='.oah-history-', delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(rows[-HISTORY_LIMIT:], handle, ensure_ascii=True)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description='Monitor HTTP resources for changes')
    parser.add_argument('--version', action='version', version=f'Open Automation Hub {VERSION}')
    parser.add_argument('--check-config', action='store_true', help='Validate configuration without contacting any URL')
    parser.add_argument('--once', action='store_true', help='Run one polling cycle and exit')
    parser.add_argument('--config', type=Path, default=Path('config.json'))
    parser.add_argument('--state', type=Path, default=Path('state.json'))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        config = json.loads(args.config.read_text(encoding='utf-8'))
        interval = validate_config(config)
    except (OSError, ValueError, TypeError, OverflowError, re.error) as exc:
        logging.error('Invalid or unreadable configuration (%s)', type(exc).__name__)
        return 2
    if args.check_config:
        print('Configuration valid.')
        return 0
    path = args.state
    try:
        state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        if not isinstance(state, dict) or any(
            not isinstance(v, str) and not (isinstance(v, list) and all(isinstance(i, str) for i in v))
            for v in state.values()
        ):
            raise ValueError('Invalid state structure')
    except (OSError, ValueError) as exc:
        logging.error('Invalid or unreadable state (%s); back it up before recovery', type(exc).__name__)
        return 2
    while True:
        failed = False
        for url in config['urls']:
            delivery_failed = False
            status, detail = 'failed', ''
            try:
                try:
                    status = check(url, state, pattern=config.get('patterns', {}).get(url),
                          json_path=config.get('json_paths', {}).get(url),
                          new_items=url in config.get('new_items', []),
                          item_filter=config.get('item_filters', {}).get(url),
                          include_details=config.get('include_details', False),
                          feed=url in config.get('feeds', []),
                          numeric_filter=config.get('numeric_filters', {}).get(url),
                          selector=config.get('html_selectors', {}).get(url),
                          render_js=url in config.get('render_js', []),
                          actions=config.get('actions', {}).get(url))
                except ActionDeliveryError as exc:
                    delivery_failed = failed = True
                    status, detail = 'action_failed', str(exc)
                    logging.warning('Actions failed: %s', exc)
                temp = path.with_name(path.name + '.tmp')
                temp.write_text(json.dumps(state, indent=2), encoding='utf-8')
                temp.replace(path)
                if not delivery_failed:
                    logging.info('Check completed')
            except Exception as exc:
                failed = True
                status, detail = 'failed', type(exc).__name__
                logging.warning('Check failed (%s)', type(exc).__name__)
            try:
                record_history(history_path(path), url, status, detail)
            except (OSError, ValueError, TypeError) as exc:
                logging.warning('History unavailable (%s)', type(exc).__name__)
        if args.once:
            return int(failed)
        time.sleep(interval)


if __name__ == '__main__':
    raise SystemExit(main())
