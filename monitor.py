import hashlib
import json
import os
import time
import logging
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


def check(url, state, fetcher=fetch, notifier=notify):
    data = fetcher(url)
    if len(data) > 5_000_000:
        raise ValueError('Response exceeds 5 MB')
    digest = fingerprint(data)
    if url in state and state[url] != digest:
        notifier(f'Website changed: {url}')
    state[url] = digest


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
    return interval


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    config = json.loads(Path('config.json').read_text())
    interval = validate_config(config)
    path = Path('state.json')
    state = json.loads(path.read_text()) if path.exists() else {}
    while True:
        for url in config['urls']:
            try:
                check(url, state)
                temp = path.with_suffix('.tmp')
                temp.write_text(json.dumps(state, indent=2))
                temp.replace(path)
                logging.info('Check completed')
            except Exception as exc:
                logging.warning('Check failed (%s)', type(exc).__name__)
        time.sleep(interval)


if __name__ == '__main__':
    main()
