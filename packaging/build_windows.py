"""Build a genuine offline Windows installer on Windows or Linux.

Uses official Windows wheels and CPython's redistributable embedded runtime.
No Wine, cross-compilation of Python extensions, or user Python installation needed.
Requires Python 3.10+, pip, NSIS 3 (makensis), and MSVC or x86-64 GCC/binutils.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent
VERSION = runpy.run_path(str(ROOT/'spotify_overlay/__init__.py'))['__version__']
PYTHON_VERSION = '3.13.17'
PYTHON_ARCHIVE = f'python-{PYTHON_VERSION}-embed-amd64.zip'
PYTHON_SHA256 = '9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def extract(archive, dest):
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            if not (dest/info.filename).resolve().is_relative_to(dest.resolve()):
                raise ValueError('Unsafe archive member')
        z.extractall(dest)


def build_rtss_atomics(output):
    source = ROOT/'packaging/rtss_atomics.c'
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        if os.name == 'nt':
            if not shutil.which('cl.exe'):
                raise SystemExit('Run the build from the Visual Studio x64 Native Tools Command Prompt.')
            subprocess.run(['cl.exe', '/nologo', '/O2', '/GS-', '/Zl', '/LD', str(source), '/link',
                            '/NOENTRY', '/NODEFAULTLIB', '/MACHINE:X64', '/OUT:'+str(output)],
                           cwd=work, check=True)
        else:
            obj, coff = work/'rtss.o', work/'rtss.obj'
            subprocess.run(['gcc', '-m64', '-O2', '-ffreestanding', '-fno-stack-protector',
                            '-fno-asynchronous-unwind-tables', '-c', str(source), '-o', str(obj)],
                           check=True)
            subprocess.run(['objcopy', '-j', '.text', '-O', 'pe-x86-64', str(obj), str(coff)],
                           check=True)
            subprocess.run(['ld', '-mi386pep', '--dll', '--entry=0', '--export-all-symbols',
                            '-s', '-o', str(output), str(coff)], check=True)


def build(args):
    compiler = args.makensis or shutil.which('makensis')
    if not compiler:
        default = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)'))/'NSIS/makensis.exe'
        if default.exists(): compiler = str(default)
    if not compiler:
        raise SystemExit('Install NSIS 3, or pass --makensis with its full path.')
    compiler = str(Path(compiler).resolve())
    cache = Path(args.cache).resolve()
    wheels = Path(args.wheels).resolve() if args.wheels else cache/'wheels'
    wheels.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    expected = json.loads((ROOT/'packaging/wheels.json').read_text())
    if not all((wheels/item['filename']).is_file() for item in expected):
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--only-binary=:all:',
            '--platform', 'win_amd64', '--python-version', '313', '--implementation', 'cp',
            '--require-hashes', '-r', str(ROOT/'packaging/requirements-windows.lock'),
            '--dest', str(wheels)], check=True)
    for item in expected:
        if sha(wheels/item['filename']) != item['sha256']:
            raise SystemExit('Wheel checksum mismatch: '+item['filename'])
    runtime_zip = cache/PYTHON_ARCHIVE
    if not runtime_zip.exists():
        urllib.request.urlretrieve(f'https://www.python.org/ftp/python/{PYTHON_VERSION}/{PYTHON_ARCHIVE}', runtime_zip)
    if sha(runtime_zip) != PYTHON_SHA256:
        raise SystemExit('CPython runtime checksum mismatch')
    dist = ROOT/'dist'
    dist.mkdir(exist_ok=True)
    payload = ROOT/'build/windows-payload'
    if payload.exists(): shutil.rmtree(payload)
    runtime = payload/'runtime'
    site = runtime/'site-packages'
    site.mkdir(parents=True)
    extract(runtime_zip, runtime)
    for item in expected:
        extract(wheels/item['filename'], site)
    # Python isolated mode: only this private runtime and the application directory.
    (runtime/'python313._pth').write_text('python313.zip\n.\nsite-packages\n..\nimport site\n')
    # App-local MSVC runtime DLLs are provided by the signed upstream Qt wheel.
    for pattern in ('msvcp*.dll', 'vcruntime*.dll', 'concrt*.dll'):
        for dll in (site/'PySide6').glob(pattern):
            # Never downgrade the newer runtime DLLs supplied by CPython.
            if not (runtime/dll.name).exists():
                shutil.copy2(dll, runtime/dll.name)
    shutil.copytree(ROOT/'spotify_overlay', payload/'spotify_overlay',
                    ignore=shutil.ignore_patterns('__pycache__','*.pyc', 'rtss_atomics.dll'))
    build_rtss_atomics(payload/'spotify_overlay/rtss_atomics.dll')
    for name in ('run.pyw','README.md','THIRD_PARTY_NOTICES.md','preview.png'):
        shutil.copy2(ROOT/name,payload/name)
    shutil.copy2(ROOT/'packaging/app.ico',payload/'app.ico')
    manifest={'version':VERSION,'python':PYTHON_VERSION,'python_sha256':PYTHON_SHA256,'wheels':expected,
              'files':{str(p.relative_to(payload)).replace('\\','/'):sha(p)
                       for p in sorted(payload.rglob('*')) if p.is_file()}}
    output=dist/f'SpotifyOverlay-{VERSION}-Setup.exe'
    prefix='/D' if os.name == 'nt' else '-D'
    definitions=[prefix+'ROOT='+str(ROOT),prefix+'PAYLOAD='+str(payload),
                 prefix+'OUTPUT='+str(output),prefix+'VERSION='+VERSION]
    subprocess.run([compiler,*definitions,str(ROOT/'packaging/launcher.nsi')], check=True)
    manifest['files']['SpotifyOverlay.exe'] = sha(payload/'SpotifyOverlay.exe')
    (payload/'BUILD_MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n')
    subprocess.run([compiler,*definitions,str(ROOT/'packaging/installer.nsi')], check=True)
    for path in (output,payload/'SpotifyOverlay.exe'):
        if path.read_bytes()[:2] != b'MZ':
            raise SystemExit('Expected a Windows executable: '+str(path))
    (dist/'SHA256SUMS.txt').write_text(sha(output)+'  '+output.name+'\n')
    print('Created:',output)
    print('Installer bytes:',output.stat().st_size)
    print('SHA256:',sha(output))


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--makensis')
    p.add_argument('--cache',default=str(ROOT/'build/cache'))
    p.add_argument('--wheels')
    p.add_argument('--rtss-only', action='store_true', help='build the RivaTuner component for source use')
    args = p.parse_args()
    if args.rtss_only:
        build_rtss_atomics(ROOT/'spotify_overlay/rtss_atomics.dll')
    else:
        build(args)
