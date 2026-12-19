"""SERVICE — Billing & Notification Service (:8005)."""
import os

from config.common import *  # noqa: F401,F403
from config.common import BASE_INSTALLED_APPS, service_database, spectacular_settings

SERVICE_KEY = 'billing'
SERVICE_NAME = 'Billing & Notification Service'
SERVICE_PORT = SERVICE_PORTS[SERVICE_KEY]

INSTALLED_APPS = [
    *BASE_INSTALLED_APPS,
    'services.billing_notification_service',
]

ROOT_URLCONF = 'services.billing_notification_service.service_urls'
DATABASES = {'default': service_database(SERVICE_KEY)}
# Service stateless: DB không có bảng auth/contenttypes (xem StatelessServiceRouter).
DATABASE_ROUTERS = ['config.db_router.StatelessServiceRouter']

SPECTACULAR_SETTINGS = spectacular_settings(f'Billing & Notification Service API (:{SERVICE_PORT})', 'Hóa đơn, công nợ, thông báo.')

BILLING_EMAIL_ENABLED = os.getenv('BILLING_EMAIL_ENABLED', '').lower() == 'true'
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL') or EMAIL_HOST_USER
EMAIL_TIMEOUT = 10
