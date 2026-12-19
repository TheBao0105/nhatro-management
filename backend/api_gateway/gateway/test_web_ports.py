import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.http import Http404
from django.test import RequestFactory, SimpleTestCase

from common import web_views


class WebPortTests(SimpleTestCase):
    def setUp(self):
        self.requests = RequestFactory()
        enabled = patch.object(web_views, 'SOA_WEB_ENABLED', True)
        enabled.start()
        self.addCleanup(enabled.stop)

    @patch.object(web_views, 'GATEWAY_PORT', 18000)
    @patch.object(web_views, 'SERVICE_PORTS', {'identity': 18011, 'property': 18022})
    def test_deep_link_redirects_to_configured_service_and_keeps_query(self):
        request = self.requests.get('/rooms/7?filter=active', HTTP_HOST='localhost:18000')
        response = web_views.web_shell(request, 'rooms/7', service='gateway')
        self.assertEqual(response['Location'], 'http://localhost:18022/rooms/7?filter=active')

    @patch.object(web_views, 'GATEWAY_PORT', 18000)
    @patch.object(web_views, 'SERVICE_PORTS', {'identity': 18011})
    def test_service_page_loads_ui_from_configured_gateway_origin(self):
        request = self.requests.get('/accounts', HTTP_HOST='localhost:18011')
        response = web_views.web_shell(request, 'accounts', service='identity')
        self.assertContains(response, 'src="http://localhost:18000/_app/accounts"')
        self.assertContains(response, 'referrerpolicy="origin"')

    @patch.object(web_views, 'GATEWAY_PORT', 19000)
    @patch.object(web_views, 'SERVICE_PORTS', {
        'identity': 19011, 'property': 19022, 'tenant': 19033, 'contract': 19044, 'billing': 19055,
    })
    def test_flutter_reads_the_same_runtime_origins_used_for_page_redirects(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            (root / 'index.html').write_text('<html><head></head><body></body></html>', encoding='utf-8')
            with patch.object(web_views, 'WEB_BUILD', root):
                request = self.requests.get('/_app/', HTTP_HOST='localhost:19000')
                response = web_views.flutter_app(request)
        config = re.search(r'<script id="soa-frame-config" type="application/json">(.*?)</script>',
                           response.content.decode()).group(1)
        origins = json.loads(config)['origins']
        routes = {
            'accounts': 'identity', 'properties': 'property', 'rooms': 'property',
            'tenants': 'tenant', 'contracts': 'contract', 'bills': 'billing', 'notifications': 'billing',
        }
        for route, owner in routes.items():
            with self.subTest(route=route):
                request = self.requests.get('/' + route, HTTP_HOST='localhost:19000')
                redirect = web_views.web_shell(request, route, service='gateway')
                self.assertEqual(redirect['Location'], f'{origins[owner]}/{route}')

    def test_flutter_assets_revalidate_without_retransmitting_content(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            asset = root / 'main.dart.js'
            asset.write_text('/* fake compiled bundle */', encoding='utf-8')
            with patch.object(web_views, 'WEB_BUILD', root):
                first = web_views.flutter_app(self.requests.get('/_app/main.dart.js'), 'main.dart.js')
                etag = first['ETag']
                first.close()
                second = web_views.flutter_app(
                    self.requests.get('/_app/main.dart.js', HTTP_IF_NONE_MATCH=etag), 'main.dart.js',
                )
                self.assertEqual(second.status_code, 304)
                asset.write_text('/* new compiled bundle */', encoding='utf-8')
                third = web_views.flutter_app(
                    self.requests.get('/_app/main.dart.js', HTTP_IF_NONE_MATCH=etag), 'main.dart.js',
                )
                self.assertEqual(third.status_code, 200)
                self.assertNotEqual(third['ETag'], etag)
                third.close()

    def test_versioned_scripts_share_cache_across_pages_but_html_is_revalidated(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            (root / 'index.html').write_text('<head></head><script src="flutter_bootstrap.js"></script>')
            (root / 'main.dart.js').write_text('/* bundle */')
            with patch.object(web_views, 'WEB_BUILD', root):
                for page in ('accounts', 'rooms/7', 'my-bills'):
                    html = web_views.flutter_app(self.requests.get('/_app/' + page), page)
                    self.assertContains(html, '/_app/' + web_views.BUILD_PREFIX + 'flutter_bootstrap.js')
                    self.assertContains(html, '/_app/' + web_views.BUILD_PREFIX + 'main.dart.js')
                    self.assertEqual(html['Cache-Control'], 'no-cache')
                name = web_views.BUILD_PREFIX + 'main.dart.js'
                response = web_views.flutter_app(self.requests.get('/_app/' + name), name)
                self.assertIn('immutable', response['Cache-Control'])
                response.close()
                for invalid in ('_build/old/main.dart.js', web_views.BUILD_PREFIX + 'index.html'):
                    with self.assertRaises(Http404):
                        web_views.flutter_app(self.requests.get('/_app/' + invalid), invalid)
