"""Ưu tiên bản 0008 cho SQL Server, giữ các migration khác từ SimpleJWT."""
from rest_framework_simplejwt.token_blacklist import migrations as upstream

__path__ = list(dict.fromkeys([*__path__, *upstream.__path__]))
