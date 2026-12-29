"""End-to-end smoke test for JavaScript-generated text (local HTTP only)."""
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monitor import check


class Source(BaseHTTPRequestHandler):
    value = '80'

    def do_GET(self):
        body = ('<html><body><main></main><script>setTimeout(() => {'
                'document.querySelector("main").innerHTML = '
                '"<p class=price>' + type(self).value + '</p>";}, 150);</script></body></html>').encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(body)


def main():
    with HTTPServer(('127.0.0.1', 0), Source) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}'
            state, messages = {}, []
            check(url, state, notifier=messages.append, selector='.price', render_js=True)
            assert not messages
            Source.value = '95'
            check(url, state, notifier=messages.append, selector='.price', render_js=True)
            assert messages == [f'Website changed: {url}']
        finally:
            server.shutdown()
            worker.join(5)
    print('Rendered monitoring smoke test passed')


if __name__ == '__main__':
    main()
