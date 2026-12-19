"""Configure one receiving account locally without passing secrets on the command line."""
import json
import os
import warnings
from getpass import GetPassWarning, getpass

from django.core.management.base import BaseCommand, CommandError

from ...payments import local_config_path, valid_account


class Command(BaseCommand):
    help = 'Thiết lập SePay cho một chủ trọ trên máy chạy Billing.'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('landlord_id', type=int)

    def handle(self, landlord_id, **options):
        if landlord_id < 1:
            raise CommandError('ID chủ trọ phải là số nguyên dương.')
        path = local_config_path(landlord_id)
        if path.exists() or any(os.getenv(f'SEPAY_{landlord_id}_{key}', '').strip()
                                for key in ('BANK', 'ACCOUNT', 'HOLDER', 'SECRET')):
            raise CommandError('Đã có cấu hình. Kiểm tra biến môi trường hoặc tệp SePay trước khi thay đổi.')
        self.stdout.write(f'Webhook HTTPS tại Gateway: /api/billing/sepay/{landlord_id}/')
        values = {
            'bank': input('Tên ngân hàng theo trường gateway của SePay: ').strip(),
            'account': input('Số tài khoản nhận tiền: ').strip(),
            'holder': input('Tên chủ tài khoản: ').strip(),
        }
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            try:
                values['secret'] = getpass('Secret Key HMAC-SHA256 của webhook (ẩn): ').strip()
            except GetPassWarning as exc:
                raise CommandError('Hãy dùng terminal hỗ trợ nhập khóa ẩn.') from exc
        if not valid_account(values):
            raise CommandError('Điền đủ các mục. Số tài khoản gồm 1–19 chữ hoặc số, khóa tối thiểu 16 ký tự.')
        self.stdout.write(f"Chủ trọ #{landlord_id} · {values['bank']} · {values['account']} · {values['holder']}")
        if input('Nhập ID chủ trọ để xác nhận: ').strip() != str(landlord_id):
            raise CommandError('Đã hủy, chưa lưu cấu hình.')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(path, 'x', encoding='utf-8', opener=lambda name, flags: os.open(name, flags, 0o600)) as output:
            json.dump(values, output, ensure_ascii=False)
        self.stdout.write('Đã lưu tại máy chủ. Kiểm tra lại trong Cài đặt và xác minh webhook trên SePay.')
