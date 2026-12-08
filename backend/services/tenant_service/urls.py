from django.urls import include, path, re_path
from rest_framework.routers import DefaultRouter

from .views import TenantProfileViewSet

router = DefaultRouter()
router.register(r'tenants', TenantProfileViewSet, basename='tenant')

urlpatterns = [
    re_path(r'^tenants/me/?$',
        TenantProfileViewSet.as_view({'get': 'me', 'put': 'me', 'patch': 'me'}),
        name='tenant-me'),
    path('', include(router.urls)),
]
