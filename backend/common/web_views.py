from pathlib import Path
from secrets import token_hex
from urllib.parse import urlsplit

from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect
from django.urls import path, re_path
from django.utils.cache import get_conditional_response
from django.utils.html import format_html, json_script
from django.utils.http import http_date
from django.views.decorators.http import require_safe

from .network import GATEWAY_PORT, SERVICE_PORTS, SOA_WEB_ENABLED


WEB_BUILD = Path(__file__).resolve().parents[2] / 'frontend' / 'build' / 'web'
# The local launcher builds before starting the gateway. Never reuse bundle URLs
# across gateway restarts, even if a build changes only fonts or renderer files.
BUILD_PREFIX = f'_build/{token_hex(12)}/'
SCRIPT_DIR = Path(__file__).resolve().parent
ROUTE_OWNERS = {
    '': 'gateway', 'dashboard': 'gateway', 'system': 'gateway', 'forbidden': 'gateway',
    'my-personal-profile': 'identity', 'accounts': 'identity', 'settings': 'identity', 'login': 'identity', 'register': 'identity',
    'properties': 'property', 'property': 'property', 'rooms': 'property',
    'my-room': 'property', 'maintenance': 'property',
    'tenants': 'tenant', 'tenant': 'tenant', 'my-profile': 'tenant',
    'contracts': 'contract', 'contract': 'contract', 'my-contracts': 'contract',
    'bills': 'billing', 'billing': 'billing', 'my-bills': 'billing', 'notifications': 'billing',
}
SERVICE_HOME = {
    'identity': 'accounts', 'property': 'properties', 'tenant': 'tenants',
    'contract': 'contracts', 'billing': 'bills',
}


def web_origins(request):
    host = urlsplit(f'//{request.get_host()}').hostname
    if ':' in host:
        host = f'[{host}]'
    return {
        key: f'{request.scheme}://{host}:{port}'
        for key, port in {'gateway': GATEWAY_PORT, **SERVICE_PORTS}.items()
    }


def route_owner(route):
    return ROUTE_OWNERS.get(route.split('/', 1)[0])


@require_safe
def web_shell(request, route='', *, service):
    if not SOA_WEB_ENABLED or route_owner(route) is None:
        raise Http404
    if not route and service in SERVICE_HOME:
        return HttpResponseRedirect('/' + SERVICE_HOME[service])
    origins = web_origins(request)
    owner = route_owner(route)
    if owner != service:
        return HttpResponseRedirect(origins[owner] + request.get_full_path())
    gateway = origins['gateway']
    frame_url = gateway + '/_app' + request.get_full_path()
    config = {'origins': origins, 'owners': ROUTE_OWNERS}
    html = format_html(
        '<!doctype html><html lang="vi"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Nhà Trọ Manager</title>'
        '<link rel="icon" href="{}/_app/favicon.png">'
        '<style>html,body{{margin:0;height:100%;background:#f4f7fa}}'
        'iframe{{border:0;width:100%;height:100%;display:block}}'
        '#soa-loading{{position:fixed;inset:0;display:grid;place-items:center;pointer-events:none;'
        'background:#f4f7fa;color:#334155;font:500 16px system-ui}}'
        '#soa-loading[hidden]{{display:none}}</style>'
        '{}<script src="/_soa/shell.js" defer></script>'
        '<div id="soa-loading" role="status">Đang mở trang…</div>'
        '<iframe id="app" title="Nhà Trọ Manager" referrerpolicy="origin" src="{}"></iframe></html>',
        gateway, json_script(config, 'soa-config'), frame_url,
    )
    response = HttpResponse(html)
    response['Cache-Control'] = 'no-cache'
    response['X-Frame-Options'] = 'DENY'
    return response


@require_safe
def flutter_app(request, name=''):
    if not SOA_WEB_ENABLED:
        raise Http404
    versioned = name.startswith(BUILD_PREFIX)
    if versioned:
        name = name[len(BUILD_PREFIX):]
        if not name or name == 'index.html' or '\\' in name or '..' in name.split('/'):
            raise Http404
    asset = (WEB_BUILD / name).resolve()
    if not asset.is_relative_to(WEB_BUILD.resolve()):
        raise Http404
    if name and name != 'index.html' and asset.is_file():
        content_type = {'.wasm': 'application/wasm', '.js': 'text/javascript'}.get(asset.suffix)
        response = static_file(request, asset, content_type)
        if versioned:
            response['Cache-Control'] = 'public, max-age=31536000, immutable'
        return response
    if versioned:
        raise Http404
    if name != 'index.html' and route_owner(name) is None:
        raise Http404
    index = WEB_BUILD / 'index.html'
    if not index.is_file():
        return HttpResponse('Chưa có bản build Flutter Web. Khởi động bằng run_all.py --web.', status=503)
    origins = web_origins(request)
    base = '/_app/' + BUILD_PREFIX
    config = json_script({'origins': origins, 'owners': ROUTE_OWNERS, 'assetBase': base}, 'soa-frame-config')
    html = index.read_text(encoding='utf-8').replace('src="flutter_bootstrap.js"', f'src="{base}flutter_bootstrap.js"')
    preload = f'<link rel="preload" as="script" href="{base}main.dart.js">'
    html = html.replace('</head>', f'{preload}{config}<script src="/_soa/frame.js"></script></head>', 1)
    response = HttpResponse(html)
    response['Content-Security-Policy'] = 'frame-ancestors ' + ' '.join(origins.values())
    response['Cache-Control'] = 'no-cache'
    return response


def static_file(request, asset, content_type):
    stat = asset.stat()
    etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    response = get_conditional_response(request, etag=etag, last_modified=int(stat.st_mtime))
    if response is None:
        response = FileResponse(asset.open('rb'), content_type=content_type)
        response.block_size = 64 * 1024
    response['ETag'] = etag
    response['Last-Modified'] = http_date(stat.st_mtime)
    response['Cache-Control'] = 'no-cache'
    return response


@require_safe
def web_script(request, *, name):
    if not SOA_WEB_ENABLED:
        raise Http404
    return static_file(request, SCRIPT_DIR / name, 'text/javascript')


def web_patterns(service):
    if not SOA_WEB_ENABLED:
        return []
    sections = '|'.join(key for key in ROUTE_OWNERS if key)
    return [
        path('_soa/shell.js', web_script, {'name': 'web_shell.js'}),
        re_path(rf'^(?P<route>(?:{sections})(?:/.*)?)?$', web_shell, {'service': service}),
    ]
