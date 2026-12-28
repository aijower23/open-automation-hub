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


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    config = json.loads(Path('config.json').read_text())
    interval = int(config.get('interval_seconds', 300))
    if interval < 30:
        raise ValueError('Minimum interval is 30 seconds')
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
