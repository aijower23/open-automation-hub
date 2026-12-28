import hashlib
import json
import os
import time
import logging
import re
import argparse
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlsplit


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def fetch(url):
    if urlsplit(url).scheme not in ('http', 'https'):
        raise ValueError('Only HTTP and HTTPS URLs are supported')
    with urlopen(Request(url, headers={'User-Agent': 'OpenAutomationHub/0.1'}), timeout=20) as response:
        return response.read(5_000_001)


def notify(message):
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


def check(url, state, fetcher=fetch, notifier=notify, pattern=None, json_path=None, new_items=False, item_filter=None, include_details=False):
    data = fetcher(url)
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
    if new_items:
        if json_path is not None:
            items = json.loads(data)
            if not isinstance(items, list):
                raise ValueError('New-item monitoring requires a JSON array')
        elif pattern is not None:
            items = matches
        else:
            raise ValueError('New-item monitoring requires structured extraction')
        encoded = {json.dumps(item, sort_keys=True, ensure_ascii=False,
                              allow_nan=False) for item in items}
        if item_filter is not None:
            encoded = {item for item in encoded if re.search(item_filter, item)}
        key = json.dumps([key, 'new_items']) if item_filter is None else json.dumps([key, 'new_items', item_filter])
        if key in state:
            added = sorted(encoded - set(state[key]))
            if added:
                message = f'New entries ({len(added)}): {url}'
                if include_details:
                    details = '\n'.join('- ' + item[:300] for item in added[:10])
                    message = (message + '\n' + details)[:3500]
                notifier(message)
        state[key] = sorted(encoded)
        return
    digest = fingerprint(data)
    if key in state and state[key] != digest:
        notifier(f'Website changed: {url}')
    state[key] = digest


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
    item_urls = config.get('new_items', [])
    if not isinstance(item_urls, list) or any(
            not isinstance(url, str) or (url not in patterns and url not in paths)
            for url in item_urls):
        raise ValueError('new_items must list URLs with regex or JSON extraction')
    filters = config.get('item_filters', {})
    if not isinstance(filters, dict):
        raise ValueError('item_filters must be an object')
    for url, pattern in filters.items():
        if url not in item_urls or not isinstance(pattern, str) or not pattern:
            raise ValueError('Item filters require new-item monitoring and a regex')
        re.compile(pattern)
    if type(config.get('include_details', False)) is not bool:
        raise ValueError('include_details must be a boolean')
    return interval


def main():
    parser = argparse.ArgumentParser(description='Monitor HTTP resources for changes')
    parser.add_argument('--once', action='store_true', help='Run one polling cycle and exit')
    parser.add_argument('--config', type=Path, default=Path('config.json'))
    parser.add_argument('--state', type=Path, default=Path('state.json'))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    config = json.loads(args.config.read_text(encoding='utf-8'))
    interval = validate_config(config)
    path = args.state
    state = json.loads(path.read_text()) if path.exists() else {}
    while True:
        failed = False
        for url in config['urls']:
            try:
                check(url, state, pattern=config.get('patterns', {}).get(url),
                      json_path=config.get('json_paths', {}).get(url),
                      new_items=url in config.get('new_items', []),
                      item_filter=config.get('item_filters', {}).get(url),
                      include_details=config.get('include_details', False))
                temp = path.with_name(path.name + '.tmp')
                temp.write_text(json.dumps(state, indent=2))
                temp.replace(path)
                logging.info('Check completed')
            except Exception as exc:
                failed = True
                logging.warning('Check failed (%s)', type(exc).__name__)
        if args.once:
            return int(failed)
        time.sleep(interval)


if __name__ == '__main__':
    raise SystemExit(main())
