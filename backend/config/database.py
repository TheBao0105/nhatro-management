import os
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

DB_ENGINE = os.getenv('DB_ENGINE', 'mssql').strip().lower()

# Service key -> biến tên SQL Server, tên mặc định, file SQLite dùng khi kiểm thử.
SERVICE_DATABASES = {
    'identity': ('DB_NAME_IDENTITY', 'nhatro_identity_db', 'db_identity.sqlite3'),
    'property': ('DB_NAME_PROPERTY', 'nhatro_property_db', 'db_property.sqlite3'),
    'tenant': ('DB_NAME_TENANT', 'nhatro_tenant_db', 'db_tenant.sqlite3'),
    'contract': ('DB_NAME_CONTRACT', 'nhatro_contract_db', 'db_contract.sqlite3'),
    'billing': ('DB_NAME_BILLING', 'nhatro_billing_db', 'db_billing.sqlite3'),
}


def sql_server_database_names():
    return {
        service: os.getenv(env_name, default_name)
        for service, (env_name, default_name, _) in SERVICE_DATABASES.items()
    }


def sql_server_settings():
    trusted = os.getenv('DB_TRUSTED_CONNECTION', 'yes').strip().lower() == 'yes'
    return {
        'ENGINE': 'mssql',
        'HOST': os.getenv('DB_SERVER', r'.\SQLEXPRESS02'),
        'PORT': os.getenv('DB_PORT', ''),
        'USER': '' if trusted else os.getenv('DB_USER', ''),
        'PASSWORD': '' if trusted else os.getenv('DB_PASSWORD', ''),
        'Trusted_Connection': 'yes' if trusted else 'no',
        'OPTIONS': {
            'driver': os.getenv('DB_DRIVER', 'ODBC Driver 17 for SQL Server'),
            'extra_params': 'TrustServerCertificate=yes;',
        },
    }


def service_database(service_key):
    if DB_ENGINE == 'mssql':
        return {**sql_server_settings(), 'NAME': sql_server_database_names()[service_key]}
    _, _, sqlite_file = SERVICE_DATABASES[service_key]
    sqlite_dir = Path(os.getenv('SQLITE_DIR', str(BASE_DIR)))
    return {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': sqlite_dir / sqlite_file,
    }
