"""personal build: puts ExitLag's live data on the PhoneBox panel.

ExitLag has no public API, so this script reads only what the installed client leaves in the open, as an ordinary
(non-elevated) process, and pushes one JSON value to the agent (POST /api/push/exitlag). The Custom HTML widget in
widget.html draws it; a stock "Pushed value" widget with the key "exitlag" shows the ping as well.

  - state, node and routed apps: the system's TCP table. ExitLag's own connections give the node (bridge) it sends
    traffic to; other processes connected to its local proxy ports are the apps being routed.
  - ping, jitter and loss: measured here, once a second, with an ICMP echo to that node (or by timing a TCP
    handshake when the node does not answer ICMP). This is the PC -> node leg, NOT the end-to-end ping of the overlay.
  - FPS: the PresentMon service ExitLag installs (ExitLagPmService) answers any local process, through the
    PresentMonAPI2.dll in ExitLag's folder. Asked for the game in front (a full-screen window) only.
  - game, route, plan and the last session's summary: ExitLag's settings database (storage.db), opened read-only.

Nothing is injected into ExitLag or the game, nothing is written to ExitLag's files and no elevation is needed.

  python exitlag_bridge.py            run until stopped (what the scheduled task runs)
  python exitlag_bridge.py --once     measure for a few seconds, print the value, push nothing
  python exitlag_bridge.py --no-fps   leave the PresentMon service alone

Standard library only; Windows only (64-bit Python, as ExitLag's DLL is 64-bit).
"""
import collections
import ctypes
import ctypes.wintypes as wt
import json
import os
import re
import socket
import sqlite3
import sys
import time
import urllib.error
import urllib.request

AGENT = os.environ.get('PHONEBOX_AGENT', 'http://127.0.0.1:8765').rstrip('/')
KEY = os.environ.get('PHONEBOX_EXITLAG_KEY', 'exitlag')
EXITLAG_DIR = os.environ.get('EXITLAG_DIR', r'C:\Program Files\ExitLag')
STORAGE_DB = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'ExitLag', 'storage.db')

TICK = 1.0            # one ping sample a second
PUSH_ACTIVE = 2.0     # seconds between pushes while traffic is routed (each push carries every sample since)
PUSH_QUIET = 10.0     # ...and while ExitLag is idle or closed
TTL = 30              # the value disappears from the panel this long after the script stops
WINDOW = 30           # samples behind avg / jitter / loss
HISTORY = 60          # samples sent for the sparkline
NODE_STICKY = 20.0    # keep pinging a node this long after its last connection (UDP-only games show none)
PING_TIMEOUT = 1.0

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

# ------------------------------------------------------------------ Windows: processes, TCP table, foreground window
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
user32 = ctypes.WinDLL('user32', use_last_error=True)
iphlpapi = ctypes.WinDLL('iphlpapi')

kernel32.CreateToolhelp32Snapshot.restype = wt.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.CreateMutexW.restype = wt.HANDLE
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
user32.GetForegroundWindow.restype = wt.HWND
user32.MonitorFromWindow.restype = wt.HANDLE
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
INVALID_HANDLE = wt.HANDLE(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wt.DWORD), ('cntUsage', wt.DWORD), ('th32ProcessID', wt.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wt.DWORD), ('cntThreads', wt.DWORD),
                ('th32ParentProcessID', wt.DWORD), ('pcPriClassBase', wt.LONG), ('dwFlags', wt.DWORD),
                ('szExeFile', wt.WCHAR * 260)]


kernel32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


def processes():
    """pid -> executable name, for every process (names only: works for elevated ones too)."""
    out = {}
    snap = kernel32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == INVALID_HANDLE:
        return out
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(e)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out[e.th32ProcessID] = e.szExeFile
            ok = kernel32.Process32NextW(snap, ctypes.byref(e))
    finally:
        kernel32.CloseHandle(snap)
    return out


class TCPROW4(ctypes.Structure):
    _fields_ = [('state', wt.DWORD), ('laddr', ctypes.c_ubyte * 4), ('lport', wt.DWORD),
                ('raddr', ctypes.c_ubyte * 4), ('rport', wt.DWORD), ('pid', wt.DWORD)]


class TCPROW6(ctypes.Structure):
    _fields_ = [('laddr', ctypes.c_ubyte * 16), ('lscope', wt.DWORD), ('lport', wt.DWORD),
                ('raddr', ctypes.c_ubyte * 16), ('rscope', wt.DWORD), ('rport', wt.DWORD),
                ('state', wt.DWORD), ('pid', wt.DWORD)]


Conn = collections.namedtuple('Conn', 'state laddr lport raddr rport pid')
LISTEN, ESTABLISHED = 2, 5


def _port(v):
    return socket.ntohs(v & 0xFFFF)


def tcp_rows():
    """Every TCP connection and listener of the machine with its owner (GetExtendedTcpTable, IPv4 and IPv6)."""
    rows = []
    for family, row_type in ((socket.AF_INET, TCPROW4), (socket.AF_INET6, TCPROW6)):
        size = wt.DWORD(0)
        iphlpapi.GetExtendedTcpTable(None, ctypes.byref(size), False, family, 5, 0)  # TCP_TABLE_OWNER_PID_ALL
        for _ in range(4):  # the table can grow between the two calls
            buf = ctypes.create_string_buffer(size.value + 4096)
            size = wt.DWORD(len(buf))
            if iphlpapi.GetExtendedTcpTable(buf, ctypes.byref(size), False, family, 5, 0) == 0:
                break
        else:
            continue
        count = wt.DWORD.from_buffer(buf).value
        table = (row_type * count).from_buffer(buf, 4)
        for r in table:
            rows.append(Conn(r.state, socket.inet_ntop(family, bytes(r.laddr)), _port(r.lport),
                             socket.inet_ntop(family, bytes(r.raddr)), _port(r.rport), r.pid))
    return rows


def is_loopback(addr):
    return addr.startswith('127.') or addr == '::1'


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', wt.DWORD), ('rcMonitor', wt.RECT), ('rcWork', wt.RECT), ('dwFlags', wt.DWORD)]


def foreground():
    """(pid, covers_its_whole_monitor) of the window in front, or (0, False)."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, False
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    rect = wt.RECT()
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    mon = user32.MonitorFromWindow(hwnd, 2)
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)) or not mon or not user32.GetMonitorInfoW(mon, ctypes.byref(info)):
        return pid.value, False
    m = info.rcMonitor
    full = rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
    return pid.value, full


# ------------------------------------------------------------------ ExitLag's settings database (read-only)
def _text(v):
    return v.decode('utf-8', 'replace') if isinstance(v, (bytes, bytearray)) else ('' if v is None else str(v))


def _json(v):
    try:
        return json.loads(_text(v))
    except ValueError:
        return None


def name_from_icon(url):
    """'.../path_of_exile_22_1762798665826.png' -> 'Path Of Exile': the icon's file name is the only app name on disk."""
    stem = os.path.splitext(os.path.basename(url or ''))[0]
    stem = re.sub(r'(_\d+){1,2}$', '', stem)
    return ' '.join(w.capitalize() for w in re.split(r'[_\-\s]+', stem) if w)


def norm(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())


class Storage:
    """What ExitLag saved: plan, enabled apps with their route, and the last session. Re-read only when the file changes."""

    def __init__(self, path=STORAGE_DB):
        self.path, self.stamp, self.checked = path, None, 0.0
        self.plan, self.apps, self.last = None, {}, None

    def refresh(self, now):
        if now - self.checked < 5:
            return
        self.checked = now
        try:
            st = os.stat(self.path)
        except OSError:
            return
        stamp = (st.st_mtime_ns, st.st_size)
        if stamp == self.stamp:
            return
        try:
            self._read()
            self.stamp = stamp
        except sqlite3.Error:
            pass  # ExitLag is writing: the next round reads it

    def _read(self):
        uri = 'file:' + urllib.request.pathname2url(os.path.abspath(self.path)) + '?mode=ro'
        db = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            state = {n: v for n, v in db.execute('select name, value from state__text')}
            props = collections.defaultdict(dict)
            for app_id, k, v in db.execute('select id, property_name, property_value from apps'):
                props[app_id][k] = _text(v)
            names = {app_id: name_from_icon(_text(url)) for app_id, url in db.execute('select app_id, remote_path from icons')}
            diag = {n: v for n, v in db.execute('select name, value from internet_diagnostic__text')}
        finally:
            db.close()
        pinged = _json(diag.get('games_ping_v2')) or {}
        if isinstance(pinged.get('appId'), int) and pinged.get('appName'):
            names[pinged['appId']] = str(pinged['appName'])  # the one proper name ExitLag stores
        apps = {}
        for app_id, p in props.items():
            if p.get('enabled') != '1':
                continue
            route = p.get('fs_name') if p.get('automatic_fs') == '0' and p.get('fs_name') else 'Automática'
            apps[app_id] = {'name': names.get(app_id) or f'App {app_id}', 'route': route}
        self.apps = apps
        self.plan = _text(state.get('current_plan')) or None
        s = _json(state.get('last_session_data'))
        self.last = None
        if isinstance(s, dict):
            self.last = {'game': names.get(s.get('appId')) or None, 'avg': s.get('avgPing'), 'min': s.get('minPing'),
                         'max': s.get('maxPing'), 'loss': s.get('pktLossPerc'), 'jitter': s.get('avgJitter'),
                         'duration': s.get('duration')}

    def match(self, exe):
        """The enabled app a process belongs to, by name ('dota2.exe' -> Dota 2), or None."""
        stem = norm(os.path.splitext(exe or '')[0])
        if len(stem) < 3:
            return None
        for app in self.apps.values():
            n = norm(app['name'])
            if n and (n in stem or stem in n):
                return app
        return None


# ------------------------------------------------------------------ ping to the node
def tcp_ping(addr, port, timeout=PING_TIMEOUT):
    """Milliseconds of one TCP handshake, or None when it timed out or was refused."""
    family = socket.AF_INET6 if ':' in addr else socket.AF_INET
    s = socket.socket(family, socket.SOCK_STREAM)
    s.settimeout(timeout)
    start = time.perf_counter()
    try:
        s.connect((addr, port))
        return (time.perf_counter() - start) * 1000
    except OSError:
        return None
    finally:
        s.close()


iphlpapi.IcmpCreateFile.restype = wt.HANDLE
iphlpapi.IcmpSendEcho.restype = wt.DWORD
iphlpapi.IcmpSendEcho.argtypes = [wt.HANDLE, wt.DWORD, ctypes.c_char_p, wt.WORD, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, wt.DWORD]
_icmp = None


def icmp_ping(addr, timeout=PING_TIMEOUT):
    """Milliseconds of one ICMP echo (IPv4, whole milliseconds; needs no elevation on Windows), or None."""
    global _icmp
    if _icmp is None:
        _icmp = iphlpapi.IcmpCreateFile()
    if not _icmp or _icmp == INVALID_HANDLE:
        return None
    reply = ctypes.create_string_buffer(64)
    dest = int.from_bytes(socket.inet_aton(addr), 'little')
    if iphlpapi.IcmpSendEcho(_icmp, dest, b'phonebox', 8, None, reply, len(reply), int(timeout * 1000)) == 0:
        return None
    status, rtt = wt.DWORD.from_buffer(reply, 4).value, wt.DWORD.from_buffer(reply, 8).value
    return float(rtt) if status == 0 else None


class Pinger:
    """One node's ping. ICMP is the steadier clock (a TCP handshake also waits for the node's accept loop), so it is
    used while the node answers it; a node that never does is timed by TCP handshakes instead, as is an IPv6 one."""

    def __init__(self, addr, port):
        self.addr, self.port = addr, port
        self.icmp = ':' not in addr
        self.answered, self.silent = False, 0

    def sample(self):
        if self.icmp:
            rtt = icmp_ping(self.addr)
            if rtt is not None:
                self.answered = True
                return rtt
            if self.answered:
                return None  # a lost packet
            self.silent += 1
            if self.silent >= 3:
                self.icmp = False
        return tcp_ping(self.addr, self.port)


def ping_stats(samples):
    """now / avg / min / max / jitter (mean change between neighbours) / loss % over the newest WINDOW samples."""
    recent = list(samples)[-WINDOW:]
    ok = [s for s in recent if s is not None]
    if not recent:
        return None
    jitter = sum(abs(a - b) for a, b in zip(ok[1:], ok)) / (len(ok) - 1) if len(ok) > 1 else 0.0
    return {'now': round(recent[-1]) if recent[-1] is not None else None,
            'avg': round(sum(ok) / len(ok)) if ok else None,
            'min': round(min(ok)) if ok else None, 'max': round(max(ok)) if ok else None,
            'jitter': round(jitter, 1), 'loss': round(100 * (len(recent) - len(ok)) / len(recent), 1),
            'hist': [None if s is None else round(s) for s in list(samples)[-HISTORY:]]}


# ------------------------------------------------------------------ FPS from ExitLag's PresentMon service
class PM_QUERY_ELEMENT(ctypes.Structure):
    _fields_ = [('metric', ctypes.c_int), ('stat', ctypes.c_int), ('deviceId', ctypes.c_uint32),
                ('arrayIndex', ctypes.c_uint32), ('dataOffset', ctypes.c_uint64), ('dataSize', ctypes.c_uint64)]


class Fps:
    """Frames per second of one process, from the service's 1-second average. Any failure closes the session; it is
    opened again a minute later (ExitLag closed, its service restarted, an update replaced the DLL)."""

    def __init__(self, folder=EXITLAG_DIR):
        self.folder, self.dll, self.session, self.query = folder, None, None, None
        self.element, self.blob, self.pid, self.retry_at, self.error = None, None, 0, 0.0, None

    def _open(self):
        path = os.path.join(self.folder, 'PresentMonAPI2.dll')
        if not os.path.exists(path):
            raise OSError('PresentMonAPI2.dll not found in ' + self.folder)
        if self.dll is None:
            os.add_dll_directory(self.folder)
            dll = ctypes.WinDLL(path)
            vp, u32 = ctypes.c_void_p, ctypes.c_uint32
            dll.pmOpenSession.argtypes = [ctypes.POINTER(vp)]
            dll.pmCloseSession.argtypes = [vp]
            dll.pmGetIntrospectionRoot.argtypes = [vp, ctypes.POINTER(vp)]
            dll.pmFreeIntrospectionRoot.argtypes = [vp]
            dll.pmStartTrackingProcess.argtypes = [vp, u32]
            dll.pmStopTrackingProcess.argtypes = [vp, u32]
            dll.pmRegisterDynamicQuery.argtypes = [vp, ctypes.POINTER(vp), ctypes.POINTER(PM_QUERY_ELEMENT),
                                                   ctypes.c_uint64, ctypes.c_double, ctypes.c_double]
            dll.pmFreeDynamicQuery.argtypes = [vp]
            dll.pmPollDynamicQuery.argtypes = [vp, u32, ctypes.c_void_p, ctypes.POINTER(u32)]
            self.dll = dll
        session = ctypes.c_void_p()
        self._check(self.dll.pmOpenSession(ctypes.byref(session)), 'open session')
        self.session = session
        self.element = PM_QUERY_ELEMENT(self._metric_id('PM_METRIC_PRESENTED_FPS'), 1, 0, 0, 0, 0)  # PM_STAT_AVG
        query = ctypes.c_void_p()
        self._check(self.dll.pmRegisterDynamicQuery(session, ctypes.byref(query), ctypes.byref(self.element), 1, 1000.0, 0.0),
                    'register query')
        self.query = query
        # room for a few swap chains: the service fills one block of (offset + size) per chain
        self.block = int(self.element.dataOffset + self.element.dataSize) or 8
        self.blob = ctypes.create_string_buffer(self.block * 8)

    @staticmethod
    def _check(status, what):
        if status != 0:
            raise OSError(f'PresentMon: {what} failed ({status})')

    def _metric_id(self, symbol):
        """The metric's number in this build of the API, from its own description of itself (the enum moves between versions)."""
        root = ctypes.c_void_p()
        self._check(self.dll.pmGetIntrospectionRoot(self.session, ctypes.byref(root)), 'introspection')
        ptr = lambda a: ctypes.c_void_p.from_address(a).value or 0
        text = lambda p_str: ctypes.string_at(ptr(p_str)).decode('ascii', 'replace') if p_str else ''
        array = lambda p_arr: [ptr(ptr(p_arr) + 8 * i) for i in range(ctypes.c_size_t.from_address(p_arr + 8).value)]
        try:
            for enum in array(ptr(root.value + 8)):                       # root.pEnums
                if text(ptr(enum + 8)) != 'PM_METRIC':                     # enum.pSymbol
                    continue
                for key in array(ptr(enum + 24)):                          # enum.pKeys
                    if text(ptr(key + 8)) == symbol:                       # key.pSymbol
                        return ctypes.c_int.from_address(key + 4).value    # key.id
        finally:
            self.dll.pmFreeIntrospectionRoot(root)
        raise OSError('PresentMon: no metric ' + symbol)

    def close(self):
        try:
            if self.session:
                if self.pid:
                    self.dll.pmStopTrackingProcess(self.session, self.pid)
                if self.query:
                    self.dll.pmFreeDynamicQuery(self.query)
                self.dll.pmCloseSession(self.session)
        except OSError:
            pass
        self.session, self.query, self.pid = None, None, 0

    def read(self, pid, now):
        """FPS of `pid` (0: nothing to watch), or None while there is no figure."""
        if now < self.retry_at:
            return None
        try:
            if not pid:
                if self.session and self.pid:
                    self.dll.pmStopTrackingProcess(self.session, self.pid)
                    self.pid = 0
                return None
            if not self.session:
                self._open()
            if pid != self.pid:
                if self.pid:
                    self.dll.pmStopTrackingProcess(self.session, self.pid)
                    self.pid = 0
                self._check(self.dll.pmStartTrackingProcess(self.session, pid), 'track process')
                self.pid = pid
                return None  # the first average needs a second of frames
            chains = ctypes.c_uint32(8)
            self._check(self.dll.pmPollDynamicQuery(self.query, pid, self.blob, ctypes.byref(chains)), 'poll')
            best = 0.0
            for i in range(min(chains.value, 8)):  # a game can own several swap chains: the busiest is the game's
                best = max(best, ctypes.c_double.from_buffer(self.blob, i * self.block + self.element.dataOffset).value)
            self.error = None
            return round(best) if best >= 1 else None
        except OSError as ex:
            self.error = str(ex)
            self.close()
            self.retry_at = now + 60
            return None


# ------------------------------------------------------------------ one look at the machine
class Bridge:
    def __init__(self, use_fps=True):
        self.storage = Storage()
        self.fps = Fps() if use_fps else None
        self.samples = collections.deque(maxlen=HISTORY)
        self.node, self.node_seen, self.pinger = None, 0.0, None
        self.game_pid = 0

    def step(self, now):
        """Samples once and returns the value for the panel."""
        self.storage.refresh(now)
        procs = processes()
        exitlag = next((pid for pid, name in procs.items() if name.lower() == 'exitlag.exe'), 0)
        if not exitlag:
            self._forget()
            if self.fps:
                self.fps.read(0, now)
            return self._value('off', None, None, None, 0)

        rows = tcp_rows()
        proxy_ports = {c.lport for c in rows if c.pid == exitlag and c.state == LISTEN and is_loopback(c.laddr)}
        nodes = collections.Counter((c.raddr, c.rport) for c in rows
                                    if c.pid == exitlag and c.state == ESTABLISHED and not is_loopback(c.raddr) and c.rport != 443)
        routed = collections.Counter(c.pid for c in rows
                                     if c.pid != exitlag and c.state == ESTABLISHED and is_loopback(c.raddr) and c.rport in proxy_ports)
        if nodes:
            node = nodes.most_common(1)[0][0]
            if node != self.node:
                self.samples.clear()
                self.pinger = Pinger(*node)
            self.node, self.node_seen = node, now
        elif self.node and now - self.node_seen > NODE_STICKY:
            self._forget()

        # the game: a full-screen window in front is watched until its process ends (alt-tabbing away keeps it)
        front, full = foreground()
        if full and front and front != exitlag and procs.get(front, '').lower() not in ('explorer.exe', 'dwm.exe'):
            self.game_pid = front
        if self.game_pid not in procs:
            self.game_pid = 0
        fps = self.fps.read(self.game_pid if self.node else 0, now) if self.fps else None

        # the name on the widget: the full-screen game when it is one of ExitLag's enabled apps (a UDP game never shows
        # at the proxy, and a routed browser must not take its place), otherwise the busiest app at the proxy
        label = None
        app = self.storage.match(procs.get(self.game_pid)) if self.game_pid else None
        if not app:
            for pid, _ in routed.most_common():
                app = self.storage.match(procs.get(pid))
                label = label or os.path.splitext(procs.get(pid, ''))[0].capitalize() or None
                if app:
                    break
        if app:
            label = app['name']
        elif not label and self.game_pid:
            label = os.path.splitext(procs[self.game_pid])[0].capitalize()

        if not self.node:
            return self._value('idle', None, None, None, 0)
        self.samples.append(self.pinger.sample())
        return self._value('on', label, app['route'] if app else None, fps, len(routed))

    def _forget(self):
        self.node, self.node_seen = None, 0.0
        self.samples.clear()

    def _value(self, state, game, route, fps, apps):
        ping = ping_stats(self.samples) if state == 'on' else None
        value = {'v': 1, 'state': state, 'game': game, 'route': route, 'node': self.node[0] if self.node else None,
                 'ping': ping, 'fps': fps, 'apps': apps, 'plan': self.storage.plan, 'last': self.storage.last,
                 'at': int(time.time() * 1000)}
        # the fields a stock "Pushed value" widget reads
        if state == 'on' and ping and ping['now'] is not None:
            value.update(title='ExitLag', value=ping['now'], unit='ms', sub=game or 'conectado',
                         level='ok' if ping['now'] < 60 and ping['loss'] < 2 else 'warn' if ping['now'] < 120 and ping['loss'] < 5 else 'error')
        else:
            value.update(title='ExitLag', value={'on': 'sem resposta', 'idle': 'parado', 'off': 'fechado'}[state], sub='',
                         level='error' if state == 'on' else '')
        return value


def push(value):
    body = json.dumps(value, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(f'{AGENT}/api/push/{KEY}?ttl={TTL}', data=body, method='POST',
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=3) as r:
        r.read()


def main(argv):
    if sys.platform != 'win32' or ctypes.sizeof(ctypes.c_void_p) != 8:
        print('exitlag_bridge: needs 64-bit Python on Windows')
        return 2
    bridge = Bridge(use_fps='--no-fps' not in argv)
    if '--once' in argv:
        value = None
        for _ in range(4):
            started = time.monotonic()
            value = bridge.step(time.monotonic())
            time.sleep(max(0.0, TICK - (time.monotonic() - started)))
        if bridge.fps:
            if bridge.fps.error:
                value['fpsError'] = bridge.fps.error
            bridge.fps.close()
        print(json.dumps(value, ensure_ascii=False, indent=2))
        return 0
    # one instance: a second start (the task fired twice, a manual run) leaves quietly
    kernel32.CreateMutexW(None, False, 'Local\\PhoneBoxExitLagBridge')
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        print('exitlag_bridge: already running')
        return 0
    pushed_at, pushed_state, agent_down = 0.0, None, False
    try:
        while True:
            started = time.monotonic()
            value = bridge.step(started)
            gap = PUSH_ACTIVE if value['state'] == 'on' else PUSH_QUIET
            if value['state'] != pushed_state or started - pushed_at >= gap:
                try:
                    push(value)
                    pushed_at, pushed_state = started, value['state']
                    if agent_down:
                        print('exitlag_bridge: agent is back')
                    agent_down = False
                except (urllib.error.URLError, OSError) as ex:
                    if not agent_down:
                        print(f'exitlag_bridge: cannot reach the agent at {AGENT}: {ex}')
                    agent_down = True
                    pushed_at = started  # try again after the usual gap, not every second
            time.sleep(max(0.05, TICK - (time.monotonic() - started)))
    except KeyboardInterrupt:
        return 0
    finally:
        if bridge.fps:
            bridge.fps.close()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
