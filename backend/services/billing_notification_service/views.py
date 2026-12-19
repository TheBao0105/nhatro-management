from datetime import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.decorators import action
from rest_framework.response import Response

from common.auth import IsManagerRole, get_user_id, is_admin, is_landlord, is_manager
from common.service_client import own_tenant_ids, tenant_links_for_user
from common.sprint import SprintFeatureLock
from .models import Invoice, InvoiceStatus, Notification, BankTransfer
from .invoicing import save_invoice
from .payments import account_for, checkout, lock_period
from .reminders import invoice_notice, mark_overdue
from .serializers import InvoiceSerializer, NotificationSerializer

UNPAID_STATUSES = (InvoiceStatus.UNPAID, InvoiceStatus.OVERDUE)


def scoped_invoices(user):
    """
    - ADMIN         : toàn bộ
    - LANDLORD      : hóa đơn do mình lập (landlord_id = user_id trong JWT)
    - TENANT (và STAFF legacy): hóa đơn có tenant_id thuộc hồ sơ người thuê gắn với user_id của mình
      (tra qua Tenant Service /api/tenants/links/; lỗi -> 503, không trả dữ liệu).
    """
    queryset = Invoice.objects.all()
    if is_admin(user):
        return queryset
    if is_landlord(user):
        return queryset.filter(landlord_id=get_user_id(user))
    return queryset.filter(tenant_id__in=own_tenant_ids(user))


def monthly_revenue(queryset):
    """Giá trị hóa đơn đã tất toán theo tháng thanh toán, gồm cả phần cọc đã cấn trừ."""
    now = timezone.now()
    today = timezone.localdate(now)
    current = today.year * 12 + today.month - 1
    boundaries = []
    for index in range(current - 5, current + 2):
        year, month = divmod(index, 12)
        boundaries.append(timezone.make_aware(datetime(year, month + 1, 1)))

    paid = queryset.filter(status=InvoiceStatus.PAID, paid_at__gte=boundaries[0], paid_at__lte=now)
    totals = paid.aggregate(**{
        f'm{i}': Sum('total_amount', filter=Q(paid_at__gte=start, paid_at__lt=boundaries[i + 1]))
        for i, start in enumerate(boundaries[:-1])
    })
    return [
        {'month': start.strftime('%Y-%m'), 'amount': str(totals[f'm{i}'] or Decimal('0.00'))}
        for i, start in enumerate(boundaries[:-1])
    ]


class InvoiceViewSet(viewsets.ModelViewSet):
    """
    SERVICE 5 — BILLING
    - Lập, xem, sửa hóa đơn (tự tính tiền điện/nước theo chỉ số × đơn giá, tự tính tổng)
    - Lọc: ?status= (UNPAID/PAID/OVERDUE/CANCELLED/DEBT), ?room_id=, ?tenant_id=, ?contract_id=, ?month=&year=
    - GET  /debt/         công nợ theo phòng
    - GET  /summary/      thống kê (Dashboard qua Gateway)
    - POST /{id}/checkout/ tạo thông tin chuyển khoản. Chỉ webhook SePay xác nhận tiền vào.
    - POST /{id}/cancel/ hủy có lưu vết.
    """
    serializer_class = InvoiceSerializer
    http_method_names = ['get', 'post', 'put', 'patch', 'head', 'options']
    READ_ACTIONS = ('list', 'retrieve', 'debt', 'summary', 'checkout')

    def get_permissions(self):
        if self.action in self.READ_ACTIONS:
            return [permissions.IsAuthenticated(), SprintFeatureLock()]
        return [permissions.IsAuthenticated(), IsManagerRole(), SprintFeatureLock()]

    def get_queryset(self):
        queryset = scoped_invoices(self.request.user)
        params = self.request.query_params
        st = params.get('status')
        if st == 'DEBT':
            queryset = queryset.filter(status__in=UNPAID_STATUSES)
        elif st and st != 'ALL':
            queryset = queryset.filter(status=st)
        filters = dict(room_id='room_id', tenant_id='tenant_id', contract_id='contract_id',
                       month='billing_month', year='billing_year')
        for key, field in filters.items():
            if params.get(key):
                try:
                    value = int(params[key])
                    if not 0 < value <= 2147483647:
                        raise ValueError
                except ValueError:
                    raise ValidationError({key: 'Cần số nguyên dương hợp lệ.'})
                queryset = queryset.filter(**{field: value})
        return queryset

    def list(self, request, *args, **kwargs):
        mark_overdue(scoped_invoices(request.user))
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        save_invoice(self.request.user, serializer)

    def perform_update(self, serializer):
        save_invoice(self.request.user, serializer)

    @action(detail=True, methods=['post'])
    def checkout(self, request, pk=None):
        return Response(checkout(self.get_object()), headers={'Cache-Control': 'no-store'})

    @action(detail=False, methods=['get'], url_path='sepay-config')
    def sepay_config(self, request):
        owner = get_user_id(request.user)
        if not is_landlord(request.user) or not owner:
            raise PermissionDenied()
        account = account_for(owner)
        return Response({
            'configured': bool(account),
            'landlord_id': owner,
            'webhook_path': f'/api/billing/sepay/{owner}/',
            'bank': account['bank'] if account else '',
            'account_suffix': account['account'][-4:] if account and len(account['account']) > 4 else '',
        }, headers={'Cache-Control': 'no-store'})

    @action(detail=False, methods=['get'])
    def transfers(self, request):
        records = BankTransfer.objects.all()
        if not is_admin(request.user):
            records = records.filter(landlord_id=get_user_id(request.user))
        return Response(list(records.order_by('-received_at').values(
            'event_id', 'invoice_id', 'reference', 'amount', 'outcome', 'received_at')[:100]))

    @action(detail=True, methods=['post'])
    def cancel(self, request, pk=None):
        item = self.get_object()
        with transaction.atomic():
            lock_period(item.contract_id, issuing=True)
            invoice = Invoice.objects.select_for_update().get(pk=item.pk)
            if invoice.status not in UNPAID_STATUSES or invoice.deposit_credit:
                raise ValidationError('Không thể hủy hóa đơn đã thu, cấn trừ hoặc đã hủy.')
            invoice.status = InvoiceStatus.CANCELLED
            invoice.save(update_fields=['status', 'updated_at'])
            invoice_notice(invoice, 'Hóa đơn đã hủy', f'Không chuyển tiền cho hóa đơn {invoice.invoice_code}.')
            return Response(self.get_serializer(invoice).data)

    @action(detail=False, methods=['get'])
    def debt(self, request):
        queryset = scoped_invoices(request.user)
        mark_overdue(queryset)
        rows = (queryset.filter(status__in=UNPAID_STATUSES)
                .values('room_id', 'tenant_id')
                .annotate(invoice_count=Count('id'), total_debt=Sum(F('total_amount') - F('deposit_credit')))
                .order_by('room_id'))
        return Response(list(rows))

    @action(detail=False, methods=['get'])
    def summary(self, request):
        queryset = scoped_invoices(request.user)
        mark_overdue(queryset)
        unpaid = queryset.filter(status__in=UNPAID_STATUSES)
        return Response({
            'total_invoices': queryset.count(),
            'unpaid_invoices': unpaid.count(),
            'overdue_invoices': queryset.filter(status=InvoiceStatus.OVERDUE).count(),
            'paid_invoices': queryset.filter(status=InvoiceStatus.PAID).count(),
            'monthly_revenue': monthly_revenue(queryset),
            'unpaid_amount': str(unpaid.aggregate(s=Sum(F('total_amount') - F('deposit_credit')))['s'] or 0),
        })


class NotificationViewSet(viewsets.ModelViewSet):
    """
    SERVICE 5 — NOTIFICATION
    - GET  /notifications/              thông báo của tôi (?unread=1, ?category=); ?sent=1: thông báo tôi đã gửi
    - GET  /notifications/?scope=all    ADMIN xem tất cả, không thay đổi trạng thái đọc
    - POST /notifications/{id}/read/    đánh dấu đã đọc (thông báo của mình)
    - POST /notifications/read-all/     đánh dấu tất cả đã đọc
    - DELETE /notifications/{id}/       xóa (ADMIN/LANDLORD, trong phạm vi)
    POST /notifications/ gửi tới người thuê trong phạm vi.
    """
    serializer_class = NotificationSerializer
    http_method_names = ['get', 'post', 'delete', 'head', 'options']

    def get_permissions(self):
        if self.action in ('create', 'destroy'):
            return [permissions.IsAuthenticated(), IsManagerRole(), SprintFeatureLock()]
        return [permissions.IsAuthenticated(), SprintFeatureLock()]

    def get_queryset(self):
        user = self.request.user
        uid = get_user_id(user)
        params = self.request.query_params
        if self.action == 'list' and params.get('scope') == 'all':
            if not is_admin(user):
                raise PermissionDenied('Chỉ quản trị viên được xem tất cả thông báo.')
            queryset = Notification.objects.all()
        elif self.action == 'list' and params.get('sent') == '1' and is_manager(user):
            queryset = Notification.objects.filter(created_by_id=uid)
        elif self.action == 'destroy':
            queryset = Notification.objects.all() if is_admin(user) else \
                Notification.objects.filter(Q(created_by_id=uid) | Q(user_id=uid))
        else:
            queryset = Notification.objects.filter(user_id=uid)
        if params.get('unread') == '1':
            queryset = queryset.filter(is_read=False)
        if params.get('category'):
            queryset = queryset.filter(category=params['category'])
        return queryset

    def perform_create(self, serializer):
        user = self.request.user
        target = serializer.validated_data['user_id']
        room_id = serializer.validated_data.get('room_id')
        if target <= 0:
            raise ValidationError('Người nhận không thuộc phạm vi quản lý.')
        if not is_admin(user) or room_id is not None:
            if not any(link.get('user_id') == target and (room_id is None or link.get('room_id') == room_id)
                       for link in tenant_links_for_user(user)):
                raise ValidationError('Người nhận hoặc phòng không thuộc phạm vi quản lý.')
        serializer.save(created_by_id=get_user_id(user))

    @action(detail=True, methods=['post'])
    def read(self, request, pk=None):
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.save(update_fields=['is_read'])
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=['post'], url_path='read-all')
    def read_all(self, request):
        updated = Notification.objects.filter(user_id=get_user_id(request.user), is_read=False).update(is_read=True)
        return Response({'updated': updated})
