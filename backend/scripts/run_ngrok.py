"""Start one restricted ngrok endpoint for the two local SePay demo accounts."""
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import warnings
from getpass import GetPassWarning, getpass
from pathlib import Path

import requests


SCRIPT_DIR = Path(__file__).resolve().parent
POLICY = SCRIPT_DIR / 'ngrok_sepay.yml'
HOOKS = {'11 · MB Bank': '/api/billing/sepay/11/', '15 · VPBank': '/api/billing/sepay/15/'}


def check_hooks(http, base):
    # Empty, unsigned requests must stop at Billing's authentication check.
    for path in HOOKS.values():
        reply = http.post(base + path, json={}, timeout=8, allow_redirects=False)
        if (reply.status_code != 401 or reply.headers.get('X-Served-By') != 'billing'
                or reply.json() != {'success': False}):
            raise RuntimeError(f'{base}{path} trả HTTP {reply.status_code}. Cần Billing trả 401 khi thiếu chữ ký.')


def public_url(http, process, gateway):
    for _ in range(60):
        if process.poll() is not None:
            output = process.stdout.read().decode(errors='replace')
            code = re.search(r'ERR_NGROK_\d+', output)
            reason = (f'https://ngrok.com/docs/errors/{code[0].lower()}' if code
                      else 'Kiểm tra ngrok config check và kết nối mạng.')
            raise RuntimeError(f'ngrok không khởi động được. {reason}')
        try:
            data = http.get('http://127.0.0.1:4040/api/tunnels', timeout=1).json()
        except (requests.RequestException, ValueError):
            data = {}
        for tunnel in data.get('tunnels', []):
            addr = tunnel['config']['addr'].rstrip('/')
            url = tunnel['public_url'].rstrip('/')
            if addr in (gateway, gateway.removeprefix('http://')) and url.startswith('https://'):
                return url
        time.sleep(0.5)
    raise RuntimeError('Không tìm thấy tunnel HTTPS. Kiểm tra mạng và API ngrok tại 127.0.0.1:4040.')


def main():
    alias = Path(os.environ['LOCALAPPDATA']) / 'Microsoft' / 'WindowsApps' / 'ngrok.exe'
    # A Windows Store execution alias is a reparse point, not a regular file.
    ngrok = str(alias) if os.path.lexists(alias) else shutil.which('ngrok.exe')
    if not ngrok:
        raise RuntimeError('Không thấy ngrok.exe. Bật alias ngrok trong Windows > App execution aliases rồi mở lại terminal.')
    # Keep the backend .env (including DB credentials) out of the ngrok process.
    agent_env = os.environ.copy()
    if not __package__:
        sys.path.insert(0, str(SCRIPT_DIR.parent))
    from common.network import GATEWAY_PORT
    gateway = f'http://127.0.0.1:{GATEWAY_PORT}'
    with requests.Session() as http:
        http.trust_env = False
        print(f'Kiểm tra Gateway {gateway} và Billing. Hãy chạy run_all.bat trước và giữ cửa sổ đó mở.')
        check_hooks(http, gateway)
        with socket.socket() as probe:
            probe.settimeout(1)
            if probe.connect_ex(('127.0.0.1', 4040)) == 0:
                raise RuntimeError('Cổng 4040 đang được dùng. Hãy kiểm tra và dừng phiên ngrok trước nếu có.')
        if not agent_env.get('NGROK_AUTHTOKEN'):
            print('Lấy token tại https://dashboard.ngrok.com/get-started/your-authtoken')
            with warnings.catch_warnings():
                warnings.simplefilter('error', GetPassWarning)
                token = getpass('Dán riêng Authtoken (ẩn, chỉ dùng phiên này) hoặc Enter nếu đã lưu trong ngrok: ').strip()
            if token:
                if any(c.isspace() for c in token):
                    raise RuntimeError('Chỉ dán giá trị Authtoken, bỏ phần lệnh ngrok.')
                agent_env['NGROK_AUTHTOKEN'] = token
        print('Đang mở tunnel HTTPS và kiểm tra giới hạn truy cập…')
        command = [ngrok, 'http', gateway, '--inspect=false', '--traffic-policy-file', str(POLICY)]
        with subprocess.Popen(command, env=agent_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as agent:
            try:
                base = public_url(http, agent, gateway)
                blocked = http.post(base + '/api/billing/sepay/0/', json={}, timeout=8, allow_redirects=False)
                if blocked.status_code != 404 or blocked.text.strip() != 'Webhook only':
                    raise RuntimeError('Không xác nhận được giới hạn truy cập. Đã dừng tunnel.')
                check_hooks(http, base)
                print('Đã kiểm tra hai URL. Yêu cầu thiếu chữ ký bị từ chối đúng như dự kiến (401).')
                for owner, path in HOOKS.items():
                    print(f'Chủ trọ {owner}    {base}{path}')
                print('Giữ cửa sổ này mở khi demo. Nhấn Ctrl+C để dừng ngrok.', flush=True)
                # Drain any further agent output without logging sensitive values.
                while agent.stdout.read(4096):
                    pass
                agent.wait()
                raise RuntimeError('ngrok đã ngắt kết nối. Chạy lại run_ngrok.bat và kiểm tra URL.')
            finally:
                if agent.poll() is None:
                    agent.terminate()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nĐã dừng.')
    except (GetPassWarning, EOFError):
        sys.exit('Hãy mở run_ngrok.bat trực tiếp trong Windows Terminal để nhập token ẩn.')
    except (OSError, RuntimeError, ValueError) as error:
        sys.exit(f'Lỗi: {error}')
