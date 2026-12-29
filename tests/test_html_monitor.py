import unittest
from unittest.mock import patch

from editor import add_workflow, remove_workflow, render
from html_monitor import extract_text, parse_selector
from monitor import check, validate_config


class HTMLMonitorTests(unittest.TestCase):
    def test_selectors_and_nested_text(self):
        data = b'<main id="shop"><div><p class="price sale">CHF <b>80</b></p></div><p class="price">90</p></main>'
        self.assertEqual(extract_text(data, '#shop .price'), ['CHF 80', '90'])
        self.assertEqual(extract_text(data, 'main > p.price'), ['90'])
        self.assertEqual(extract_text(data, 'p.price.sale'), ['CHF 80'])
        self.assertEqual(extract_text(b'<p>  A &amp; B <script>bad</script> C </p>', 'p'), ['A & B C'])

    def test_invalid_selectors(self):
        for selector in ('', 'div, p', 'a[href]', 'p:nth-child(2)', 'main >', '> p', 'p >> a'):
            with self.subTest(selector=selector), self.assertRaises(ValueError):
                parse_selector(selector)

    def test_selective_changes(self):
        state, messages = {}, []
        for body in (b'<p class="value">80</p><span>1</span>',
                     b'<p class="value"> 80 </p><span>2</span>',
                     b'<p class="value">90</p><span>2</span>'):
            check('url', state, lambda _: body, messages.append, selector='.value')
        self.assertEqual(messages, ['Website changed: url'])
        old = state.copy()
        with self.assertRaises(ValueError):
            check('url', state, lambda _: b'<p>broken</p>', messages.append, selector='.value')
        self.assertEqual(state, old)

    def test_html_new_items(self):
        state, messages = {}, []
        for body in (b'<li>A</li>', b'<li>A</li><li>B</li>', b'<li>B</li><li>A</li>'):
            check('url', state, lambda _: body, messages.append,
                  selector='li', new_items=True, include_details=True)
        self.assertEqual(len(messages), 1)
        self.assertIn('B', messages[0])

    def test_rendered_state_is_separate(self):
        state, messages = {}, []
        check('url', state, lambda _: b'<p>static</p>', messages.append, selector='p')
        with patch('monitor.fetch_rendered', return_value=b'<p>dynamic</p>') as fetch:
            check('url', state, notifier=messages.append, selector='p', render_js=True)
        fetch.assert_called_once_with('url', 'p')
        self.assertEqual(len(state), 2)
        self.assertEqual(messages, [])

    def test_config_and_editor_modes(self):
        url = 'https://example.com'
        config = add_workflow({'urls': []}, url, 'rendered', '.price', new_items=True)
        self.assertEqual(config['html_selectors'], {url: '.price'})
        self.assertEqual(config['render_js'], [url])
        self.assertIn('value="rendered" selected', render(config, 'token'))
        edited = add_workflow(config, url, 'html', 'p', original=url)
        self.assertEqual(edited['render_js'], [])
        self.assertEqual(remove_workflow(edited, url)['html_selectors'], {})
        for invalid in ({'urls': [url], 'render_js': [url]},
                        {'urls': [url], 'html_selectors': {url: 'p'}, 'patterns': {url: 'p'}},
                        {'urls': [url], 'html_selectors': {url: ':bad'}}):
            with self.assertRaises(ValueError):
                validate_config(invalid)

    def test_html_resource_bounds(self):
        with self.assertRaises(ValueError):
            extract_text(b'<div>' * 129, 'div')
        with self.assertRaises(ValueError):
            extract_text(b'<p>x</p>' * 10001, 'p')
