"""Build separate trusted Buggy and Fixed runtime images from frozen fixtures."""
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from app.admission_fixtures import FIXTURES, load


ROOT = Path(__file__).resolve().parent


def main():
    base = 'compare-v01-evaluation:typed-fixed'
    subprocess.run(['docker', 'run', '--rm', '--network', 'none', base, 'python', '-c',
                    "import sys, hypothesis; assert sys.version_info[:3] == (3, 7, 17); "
                    "assert hypothesis.__version__ == '6.79.4'"], check=True)
    for name in FIXTURES:
        fixture = load(name, ROOT)
        for revision in ('buggy', 'fixed'):
            with TemporaryDirectory() as directory:
                context = Path(directory)
                filename = fixture['module'] + '.py'
                (context / filename).write_bytes(fixture[revision].encode())
                (context / 'Dockerfile').write_text(
                    f'FROM {base}\n'
                    f'COPY {filename} /usr/local/lib/python3.7/site-packages/{filename}\n',
                    encoding='utf-8',
                )
                subprocess.run(['docker', 'build', '--network', 'none', '-t',
                                f'compare-v01-evaluation:generation-4-{name}-{revision}', directory],
                               check=True)


if __name__ == '__main__':
    main()
