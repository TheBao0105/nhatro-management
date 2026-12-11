import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')

GATEWAY_PORT = int(os.getenv('GATEWAY_PORT', '8000'))
SERVICE_URLS = {
    key: os.getenv(f'{key.upper()}_SERVICE_URL', f'http://127.0.0.1:{port}')
    for key, port in {'identity': 8001, 'property': 8002, 'tenant': 8003,
                      'contract': 8004, 'billing': 8005}.items()
}
SERVICE_PORTS = {
    key: url.port or {'http': 80, 'https': 443}[url.scheme]
    for key, address in SERVICE_URLS.items()
    for url in (urlsplit(address),)
}
SOA_WEB_ENABLED = os.getenv('SOA_WEB_ENABLED') == '1'
