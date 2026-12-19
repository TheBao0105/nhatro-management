import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from services.billing_notification_service.reminders import dispatch


class Command(BaseCommand):
    help = 'Cập nhật hóa đơn trễ hạn, gửi thông báo và email tùy cấu hình.'

    def add_arguments(self, parser):
        parser.add_argument('--loop', action='store_true')

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            try:
                dispatch()
            except Exception as exc:
                if not options['loop']:
                    raise
                self.stderr.write(f'Nhắc hạn thất bại ({type(exc).__name__}), sẽ thử lại.')
            if not options['loop']:
                return
            time.sleep(300)
