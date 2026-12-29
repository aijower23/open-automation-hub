"""Lightweight, dependency-free text extraction for a documented CSS subset."""
import re
from html.parser import HTMLParser

IDENT = r'[A-Za-z_][A-Za-z0-9_-]*'
COMPOUND = re.compile(rf'(?:[A-Za-z][A-Za-z0-9-]*|\*)?(?:[.#]{IDENT})*')
VOID = set('area base br col embed hr img input link meta param source track wbr'.split())
HIDDEN = set('script style template'.split())


def parse_selector(selector):
    """Support tag, ID, class, descendant and direct-child combinations."""
    if not isinstance(selector, str) or not selector.strip() or len(selector) > 512:
        raise ValueError('Provide a CSS selector of 1–512 characters')
    parts = re.sub(r'\s*>\s*', ' > ', selector.strip()).split()
    steps = []
    relation = None
    for part in parts:
        if part == '>':
            if not steps or relation == '>':
                raise ValueError('Invalid CSS child combinator')
            relation = '>'
            continue
        if not COMPOUND.fullmatch(part):
            raise ValueError('Unsupported CSS selector; use tag, ID, class, space or >')
        names = re.findall(rf'([.#])({IDENT})', part)
        tag = re.split(r'[.#]', part, maxsplit=1)[0].lower()
        ids = [name for marker, name in names if marker == '#']
        if len(ids) > 1:
            raise ValueError('Use at most one ID per selector component')
        steps.append((relation, tag, ids[0] if ids else None,
                      {name for marker, name in names if marker == '.'}))
        relation = ' '
    if relation == '>' or not steps or len(steps) > 16:
        raise ValueError('Invalid or overly complex CSS selector')
    return steps


class TextExtractor(HTMLParser):
    def __init__(self, steps):
        super().__init__(convert_charrefs=True)
        self.steps = steps
        self.stack = []
        self.results = []
        self.active = []
        self.total = 0

    def handle_starttag(self, tag, attrs):
        if len(self.stack) >= 128:
            raise ValueError('HTML nesting exceeds limit')
        attrs = dict(attrs)
        classes = set((attrs.get('class') or '').split())
        hidden = tag in HIDDEN or bool(self.stack and self.stack[-1][3])
        matches = set()
        ancestors = self.stack[-1][2] | self.stack[-1][1] if self.stack else set()
        previous = self.stack[-1][1] if self.stack else set()
        for i, (relation, expected, ident, required) in enumerate(self.steps):
            if hidden or (expected not in ('', '*') and expected != tag):
                continue
            if ident is not None and attrs.get('id') != ident or not required <= classes:
                continue
            if i == 0 or i - 1 in (previous if relation == '>' else ancestors):
                matches.add(i)
        entry = None
        if len(self.steps) - 1 in matches:
            if len(self.results) >= 10000:
                raise ValueError('Too many matching HTML elements')
            entry = []
            self.results.append(entry)
        if tag not in VOID:
            self.stack.append((tag, matches, ancestors, hidden, entry))
            if entry is not None:
                self.active.append(entry)
        elif tag == 'br':
            self.handle_data(' ')

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                while len(self.stack) > i:
                    if self.stack.pop()[4] is not None:
                        self.active.pop()
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, data):
        if not self.active or self.stack[-1][3]:
            return
        self.total += len(data) * len(self.active)
        if self.total > 5_000_000:
            raise ValueError('Selected HTML text exceeds limit')
        for entry in self.active:
            entry.append(data)


def extract_text(data, selector):
    parser = TextExtractor(parse_selector(selector))
    parser.feed(data.decode('utf-8'))
    parser.close()
    return [' '.join(''.join(entry).split()) for entry in parser.results]


def fetch_rendered(url, selector):
    """Render a trusted HTTP(S) page in a fresh, optional Chromium context."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError('Install Playwright and Chromium for rendered HTML') from exc
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, chromium_sandbox=True)
        try:
            page = browser.new_page(accept_downloads=False)
            response = page.goto(url, wait_until='domcontentloaded', timeout=20000)
            if response is None or not response.ok:
                raise ValueError('Rendered page returned an unsuccessful HTTP response')
            page.locator('css=' + selector).first.wait_for(state='attached', timeout=15000)
            return page.content().encode('utf-8')
        finally:
            browser.close()
