"""Optional real-browser smoke test (Playwright is a development dependency)."""
import json
import hashlib
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as folder:
        config = Path(folder) / 'config.json'
        state = Path(folder) / 'state.json'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        address = f'http://127.0.0.1:{port}'
        process = subprocess.Popen([sys.executable, str(ROOT / 'editor.py'),
                                    '--config', str(config), '--state', str(state), '--port', str(port)])
        try:
            for _ in range(50):
                try:
                    urlopen(address, timeout=1).close()
                    break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Editor did not start')
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(viewport={'width': 1280, 'height': 960})
                page.goto(address)
                create = page.locator('#create')
                create.locator('[name=url]').fill('https://example.com/api')
                create.locator('[name=mode]').select_option('json')
                create.locator('[name=expression]').fill('["items"]')
                create.locator('[name=trigger]').select_option('new')
                create.locator('summary').click()
                create.locator('[name=numeric_path]').fill('["price"]')
                create.locator('[name=numeric_value]').fill('100')
                create.get_by_label('Notification channel').select_option('console')
                create.get_by_role('button', name='Add action').click()
                create.get_by_label('Notification channel').select_option('email')
                create.get_by_role('button', name='Add action').click()
                create.locator('[data-channel=email]').drag_to(create.locator('[data-channel=console]'))
                expect(create.locator('[name=actions]')).to_have_value('email,console')
                create.get_by_role('button', name='Add workflow').click()
                expect(page.get_by_role('status')).to_contain_text('Configuration saved.')
                assert json.loads(config.read_text())['numeric_filters']['https://example.com/api']['value'] == 100
                page.locator('.workflow summary').first.click()
                edit = page.locator('#edit-0')
                expect(edit.locator('[name=actions]')).to_have_value('email,console')
                edit.get_by_role('button', name='Up console').click()
                expect(edit.locator('[name=actions]')).to_have_value('console,email')
                edit.get_by_role('button', name='Remove email').click()
                expect(edit.locator('[name=actions]')).to_have_value('console')
                page.locator('#edit-0 [name=numeric_value]').fill('80')
                page.locator('#edit-0').get_by_role('button', name='Save changes').click()
                assert json.loads(config.read_text())['numeric_filters']['https://example.com/api']['value'] == 80
                assert json.loads(config.read_text())['actions']['https://example.com/api'] == ['console']
                page.locator('[name=interval]').fill('600')
                page.get_by_role('button', name='Save settings').click()
                assert json.loads(config.read_text())['interval_seconds'] == 600
                page.get_by_role('link', name='Price / availability').click()
                create = page.locator('#create')
                expect(create.locator('[name=mode]')).to_have_value('html')
                expect(create.locator('[name=expression]')).to_have_value('.price')
                create.locator('[name=url]').fill('https://example.org/catalog')
                create.locator('[name=mode]').select_option('rendered')
                create.locator('[name=expression]').fill('.price')
                create.get_by_role('button', name='Add workflow').click()
                expect(page.get_by_role('status')).to_contain_text('Configuration saved.')
                saved = json.loads(config.read_text())
                assert saved['html_selectors']['https://example.org/catalog'] == '.price'
                assert saved['render_js'] == ['https://example.org/catalog']
                state.with_name(state.name + '.history.json').write_text(json.dumps([{
                    'workflow': hashlib.sha256(b'https://example.com/api').hexdigest(),
                    'status': 'notified', 'time': '2026-12-29T11:00:00+00:00', 'detail': ''
                }]))
                page.get_by_role('link', name='Refresh results').click()
                expect(page.locator('.runs')).to_contain_text('Notification sent')
                page.set_viewport_size({'width': 390, 'height': 844})
                assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
                browser.close()
        finally:
            process.terminate()
            process.wait(timeout=10)
    print('Browser smoke test passed')


if __name__ == '__main__':
    main()
