import unittest
from editor import render

class EditorTests(unittest.TestCase):
    def test_escapes_untrusted_configuration(self):
        page = render({'urls':['</textarea><script>alert(1)</script>']}, 'token')
        self.assertNotIn('<script>', page)
        self.assertIn('&lt;script&gt;', page)

    def test_form_token(self):
        self.assertIn('value="abc123"', render({}, 'abc123'))
