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

    def test_rss_new_entries(self):
        state, messages = {}, []
        for body in (b'<rss><channel/></rss>', b'<rss><channel><item><title>News</title></item></channel></rss>'):
            check('url', state, lambda _: body, messages.append, feed=True, new_items=True)
        self.assertEqual(len(messages), 1)

    def test_atom(self):
        from monitor import feed_entries
        self.assertEqual(feed_entries(b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>1</id></entry></feed>'), [{'id': '1'}])

    def test_reject_xml_entities(self):
        from monitor import feed_entries
        with self.assertRaises(ValueError):
            feed_entries(b'<!DOCTYPE rss><rss/>')

    def test_numeric_filter(self):
        state, messages = {}, []
        for body in (b'[]', b'[{"price":120}]', b'[{"price":80}]'):
            check('url', state, lambda _: body, messages.append, json_path=[],
                  new_items=True, numeric_filter={'path':['price'], 'op':'lt', 'value':100})
        self.assertEqual(len(messages), 1)

    def test_discord_notification(self):
        from unittest.mock import patch
        from monitor import notify
        with patch.dict('os.environ', {'OAH_NOTIFICATION_CHANNEL':'discord', 'DISCORD_WEBHOOK_URL':'https://example.com/hook'}), patch('monitor.post_json') as post:
            notify('hello')
            post.assert_called_once_with('https://example.com/hook', {'content':'hello', 'allowed_mentions':{'parse':[]}})

    def test_webhook_notification(self):
        from unittest.mock import patch
        from monitor import notify
        with patch.dict('os.environ', {'OAH_NOTIFICATION_CHANNEL':'webhook', 'OAH_WEBHOOK_URL':'https://example.com/hook'}), patch('monitor.post_json') as post:
            notify('hello')
            post.assert_called_once_with('https://example.com/hook', {'message':'hello'})

    def test_email_notification(self):
        from unittest.mock import patch
        from monitor import notify
        env = {'OAH_NOTIFICATION_CHANNEL':'email', 'SMTP_HOST':'example.com', 'SMTP_FROM':'a@example.com', 'SMTP_TO':'b@example.com'}
        with patch.dict('os.environ', env, clear=True), patch('monitor.smtplib.SMTP_SSL') as smtp:
            notify('hello')
            smtp.return_value.__enter__.return_value.send_message.assert_called_once()

    def test_insecure_webhook_rejected(self):
        from monitor import post_json
        with self.assertRaises(ValueError):
            post_json('http://example.com', {})

    def test_ordered_actions_and_partial_failure(self):
        from monitor import ActionDeliveryError
        url = 'https://example.com'
        state, calls = {}, []
        channels = ['console', 'email', 'webhook']
        def deliver(message, channel):
            calls.append(channel)
            if channel == 'email':
                raise RuntimeError('offline')
        check(url, state, lambda _: b'old', actions=channels, action_notifier=deliver)
        self.assertEqual(calls, [])
        with self.assertRaises(ActionDeliveryError):
            check(url, state, lambda _: b'new', actions=channels, action_notifier=deliver)
        self.assertEqual(calls, channels)
        calls.clear()
        check(url, state, lambda _: b'new', actions=channels,
              action_notifier=lambda message, channel: calls.append(channel))
        self.assertEqual(calls, ['email'])
        check(url, state, lambda _: b'new', actions=channels, action_notifier=deliver)
        self.assertEqual(calls, ['email'])

    def test_action_new_entries_and_old_config_migration(self):
        state, calls = {}, []
        url = 'https://example.com'
        check(url, state, lambda _: b'["a"]', json_path=[], new_items=True)
        check(url, state, lambda _: b'["a","b"]', json_path=[], new_items=True,
              actions=['console', 'email'], include_details=True,
              action_notifier=lambda message, channel: calls.append((channel, message)))
        self.assertEqual([c for c, _ in calls], ['console', 'email'])
        self.assertTrue(all('New entries (1)' in m and '"b"' in m for _, m in calls))

    def test_action_config_validation(self):
        url = 'https://example.com'
        self.assertEqual(validate_config({'urls': [url], 'actions': {url: ['console','email']}}), 300)
        for actions in ([], {url: []}, {url: 'email'}, {url: ['email','email']},
                        {url: ['unknown']}, {url: [{}]}, {'https://other.com': ['console']}):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                validate_config({'urls': [url], 'actions': actions})
