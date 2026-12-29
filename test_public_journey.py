"""Run with python3 test_public_journey.py. Does not provision accounts or spend money."""
from html.parser import HTMLParser
from pathlib import Path
import runpy
import tempfile
import unittest
from urllib.parse import urlsplit

BASE = Path(__file__).resolve().parent
BUILD = BASE / 'public-site-build.py'
EXPECTED = ['/account/signup', '/plans', '/account/tenants', '/account/recover']


class Page(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.ids = set()
        self.routes = []
        self.assets = []
        self.inside = False
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.add(attrs['id'])
        if attrs.get('id') == 'service-journey':
            self.inside = True
        if self.inside and tag == 'a':
            self.routes.append(attrs['href'])
        if tag == 'script' and 'src' in attrs:
            self.assets.append(attrs['src'])
        if tag == 'link' and attrs.get('rel') == 'stylesheet':
            self.assets.append(attrs['href'])

    def handle_endtag(self, tag):
        if tag == 'section':
            self.inside = False


class PublicJourney(unittest.TestCase):
    def test_experience(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            runpy.run_path(str(BUILD))['build']('https://app.example.org', output)
            page = (output / 'index.html').read_text(encoding='utf-8')
            self.assertEqual(page.count('src="experience.js"'), 1)
            script = (output / 'experience.js').read_text(encoding='utf-8')
            for token in ('language', 'theme', 'font', 'size', 'alerts', 'chat', 'guide', 'faq'):
                self.assertIn(token, script)
            for forbidden in ('innerHTML', 'fetch(', 'sendBeacon(', 'XMLHttpRequest'):
                self.assertNotIn(forbidden, script)
            self.assertIn('/assets/public-site/experience.js', (BASE / 'web/index.html').read_text(encoding='utf-8'))

    def test_build(self):
        module = runpy.run_path(str(BUILD))
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            origin = 'https://app.example.org'
            module['build'](origin, output)
            page = Page((output / 'index.html').read_text(encoding='utf-8'))
            self.assertEqual(page.routes, [origin + path if path.startswith('/') else path for path in EXPECTED])
            for route in page.routes:
                if route.startswith('#'):
                    self.assertIn(route[1:], page.ids)
            for asset in page.assets:
                self.assertTrue((output / urlsplit(asset).path.lstrip('/')).is_file(), asset)

    def test_invalid_app_origin(self):
        build = runpy.run_path(str(BUILD))['build']
        with tempfile.TemporaryDirectory() as directory:
            for origin in ['http://app.example.org', 'https://user@example.org', 'https://example.org?ref=1']:
                with self.subTest(origin=origin), self.assertRaises(ValueError):
                    build(origin, directory)


if __name__ == '__main__':
    unittest.main()
