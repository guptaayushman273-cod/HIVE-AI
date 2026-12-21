"""HIVE's Windows desktop window. Closing the window leaves its local engine running."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback
from urllib.parse import urlsplit

import requests
from .session import KEY_PATTERN


TITLE = 'HIVE AI'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def dashboard_url(data, port):
    """Never load an arbitrary URL from a changed dashboard-url file."""
    value = (data / 'dashboard-url.txt').read_text(encoding='utf-8').strip()
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.netloc != f'127.0.0.1:{port}'
            or parsed.path != '/' or parsed.query or not KEY_PATTERN.fullmatch(parsed.fragment)):
        raise ValueError('HIVE has an invalid local dashboard address. Restart HIVE.')
    return value


def service_running(session, port):
    try:
        response = session.get(f'http://127.0.0.1:{port}/health', timeout=2)
    except requests.ConnectionError:
        return False
    except requests.Timeout as error:
        raise RuntimeError('The local HIVE service did not respond. Please try again.') from error
    try:
        valid = response.status_code == 200 and response.json().get('service') == 'HIVE'
    except (ValueError, AttributeError):
        valid = False
    if not valid:
        raise RuntimeError(f'Another service is using HIVE port {port}. HIVE could not start.')
    return True


def ensure_service(root, port):
    data = root / 'data'
    data.mkdir(parents=True, exist_ok=True)
    with requests.Session() as session:
        session.trust_env = False  # Local traffic must not go through a configured internet proxy.
        if service_running(session, port):
            return dashboard_url(data, port)
        env = os.environ.copy()
        env['HIVE_ROOT'] = str(root)
        with (data / 'app.log').open('a', encoding='utf-8') as output, (data / 'app-error.log').open('a', encoding='utf-8') as errors:
            process = subprocess.Popen(
                [sys.executable, '-m', 'hive.app', '--no-browser'], cwd=root, env=env,
                stdout=output, stderr=errors, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW,
            )
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError('HIVE could not start. Details are in data/app-error.log.')
            if service_running(session, port):
                # The health listener may become ready just before its session file is written.
                try:
                    return dashboard_url(data, port)
                except FileNotFoundError:
                    pass
            time.sleep(.3)
    raise RuntimeError('HIVE startup took too long. Details are in data/app-error.log.')


class DesktopInstance:
    """A Windows mutex prevents duplicate windows, including concurrent double-clicks."""
    def __init__(self, root):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        name = hashlib.sha256(str(root).casefold().encode()).hexdigest()[:24]
        self.handle = self.kernel.CreateMutexW(None, False, 'Local\\HIVE.Desktop.' + name)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self.existing = ctypes.get_last_error() == 183

    def close(self):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


def focus_existing(data):
    user = ctypes.WinDLL('user32', use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    for _ in range(60):
        try:
            pid = int((data / 'desktop.pid').read_text(encoding='ascii'))
        except (FileNotFoundError, ValueError):
            pid = 0
        found = []

        @callback_type
        def visit(hwnd, _):
            owner = wintypes.DWORD()
            user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if pid and owner.value == pid and user.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
            return True

        user.EnumWindows(visit, 0)
        if found:
            user.ShowWindow(found[0], 9)
            user.SetForegroundWindow(found[0])
            return True
        time.sleep(.2)
    return False


def run(root):
    if sys.platform != 'win32':
        raise RuntimeError('This HIVE desktop launcher currently supports Windows.')
    data = root / 'data'
    data.mkdir(parents=True, exist_ok=True)
    instance = DesktopInstance(root)
    try:
        config = json.loads((root / 'config.json').read_text(encoding='utf-8'))
        if instance.existing:
            # Stop HIVE may have shut down the engine while this window stayed open.
            ensure_service(root, config['dashboard_port'])
            if not focus_existing(data):
                raise RuntimeError('HIVE is still opening its desktop window. Try Start HIVE again shortly.')
            return
        (data / 'desktop.pid').write_text(str(os.getpid()), encoding='ascii')
        try:
            import webview
        except ImportError as error:
            raise RuntimeError('The desktop interface needs installation. Run Setup HIVE.cmd, then Start HIVE.cmd.') from error
        url = ensure_service(root, config['dashboard_port'])
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('HIVE.LocalDesktop')
        webview.settings['ALLOW_DOWNLOADS'] = True
        webview.settings['ALLOW_FILE_URLS'] = False
        webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
        # No js_api is supplied: generated projects cannot call native Python methods.
        webview.create_window(TITLE, url, width=1300, height=850, min_size=(900, 650),
                              background_color='#F7F6FB', text_select=True, zoomable=True)
        webview.start(gui='edgechromium', private_mode=False,
                      storage_path=str(data / 'desktop-profile'), debug=False)
    finally:
        if not instance.existing:
            (data / 'desktop.pid').unlink(missing_ok=True)
        instance.close()


def main():
    root = Path(os.environ.get('HIVE_ROOT', Path(__file__).resolve().parents[1])).resolve()
    try:
        run(root)
    except Exception as error:
        data = root / 'data'
        data.mkdir(parents=True, exist_ok=True)
        with (data / 'desktop-error.log').open('a', encoding='utf-8') as stream:
            traceback.print_exc(file=stream)
        message = (f'{error}\n\nIf the desktop engine is missing, install Microsoft Edge WebView2 Runtime. '
                   'Details are saved in data/desktop-error.log.')
        if sys.platform == 'win32':
            ctypes.windll.user32.MessageBoxW(None, message, 'HIVE could not open', 0x10)
        else:
            print(message, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
