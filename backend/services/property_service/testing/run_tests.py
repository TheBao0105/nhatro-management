"""Run the Property Django suite once and generate coverage and test reports."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

TESTING_DIR = Path(__file__).resolve().parent
BACKEND_DIR = TESTING_DIR.parents[2]
COLLECTOR = TESTING_DIR / 'tools' / 'collect_results.py'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, default=TESTING_DIR)
    destination = parser.parse_args().output_dir.resolve()
    evidence = destination / 'evidence'
    evidence.mkdir(parents=True, exist_ok=True)
    coverage = [sys.executable, '-m', 'coverage']
    with TemporaryDirectory(prefix='property-coverage-') as temporary:
        env = {
            **os.environ,
            'DB_ENGINE': 'sqlite',
            'DJANGO_SETTINGS_MODULE': 'config.service_settings.property',
            'PYTHONIOENCODING': 'utf-8',
            'COVERAGE_FILE': str(Path(temporary) / '.coverage'),
        }
        with (evidence / 'test-execution.log').open('w', encoding='utf-8') as log:
            with subprocess.Popen(
                [*coverage, 'run', '--rcfile=.coveragerc', str(COLLECTOR), '--output-dir', str(destination)],
                cwd=BACKEND_DIR, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                encoding='utf-8',
            ) as tests:
                for line in tests.stdout:
                    log.write(line)
                    sys.stdout.write(line)
                if tests.wait():
                    return tests.returncode
        with (evidence / 'coverage_full_service2.txt').open('w', encoding='utf-8') as summary:
            subprocess.run([*coverage, 'report', '--rcfile=.coveragerc', '-m'],
                           cwd=BACKEND_DIR, env=env, stdout=summary, check=True)
        subprocess.run([*coverage, 'html', '--rcfile=.coveragerc', '-d', str(evidence / 'coverage')],
                       cwd=BACKEND_DIR, env=env, check=True)
    print(f'Reports: {destination}')
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
