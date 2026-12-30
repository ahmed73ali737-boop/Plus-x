"""Build a standalone public origin linked to this application's deployed base URL."""
import argparse
import html
from pathlib import Path
from urllib.parse import urlsplit
from shutil import copyfile

SITE = Path(__file__).resolve().parent / 'web/public-site'


def build(url, dest):
    base = urlsplit(url)
    if (not base.hostname or base.username or base.password or base.query or base.fragment
            or any(c.isspace() or c in '\\<>"\'' for c in url)
            or not (base.scheme == 'https' or
                    (base.scheme == 'http' and base.hostname in {'localhost','127.0.0.1','::1'}))):
        raise ValueError('Use the trusted HTTPS application base or a local development address')
    dest = Path(dest).resolve()
    if dest == SITE.resolve():
        raise ValueError('Build into a separate directory')
    dest.mkdir(parents=True, exist_ok=True)
    page = (SITE / 'index.html').read_text(encoding='utf-8')
    prefix = html.escape(url.rstrip('/'), quote=True)
    page = page.replace('data-native href="/', 'data-native href="' + prefix + '/')
    page = page.replace('data-catalog="/', 'data-catalog="' + prefix + '/')
    (dest / 'index.html').write_text(page, encoding='utf-8')
    for name in ['site.css', 'site.js', 'experience.js', 'alexandria.woff2', 'LICENSE-Alexandria.txt', 'conference.webp']:
        copyfile(SITE / name, dest / name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app_url')
    parser.add_argument('output')
    args = parser.parse_args()
    build(args.app_url, args.output)
