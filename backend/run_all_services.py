#!/usr/bin/env python
"""
Khởi chạy toàn bộ hệ thống SOA: API Gateway + 5 service, mỗi thành phần 1 process.

    python run_all_services.py              # chạy tất cả
    python run_all_services.py --migrate    # migrate DB của từng service rồi chạy
    python run_all_services.py --only identity property   # chỉ chạy một số service (+ gateway)
    python run_all_services.py --reload     # bật autoreload của Django (dev)
    python run_all_services.py --web        # build Flutter và truy cập giao diện theo cổng service

    Gateway   :8000  (Frontend chỉ gọi cổng này)
    Identity  :8001   Property :8002   Tenant :8003   Contract :8004   Billing :8005
"""
import argparse
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from common.network import GATEWAY_PORT, SERVICE_PORTS

BACKEND_DIR = Path(__file__).resolve().parent

SERVICES = [
    # key, tên hiển thị, port, thư mục chứa manage.py, settings module
    (key, key.title(), port, BACKEND_DIR, f'config.service_settings.{key}')
    for key, port in SERVICE_PORTS.items()
]
GATEWAY = ('gateway', 'Gateway', GATEWAY_PORT, BACKEND_DIR / 'api_gateway', 'config.settings')


def manage(cwd, settings_module, *args, **popen_kwargs):
    env = {
        **os.environ,
        'DJANGO_SETTINGS_MODULE': settings_module,
        'PYTHONUNBUFFERED': '1',
        'PYTHONIOENCODING': 'utf-8',
    }
    return subprocess.Popen([sys.executable, 'manage.py', *args], cwd=cwd, env=env, **popen_kwargs)


def pipe_output(name, proc):
    for line in iter(proc.stdout.readline, ''):
        sys.stdout.write(f'[{name:<8}] {line}')
    proc.stdout.close()


def seed_local_demo_once():
    marker = BACKEND_DIR / '.env.demo-once'
    if not marker.is_file() or marker.read_text(encoding='utf-8').strip() != 'QN_DEMO_V1':
        return
    print('==> Loading local demo data into SQL Server (one time)', flush=True)
    script = BACKEND_DIR / 'scripts' / 'seed_local_demo.py'
    result = subprocess.run([sys.executable, script, '--apply'], cwd=BACKEND_DIR)
    if result.returncode == 0:
        marker.unlink(missing_ok=True)
    else:
        print('Demo setup failed. Check the error above. Continuing startup without retrying this run.')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--migrate', action='store_true', help='Chạy migrate cho DB của từng service trước')
    parser.add_argument('--reload', action='store_true', help='Bật autoreload (mặc định tắt để dễ quản lý process)')
    parser.add_argument('--only', nargs='+', choices=[s[0] for s in SERVICES], help='Chỉ chạy các service này')
    parser.add_argument('--host', default='127.0.0.1', help='Địa chỉ bind (0.0.0.0 để mở ra mạng LAN)')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--web', action='store_true', help='Build Flutter Web và mở giao diện qua cổng của từng service')
    mode.add_argument('--api-only', action='store_true', help='Chỉ chạy API, dùng với Flutter hot reload')
    args = parser.parse_args()

    selected = [s for s in SERVICES if not args.only or s[0] in args.only]
    local = args.host in ('127.0.0.1', 'localhost')
    web = args.web or (local and not args.only and not args.api_only)
    if web:
        ports = [s[2] for s in [*SERVICES, GATEWAY]]
        if len(ports) != len(set(ports)):
            parser.error('--web requires a separate port for the Gateway and for each service.')
        flutter = shutil.which('flutter')
        if flutter is None:
            parser.error('Flutter is required on PATH. Use --api-only for backend development.')
        frontend = BACKEND_DIR.parent / 'frontend'
        sprint_lock = os.getenv('SPRINT_FEATURE_LOCK', 'true').strip().lower() in ('1', 'true', 'yes')
        build = subprocess.run([
            flutter, 'build', 'web', '--base-href=/_app/', '--no-web-resources-cdn', '--pwa-strategy=none',
            '--dart-define=API_GATEWAY_URL=',
            f'--dart-define=SPRINT_FEATURE_LOCK={str(sprint_lock).lower()}',
        ], cwd=frontend)
        if build.returncode:
            return build.returncode
        os.environ['SOA_WEB_ENABLED'] = '1'
        print(f'==> Web: http://{args.host}:{GATEWAY_PORT}/', flush=True)
    elif args.api_only:
        os.environ['SOA_WEB_ENABLED'] = '0'

    if args.migrate:
        for key, name, _port, cwd, settings_module in selected:
            print(f'==> migrate {name} ({settings_module})')
            code = manage(cwd, settings_module, 'migrate', '--noinput').wait()
            if code != 0:
                print(f'❌ migrate {name} thất bại (exit {code})')
                return code

    if (not args.only and local
            and os.getenv('DEBUG', '').strip().lower() in ('1', 'true', 'yes')):
        seed_local_demo_once()

    procs = []
    for key, name, port, cwd, settings_module in [*selected, GATEWAY]:
        cmd = ['runserver', f'{args.host}:{port}']
        if not args.reload:
            cmd.append('--noreload')
        proc = manage(cwd, settings_module, *cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                      encoding='utf-8', errors='replace')
        procs.append((name, port, proc))
        threading.Thread(target=pipe_output, args=(name, proc), daemon=True).start()

    if any(key == 'billing' for key, *_ in selected):
        reminders = manage(BACKEND_DIR, 'config.service_settings.billing', 'billing_reminders', '--loop')
        procs.append(('Billing reminders', None, reminders))

    print('\n' + '=' * 64)
    for name, port, _ in procs:
        if port is None:
            continue
        print(f'  {name:<9} http://{args.host}:{port}/')
    print(f'  System health: http://{args.host}:{GATEWAY_PORT}/api/system/health/')
    print('  Ctrl+C để dừng toàn bộ')
    print('=' * 64 + '\n')

    stopping = False

    def shutdown(*_):
        nonlocal stopping
        if stopping:
            return
        stopping = True
        print('\nĐang dừng các service...')
        for _, _, proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for _, _, proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        while not stopping:
            for name, port, proc in procs:
                if proc.poll() is not None and not stopping:
                    if port is None:
                        print('⚠️ Tiến trình nhắc hạn đã dừng.')
                        procs.remove((name, port, proc))
                        continue
                    print(f'⚠️  {name} (:{port}) đã dừng với exit code {proc.returncode}. '
                          f'Gateway sẽ báo service này DOWN.')
                    procs.remove((name, port, proc))
                    break
            if not procs:
                break
            time.sleep(1)
    finally:
        shutdown()
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    sys.exit(main())
