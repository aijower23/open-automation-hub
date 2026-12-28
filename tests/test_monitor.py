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
