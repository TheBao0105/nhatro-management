"""SERVICE — Contract Service (:8004)."""
import os

from config.common import *  # noqa: F401,F403
from config.common import BASE_INSTALLED_APPS, service_database, spectacular_settings

SERVICE_KEY = 'contract'
SERVICE_NAME = 'Contract Service'
SERVICE_PORT = SERVICE_PORTS[SERVICE_KEY]

INSTALLED_APPS = [
    *BASE_INSTALLED_APPS,
    'services.contract_service',
]

ROOT_URLCONF = 'services.contract_service.service_urls'
DATABASES = {'default': service_database(SERVICE_KEY)}
# Service stateless: DB không có bảng auth/contenttypes (xem StatelessServiceRouter).
DATABASE_ROUTERS = ['config.db_router.StatelessServiceRouter']

SPECTACULAR_SETTINGS = spectacular_settings(f'Contract Service API (:{SERVICE_PORT})', 'Hợp đồng thuê: tạo, gia hạn, kết thúc, lịch sử.')

# Số ngày trước end_date để coi hợp đồng là "sắp hết hạn" (FR-13).
CONTRACT_EXPIRING_DAYS = int(os.getenv('CONTRACT_EXPIRING_DAYS', '30'))
