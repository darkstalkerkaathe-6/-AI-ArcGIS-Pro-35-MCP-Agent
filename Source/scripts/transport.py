"""Same-user Windows named-pipe transport with bounded I/O and request expiry.

Uses pywin32 when present; otherwise a standard-library implementation, because ArcGIS Pro's own
Python (the default for users without a separate Python) does not ship pywin32.
"""
import ctypes
import json
import os
import threading
import time
from pathlib import Path

try:
    import pywintypes
    import win32con
    import win32event
    import win32file
    import win32pipe
    HAVE_PYWIN32 = True
except ImportError:
    HAVE_PYWIN32 = False

SESSION_DIR = Path(os.environ['LOCALAPPDATA']) / 'ProLiveBridge' / 'sessions'
KNOWN_AGENTS = (  # environment variable an agent sets in the shells it starts -> its name in 连接状态
    ('CLAUDECODE', 'Claude Code'), ('CODEX_SANDBOX_NETWORK_DISABLED', 'Codex'), ('CODEX_SANDBOX', 'Codex'),
    ('GEMINI_CLI', 'Gemini CLI'), ('CURSOR_TRACE_ID', 'Cursor'))


def client_name():
    """The AI's name shown in the plugin's 连接状态: --client / AUTOMATIC_ARCGIS_CLIENT, else recognised from the
    agent's environment, else empty (shown as "未署名的 Agent")."""
    name = os.environ.get('AUTOMATIC_ARCGIS_CLIENT', '').strip()
    if name:
        return name
    for var, agent in KNOWN_AGENTS:
        if os.environ.get(var):
            return agent
    return ''


class BridgeError(RuntimeError):
    pass


def process_alive(pid):
    """True only for a running ArcGISPro.exe: after a Pro crash its session file stays behind, and Windows
    may give the same process id to another program."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not (kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259):
            return False
        buffer = ctypes.create_unicode_buffer(1024)
        size = ctypes.c_ulong(1024)
        if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value.lower().endswith('arcgispro.exe')
        return True  # name unavailable: keep the previous behaviour
    finally:
        kernel.CloseHandle(handle)


def _read_descriptor(path):
    if HAVE_PYWIN32:
        # Windows readers must allow deletion/rename while the native host
        # atomically replaces a descriptor. pathlib.open does not share delete.
        handle = win32file.CreateFile(str(path), win32con.GENERIC_READ,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
            None, win32con.OPEN_EXISTING, 0, None)
        try:
            _, raw = win32file.ReadFile(handle, 65536)
        finally:
            handle.Close()
        return raw
    # The host replaces descriptors atomically; a read racing a replace just fails and is retried.
    return path.read_bytes()


def discover():
    found = []
    for path in SESSION_DIR.glob('*.json'):
        try:
            item = json.loads(_read_descriptor(path).decode('utf-8-sig'))
            pid = int(item['pid'])
            if item['pipe'] != 'pro-live-' + str(pid) or not process_alive(pid):
                continue
            found.append(item)
        except (ValueError, KeyError, OSError, TypeError) + ((pywintypes.error,) if HAVE_PYWIN32 else ()):
            continue
    return found


def _wait(handle, overlapped, deadline):
    remaining = max(1, int((deadline - time.monotonic()) * 1000))
    if win32event.WaitForSingleObject(overlapped.hEvent, remaining) != win32event.WAIT_OBJECT_0:
        # This handle and its I/O are owned by the current worker thread.
        win32file.CancelIo(handle)
        # Drain cancellation before releasing the OVERLAPPED object.
        win32event.WaitForSingleObject(overlapped.hEvent, 2000)
        raise BridgeError('Bridge I/O timed out. Inspect Pro before retrying a change; it may already have executed.')
    return win32file.GetOverlappedResult(handle, overlapped, False)


def _connect_error(busy):
    if busy:
        # Still not accepted after the whole connect window: an older bridge (one client at a time) or a
        # long operation from another client is running. Nothing was sent.
        return BridgeError('Pro bridge is unavailable: Pro is busy with another request. Wait for it to finish, then send again; nothing was executed.')
    return BridgeError('Pro bridge is unavailable. Open Pro and check the Pro Live Bridge add-in.')


def _exchange_pywin32(path, data, deadline, connect_deadline):
    while True:
        try:
            # The host briefly has no pipe instance between successive clients.
            win32pipe.WaitNamedPipe(path, max(1, int((connect_deadline - time.monotonic()) * 1000)))
            handle = win32file.CreateFile(path, win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                                         0, None, win32con.OPEN_EXISTING, win32con.FILE_FLAG_OVERLAPPED, None)
            break
        except pywintypes.error as exc:
            if exc.winerror not in (2, 231) or time.monotonic() >= connect_deadline:
                raise _connect_error(exc.winerror == 231) from exc
            # Nothing was sent yet; this reconnect cannot replay a mutation.
            time.sleep(0.01)
    try:
        ov = pywintypes.OVERLAPPED()
        ov.hEvent = win32event.CreateEvent(None, True, False, None)
        try:
            win32file.WriteFile(handle, data, ov)
            _wait(handle, ov, deadline)
        finally:
            ov.hEvent.Close()
        response = bytearray()
        while b'\n' not in response:
            ov = pywintypes.OVERLAPPED()
            ov.hEvent = win32event.CreateEvent(None, True, False, None)
            try:
                _, buffer = win32file.ReadFile(handle, 65536, ov)
                count = _wait(handle, ov, deadline)
                if count == 0:
                    raise BridgeError('Bridge closed without a complete response.')
                response.extend(bytes(buffer)[:count])
                if len(response) > 1024 * 1024:
                    raise BridgeError('Bridge response exceeds 1 MiB.')
            finally:
                ov.hEvent.Close()
        return bytes(response)
    except pywintypes.error as exc:
        raise BridgeError('Bridge communication failed: ' + str(exc)) from exc
    finally:
        handle.Close()


def _exchange_stdlib(path, data, deadline, connect_deadline):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    while True:
        try:
            stream = open(path, 'r+b', buffering=0)
            break
        except OSError as exc:
            # 2: no instance yet, 231: all instances busy. Nothing was sent; reconnecting cannot replay.
            # Python's open() goes through the C runtime, which reports a busy pipe as errno 22
            # (EINVAL) without winerror, so errno 2/22 also mean "retry until the connect deadline".
            busy = getattr(exc, 'winerror', None) in (2, 231) or exc.errno in (2, 22)
            if not busy or time.monotonic() >= connect_deadline:
                raise _connect_error(getattr(exc, 'winerror', None) == 231 or exc.errno == 22) from exc
            kernel.WaitNamedPipeW(path, max(1, int((connect_deadline - time.monotonic()) * 1000)))
            time.sleep(0.01)
    outcome = {}

    def worker():
        try:
            stream.write(data)
            response = bytearray()
            while b'\n' not in response:
                chunk = stream.read(65536)
                if not chunk:
                    raise BridgeError('Bridge closed without a complete response.')
                response.extend(chunk)
                if len(response) > 1024 * 1024:
                    raise BridgeError('Bridge response exceeds 1 MiB.')
            outcome['response'] = bytes(response)
        except BaseException as exc:  # handed to the caller below
            outcome['error'] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(max(0.1, deadline - time.monotonic()))
    if thread.is_alive():
        # The blocked daemon thread ends with this short-lived process; the request expires in Pro too.
        raise BridgeError('Bridge I/O timed out. Inspect Pro before retrying a change; it may already have executed.')
    try:
        stream.close()
    except OSError:
        pass
    if 'error' in outcome:
        error = outcome['error']
        raise error if isinstance(error, BridgeError) else BridgeError('Bridge communication failed: ' + str(error))
    return outcome['response']


def exchange(pipe_name, payload, timeout=25):
    if not pipe_name.startswith('pro-live-') or not pipe_name[9:].isdigit():
        raise BridgeError('Invalid local pipe name.')
    path = r'\\.\pipe' + '\\' + pipe_name
    deadline = time.monotonic() + timeout
    # Long enough to ride out a busy moment in Pro (e.g. a client being served by an older bridge).
    connect_deadline = min(deadline, time.monotonic() + 15)
    data = (json.dumps(payload, ensure_ascii=True) + '\n').encode('utf-8')
    raw = (_exchange_pywin32 if HAVE_PYWIN32 else _exchange_stdlib)(path, data, deadline, connect_deadline)
    try:
        result = json.loads(raw.split(b'\n', 1)[0])
    except ValueError as exc:
        raise BridgeError('Bridge communication failed: ' + str(exc)) from exc
    if not result.get('ok'):
        raise BridgeError(result.get('kind', 'BridgeError') + ': ' + result.get('error', 'Operation failed'))
    return result['result']


def request(op, timeout_seconds=60, **fields):
    sessions = discover()
    # A bridge may be starting or an older host may be publishing its descriptor.
    # Retry discovery only; never replay a mutation whose outcome is unknown.
    for _ in range(3):
        if sessions:
            break
        time.sleep(0.05)
        sessions = discover()
    preferred = os.environ.get('PRO_LIVE_PID')
    if preferred:
        sessions = [s for s in sessions if str(s['pid']) == preferred]
    if not sessions:
        raise BridgeError('No native Pro bridge found. Open/restart ArcGIS Pro with Pro Live Bridge installed. No Python-window listener is needed.')
    if len(sessions) != 1:
        raise BridgeError('Multiple Pro sessions found. Set PRO_LIVE_PID to the intended process: ' + ', '.join(str(s['pid']) for s in sessions))
    # A request may wait in Pro's queue while Pro is busy (opening a project, drawing); it stays valid
    # exactly as long as this client waits for it, so it can never start after the client gave up.
    payload = dict(fields, op=op, client=client_name(), expires_utc_ms=int(time.time() * 1000) + int(max(20, timeout_seconds) * 1000))
    return exchange(sessions[0]['pipe'], payload, timeout=timeout_seconds)
