import unittest
from monitor import check, validate_config

class MonitorTests(unittest.TestCase):
    def test_baseline_and_change(self):
        state, messages = {}, []
        check('https://example.com', state, lambda _: b'old', messages.append)
        self.assertEqual(messages, [])
        check('https://example.com', state, lambda _: b'old', messages.append)
        self.assertEqual(messages, [])
        check('https://example.com', state, lambda _: b'new', messages.append)
        self.assertEqual(len(messages), 1)

    def test_failed_notification_preserves_state(self):
        state = {}
        check('url', state, lambda _: b'old', print)
        old = state.copy()
        def fail(_):
            raise RuntimeError('offline')
        with self.assertRaises(RuntimeError):
            check('url', state, lambda _: b'new', fail)
        self.assertEqual(state, old)

    def test_valid_config(self):
        self.assertEqual(validate_config({'urls': ['https://example.com']}), 300)

    def test_invalid_configs(self):
        for config in ([], {}, {'urls': []}, {'urls': ['ftp://example.com']},
                       {'urls': ['https://']}, {'urls': [42]},
                       {'urls': ['https://user:pass@example.com']},
                       {'urls': ['https://example.com'], 'interval_seconds': 29},
                       {'urls': ['https://example.com'], 'interval_seconds': '300'}):
            with self.subTest(config=config):
                with self.assertRaises(ValueError):
                    validate_config(config)

    def test_oversized_response(self):
        state = {}
        with self.assertRaises(ValueError):
            check('https://example.com', state, lambda _: b'x' * 5_000_001)
        self.assertEqual(state, {})

    def test_selective_monitoring(self):
        state, messages = {}, []
        url = 'https://example.com'
        for body in (b'noise1 <price>10</price>', b'noise2 <price>10</price>',
                     b'noise3 <price>20</price>'):
            check(url, state, lambda _: body, messages.append, pattern=r'<price>\d+</price>')
        self.assertEqual(len(messages), 1)

    def test_missing_pattern_preserves_state(self):
        state = {}
        with self.assertRaises(ValueError):
            check('url', state, lambda _: b'no match', pattern='price')
        self.assertEqual(state, {})

    def test_json_monitoring(self):
        state, messages = {}, []
        for body in (b'{"value":{"a":1,"b":2},"noise":0}',
                     b'{"value":{"b":2,"a":1},"noise":1}',
                     b'{"value":{"a":3,"b":2}}'):
            check('url', state, lambda _: body, messages.append, json_path=['value'])
        self.assertEqual(len(messages), 1)

    def test_missing_json_path_preserves_state(self):
        state = {}
        with self.assertRaises(KeyError):
            check('url', state, lambda _: b'{}', json_path=['missing'])
        self.assertEqual(state, {})

    def test_json_config(self):
        url = 'https://example.com'
        self.assertEqual(validate_config({'urls': [url], 'json_paths': {url: ['items', 0]}}), 300)
        with self.assertRaises(ValueError):
            validate_config({'urls': [url], 'json_paths': {url: [-1]}})

    def test_new_entries(self):
        state, messages = {}, []
        for body in (b'["a","b"]', b'["b","a"]', b'["b"]', b'["b","c"]'):
            check('url', state, lambda _: body, messages.append,
                  json_path=[], new_items=True)
        self.assertEqual(messages, ['New entries (1): url'])

    def test_new_entries_empty_baseline(self):
        state, messages = {}, []
        for body in (b'[]', b'["first"]'):
            check('url', state, lambda _: body, messages.append,
                  json_path=[], new_items=True)
        self.assertEqual(len(messages), 1)

    def test_filtered_entries_with_details(self):
        state, messages = {}, []
        for body in (b'[]', b'["other"]', b'["other","wanted item"]'):
            check('url', state, lambda _: body, messages.append,
                  json_path=[], new_items=True, item_filter='wanted',
                  include_details=True)
        self.assertEqual(len(messages), 1)
        self.assertIn('wanted item', messages[0])
        self.assertNotIn('other', messages[0])

    def test_filter_requires_new_item_mode(self):
        url = 'https://example.com'
        with self.assertRaises(ValueError):
            validate_config({'urls': [url], 'item_filters': {url: 'wanted'}})
