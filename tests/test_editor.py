import unittest
from editor import render

class EditorTests(unittest.TestCase):
    def test_escapes_untrusted_configuration(self):
        page = render({'urls':['</textarea><script>alert(1)</script>']}, 'token')
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)

    def test_form_token(self):
        self.assertIn('value="abc123"', render({}, 'abc123'))

    def test_add_feed_workflow(self):
        from editor import add_workflow
        url = 'https://example.com/feed'
        config = add_workflow({'urls': []}, url, 'feed', '')
        self.assertEqual(config['new_items'], [url])

    def test_add_json_workflow(self):
        from editor import add_workflow
        url = 'https://example.com/api'
        config = add_workflow({'urls': []}, url, 'json', '["status"]')
        self.assertEqual(config['json_paths'][url], ['status'])

    def test_duplicate_url_rejected(self):
        from editor import add_workflow
        with self.assertRaises(ValueError):
            add_workflow({'urls': ['https://example.com']}, 'https://example.com', 'website', '')


    def test_template_prefills_without_writing(self):
        from editor import TEMPLATES
        page = render({'urls': []}, 'token', preset=TEMPLATES['listings'])
        self.assertIn('value="html" selected', page)
        self.assertIn('value=".listing-title"', page)
        self.assertIn('value="new" selected', page)
        self.assertIn('action="/"', page)
        self.assertIn('Replace the sample CSS selector', page)
