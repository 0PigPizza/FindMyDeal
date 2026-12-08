"""Serve local pages to the real search scripts, Firefox and geckodriver."""
import http.server
import importlib
import pathlib
import sys
import threading
import urllib.parse
from decimal import Decimal

sys.path.insert(0, str(pathlib.Path.cwd()))
source, config = sys.argv[1:]
market = importlib.import_module(f'{source}_search_test')
market.CONFIG = pathlib.Path(config)
market.PROFILE.mkdir(parents=True, exist_ok=True)
market.PROFILE.joinpath('user.js').write_text(
    'user_pref("network.captive-portal-service.enabled", false);\n'
    'user_pref("network.connectivity-service.enabled", false);\n'
)
domains = {'facebook': 'www.facebook.com', 'kijiji': 'www.kijiji.ca', 'ebay': 'www.ebay.ca'}
paths = {'facebook': '/marketplace/item/', 'kijiji': '/v-item/', 'ebay': '/itm/'}
links = [f'https://{domains[source]}{paths[source]}{800000000 + i}' for i in range(6)]
picture = {'facebook': 'example.fbcdn.net', 'kijiji': 'i.kijijistatic.com', 'ebay': 'i.ebayimg.com'}
image = f'https://{picture[source]}/memory-fixture.jpg'
description = 'Camera with original charger and case. ' * 20


class Fixture(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path.startswith(paths[source]):
            item = path.rsplit('/', 1)[-1]
            # Each detail page commits 16 MiB and delays its content so
            # overlapping tabs and browser sessions can be sampled.
            body = f"""
            <script>
            window.fixtureBytes = new Uint8Array(16 * 1024 * 1024);
            fixtureBytes.fill(7);
            setTimeout(() => document.body.innerHTML = `
              <meta property="og:image" content="{image}">
              <h1>Camera {item}</h1><p data-testid="vip-price">$125</p>
              <section><h2>Details</h2>
              <p data-testid="vip-description-wrapper">{description}</p>
              <p>Location is approximate</p></section>`, 650);
            </script>"""
        else:
            body = '<p data-testid="location-name">Canada</p>' + ''.join(
                f'<h3><a data-testid="listing-link" href="{link}">Camera</a></h3>' for link in links
            )
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *_):
        pass


with http.server.ThreadingHTTPServer(('127.0.0.1', 0), Fixture) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    navigate = market.WebDriver.navigate

    def local_url(url):
        parts = urllib.parse.urlsplit(url)
        return base + parts.path + ('?' + parts.query if parts.query else '')

    market.WebDriver.navigate = lambda driver, url: navigate(driver, local_url(url))
    if source == 'facebook':
        market.collect_search_links = lambda driver, limit: driver.wait_for(
            "const links = [...document.querySelectorAll('h3 a')].slice(0, arguments[0]);"
            "return links.length ? links.map(a=>a.href) : null;",
            args=(limit,),
        )
    elif source == 'kijiji':
        wait_search = market.wait_search
        market.wait_search = lambda driver, url, *args: wait_search(driver, local_url(url), *args)
    else:
        def search_links(driver, url):
            driver.navigate(url)
            return driver.wait_for(
                "const links = [...document.querySelectorAll('h3 a')];"
                "return links.length ? links.map(a=>({url:a.href,title:a.innerText,price:'$125'})) : null;"
            )

        def details(driver, link):
            return driver.wait_for(
                "if (location.pathname !== new URL(arguments[0]).pathname) return null;"
                "const title = document.querySelector('h1');"
                "return title ? {title:title.innerText,price:'$125',image_url:arguments[1]} : null;",
                args=(link, image),
            )

        market.search_links = search_links
        market.listing_details = details
        market.read_description = lambda driver: driver.execute(
            "return document.querySelector('[data-testid=vip-description-wrapper]').innerText;"
        )
        market.usd_cad_rate = lambda: (Decimal('1.4'), '2026-01-01')
    market.main()
