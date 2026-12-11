"""
API GATEWAY (:8000)

Gateway KHÔNG có database và KHÔNG chứa business logic nghiệp vụ. Nhiệm vụ:
  1. Routing   : /api/<prefix>/... -> service sở hữu prefix đó
  2. Health    : /api/system/health/ — kiểm tra thực tế /health/ của 5 service
  3. Aggregate : /api/dashboard/summary/ — gộp số liệu thống kê từ các service
  4. Biên an ninh cho Frontend: CORS chỉ bật ở Gateway, URL nội bộ của service bị ẩn.
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(BASE_DIR.parent))

from common.network import GATEWAY_PORT, SERVICE_PORTS, SERVICE_URLS  # noqa: E402

# Mặc định DEBUG=False; bật khi phát triển bằng DEBUG=True trong backend/.env.
DEBUG = os.getenv('DEBUG', 'False').strip().lower() in ('1', 'true', 'yes')
SECRET_KEY = os.getenv('GATEWAY_SECRET_KEY') or os.getenv('SECRET_KEY') or ''
if not SECRET_KEY:
    if not DEBUG:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('Thiếu SECRET_KEY/GATEWAY_SECRET_KEY cho API Gateway.')
    SECRET_KEY = 'dev-only-insecure-gateway-secret-key'
_hosts = os.getenv('ALLOWED_HOSTS', '').strip()
ALLOWED_HOSTS = [h.strip() for h in _hosts.split(',') if h.strip()] if _hosts else (
    ['*'] if DEBUG else ['127.0.0.1', 'localhost'])

INSTALLED_APPS = [
    'corsheaders',
    'gateway',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.middleware.common.CommonMiddleware',
]

ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
DATABASES = {}
USE_TZ = True
TIME_ZONE = 'Asia/Ho_Chi_Minh'
# Gateway chỉ chuyển tiếp nguyên trạng, không tự thêm/bỏ dấu "/".
APPEND_SLASH = False
# Body upload tối đa chuyển tiếp qua gateway (10 MB).
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024

# ------------------------------------------------------------------------------
# SERVICE REGISTRY — nguồn sự thật duy nhất về vị trí các service.
# Frontend không cần biết các URL này.
# ------------------------------------------------------------------------------
SERVICE_REGISTRY = {
    'identity': {
        'name': 'Identity Service',
        'prefixes': ['auth', 'users'],
    },
    'property': {
        'name': 'Property & Maintenance Service',
        'prefixes': ['properties', 'rooms', 'maintenance', 'maintenance-history'],
    },
    'tenant': {
        'name': 'Tenant Service',
        'prefixes': ['tenants'],
    },
    'contract': {
        'name': 'Contract Service',
        'prefixes': ['contracts'],
    },
    'billing': {
        'name': 'Billing & Notification Service',
        'prefixes': ['billing', 'notifications'],
    },
}
for service_key, entry in SERVICE_REGISTRY.items():
    entry.update(port=SERVICE_PORTS[service_key], url=SERVICE_URLS[service_key])

GATEWAY_CONNECT_TIMEOUT = float(os.getenv('GATEWAY_CONNECT_TIMEOUT', '2'))
GATEWAY_READ_TIMEOUT = float(os.getenv('GATEWAY_READ_TIMEOUT', '15'))
GATEWAY_HEALTH_TIMEOUT = float(os.getenv('GATEWAY_HEALTH_TIMEOUT', '2'))

# CORS: chỉ Gateway mở cho trình duyệt. Mặc định cho phép mọi origin khi dev;
# production đặt CORS_ALLOWED_ORIGINS="https://app.example.com,https://admin.example.com".
_cors = os.getenv('CORS_ALLOWED_ORIGINS', '').strip()
if _cors:
    CORS_ALLOWED_ORIGINS = [o.strip() for o in _cors.split(',') if o.strip()]
elif DEBUG:
    CORS_ALLOW_ALL_ORIGINS = True
else:
    CORS_ALLOWED_ORIGINS = []
# Xác thực bằng header Authorization: Bearer (không dùng cookie) -> không cần credentials.
CORS_ALLOW_CREDENTIALS = False
