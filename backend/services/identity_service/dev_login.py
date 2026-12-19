"""Thông tin đăng nhập mẫu chỉ dùng tại Identity trên máy phát triển."""
import os
import re
import subprocess
from pathlib import Path
from threading import Lock

from django.conf import settings

from common.network import GATEWAY_PORT
from .models import UserRole


DEMO_ROLES = {'chutro1': UserRole.LANDLORD, 'khach1': UserRole.TENANT}
PAYMENT_ROLES = {'admin': UserRole.ADMIN, 'qn_demo_chu1': UserRole.LANDLORD, 'qn_demo_chu2': UserRole.LANDLORD}
_confirmation = Lock()
LOCAL_HOST = r'(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?'


def local_request(request):
    # Gateway ghi đè X-Forwarded-For và X-Forwarded-Host bằng thông tin của client.
    peer = request.META.get('REMOTE_ADDR')
    forwarded = request.headers.get('X-Forwarded-For', peer)
    origin = request.headers.get('Origin')
    host = request.headers.get('X-Forwarded-Host', request.headers.get('Host', 'localhost'))
    return (peer in ('127.0.0.1', '::1') and forwarded in ('127.0.0.1', '::1')
            and re.fullmatch(LOCAL_HOST, host)
            and (origin is None or re.fullmatch(r'https?://' + LOCAL_HOST, origin)))


def payment_login_enabled(request):
    if not (settings.DEBUG and getattr(settings, 'DEV_PAYMENT_LOGIN', False)):
        return False
    host = request.headers.get('X-Forwarded-Host')
    if host not in {f'{local}:{GATEWAY_PORT}' for local in ('127.0.0.1', 'localhost', '[::1]')}:
        return False
    origin = request.headers.get('Origin')
    return (request.method == 'GET' and origin is None) or origin in (f'http://{host}', f'https://{host}')


def allowed_account(user, roles):
    return (user.is_active and roles.get(user.username) == user.role
            and (user.role == UserRole.ADMIN or not (user.is_superuser or user.is_staff)))


def _credential_path(username):
    filename = f'.env.dev-login.{username}'
    path = settings.BASE_DIR / 'local' / 'dev-login' / filename
    legacy = settings.BASE_DIR / filename
    return legacy if not path.exists() and legacy.is_file() else path


def _env_password(username):
    return os.getenv(f'DEV_LOGIN_{username.upper()}_PASSWORD')


def configured(username):
    if username in PAYMENT_ROLES:
        return (getattr(settings, 'DEV_PAYMENT_LOGIN', False) and os.name == 'nt'
                and _credential_path(username).is_file())
    return username in DEMO_ROLES and (
        bool(_env_password(username)) or (os.name == 'nt' and _credential_path(username).is_file()))


def demo_password(username):
    if not configured(username):
        return None
    if username not in PAYMENT_ROLES:
        return _env_password(username) or _windows_password(username, confirm=False)
    if not _confirmation.acquire(blocking=False):
        return None
    try:
        return _windows_password(username, confirm=True)
    finally:
        _confirmation.release()


def _windows_password(username, *, confirm):
    # Popup trả 6 chỉ khi người dùng máy chủ chọn Yes. Mặc định No, hết giờ từ chối.
    approval = ''
    if confirm:
        approval = (
            "$ui=New-Object -ComObject WScript.Shell;"
            "$answer=$ui.Popup(('Cho phép đăng nhập ' + $env:NHATRO_LOGIN_USER + "
            "'? Chỉ chọn Yes nếu bạn vừa bấm nút đăng nhập.'),8,'Nhà Trọ - Dev',4+256+48+4096);"
            "if ($answer -ne 6) {exit 1};"
        )
    # ConvertFrom-SecureString dùng DPAPI của người dùng Windows hiện tại.
    # Không truyền mật khẩu trên dòng lệnh hoặc ghi đầu ra vào log.
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    try:
        result = subprocess.run(
            [str(shell), '-NoProfile', '-NonInteractive', '-Command',
             "$ErrorActionPreference='Stop';$env:PSModulePath=$PSHOME+'\\Modules';" + approval +
             "$s=ConvertTo-SecureString ([Console]::In.ReadToEnd().Trim());"
             "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
             "[Console]::Write([Net.NetworkCredential]::new('', $s).Password)"],
            input=_credential_path(username).read_bytes(), capture_output=True,
            env={**os.environ, 'NHATRO_LOGIN_USER': username},
            timeout=12 if confirm else 5, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
        return result.stdout.decode('utf-8') or None
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
