import unittest
from monitor import check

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
