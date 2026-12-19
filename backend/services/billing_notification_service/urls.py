from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .payments import sepay_webhook
from .settlement import settlement
from .views import InvoiceViewSet, NotificationViewSet

router = DefaultRouter()
router.register(r'billing/invoices', InvoiceViewSet, basename='invoice')
router.register(r'notifications', NotificationViewSet, basename='notification')

urlpatterns = [
    path('billing/sepay/<int:landlord_id>/', sepay_webhook),
    path('billing/settlement/', settlement),
    path('', include(router.urls)),
]
