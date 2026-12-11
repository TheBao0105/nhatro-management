from django.urls import path, re_path

from common.network import SOA_WEB_ENABLED
from common.web_views import flutter_app, web_patterns, web_script
from gateway import views

urlpatterns = [
    path('health/', views.gateway_health, name='gateway-health'),

    # Endpoint do chính Gateway xử lý (đặt trước catch-all proxy)
    path('api/system/health/', views.system_health, name='system-health'),
    path('api/dashboard/summary/', views.dashboard_summary, name='dashboard-summary'),
    path('api/system/services/<str:key>/endpoints/', views.service_endpoints, name='service-endpoints'),

    # Tương thích ngược với client cũ dùng /api/v1/...
    re_path(r'^api/v1/(?P<path>.+)$', views.legacy_v1_proxy, name='legacy-v1-proxy'),

    # Routing tới service sở hữu prefix
    re_path(r'^api/(?P<path>.+)$', views.proxy, name='proxy'),
]
if SOA_WEB_ENABLED:
    urlpatterns += [
        path('_soa/frame.js', web_script, {'name': 'web_frame.js'}),
        re_path(r'^_app/(?P<name>.*)$', flutter_app),
        *web_patterns('gateway'),
    ]
else:
    urlpatterns.insert(0, path('', views.index, name='gateway-index'))
