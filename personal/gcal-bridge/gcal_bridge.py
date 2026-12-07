#!/usr/bin/env python3
"""
Local bridge: a Google Calendar the account cannot share as an iCal link (a work Google Workspace account with the
"secret address" turned off) served as an .ics file on this computer only, for PhoneBox's Agenda widget.

    python gcal_bridge.py login     # once: sign in with Google in the browser (read-only access to events)
    python gcal_bridge.py url       # the address to paste in PhoneBox › Settings › Calendars
    python gcal_bridge.py serve     # keep running: refreshes every 10 minutes, serves on 127.0.0.1 only
    python gcal_bridge.py check     # fetch once and print how many events came back

Everything lives in ~/.phonebox-gcal: client_secret.json (the OAuth client you create in Google Cloud),
token.json (the refresh token, written by login), settings.json (port, calendars, days) and bridge.log.
Only the standard library is used. Events carry their title, time and location; descriptions, attendees and
links are left out. Declined and cancelled events are left out too.
"""
import base64, datetime as dt, hashlib, html, json, os, secrets, socket, stat, sys, threading, time, urllib.error
import urllib.parse, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.join(os.path.expanduser('~'), '.phonebox-gcal')
CLIENT = os.path.join(HOME, 'client_secret.json')
TOKEN = os.path.join(HOME, 'token.json')
SETTINGS = os.path.join(HOME, 'settings.json')
LOG = os.path.join(HOME, 'bridge.log')
SCOPE = 'https://www.googleapis.com/auth/calendar.events.readonly'
AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
API = 'https://www.googleapis.com/calendar/v3'
REFRESH_S = 600


# ---------- files ----------

def private(path):
    """Owner-only access: chmod 600 on macOS / Linux, an ACL with only the current user on Windows."""
    if os.name == 'nt':
        user = os.environ.get('USERNAME', '')
        if user:
            os.system(f'icacls "{path}" /inheritance:r /grant:r "{user}:F" >nul 2>&1')
    else:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def read_json(path, default=None):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, data, secret=False):
    os.makedirs(HOME, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
    if secret:
        private(tmp)
    os.replace(tmp, path)


def settings():
    s = read_json(SETTINGS, {}) or {}
    changed = False
    for key, value in (('port', 8791), ('calendars', ['primary']), ('days', 14), ('path', secrets.token_urlsafe(18))):
        if key not in s:
            s[key] = value
            changed = True
    if changed:
        write_json(SETTINGS, s, secret=True)
    return s


LOG_LOCK = threading.Lock()


def log(msg):
    line = f'{dt.datetime.now():%Y-%m-%d %H:%M:%S} {msg}'
    if sys.stderr:  # None under pythonw (the autostart runs without a console)
        print(line, file=sys.stderr, flush=True)
    with LOG_LOCK:  # the refresher thread and the server log at the same moment on start
        try:
            os.makedirs(HOME, exist_ok=True)
            if os.path.exists(LOG) and os.path.getsize(LOG) > 512 * 1024:
                os.replace(LOG, LOG + '.1')
            with open(LOG, 'a', encoding='utf-8') as f:
                f.write(line + '\n')
        except OSError:
            pass


# ---------- OAuth (installed app, loopback redirect, PKCE) ----------

def client():
    data = read_json(CLIENT)
    if not data:
        sys.exit(f'No OAuth client: save the JSON you downloaded from Google Cloud as {CLIENT}')
    c = data.get('installed') or data.get('web')
    if not c or 'client_id' not in c:
        sys.exit(f'{CLIENT} is not an OAuth client file (expected a "Desktop app" client)')
    return c


def post_form(url, fields):
    body = urllib.parse.urlencode(fields).encode()
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/x-www-form-urlencoded'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            detail = json.load(e)
        except Exception:
            detail = {'error': f'HTTP {e.code}'}
        raise RuntimeError(detail.get('error_description') or detail.get('error') or f'HTTP {e.code}') from None


def login():
    c = client()
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    state = secrets.token_urlsafe(16)
    got = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get('state', [''])[0] != state:
                self.send_response(400); self.end_headers(); return
            got.update({k: v[0] for k, v in q.items()})
            ok = 'code' in got
            page = ('<p>Pronto: a ponte da agenda está conectada. Pode fechar esta aba.</p>' if ok else
                    f'<p>O Google recusou: {html.escape(got.get("error", "?"))}. Veja o terminal.</p>')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(f'<!doctype html><meta charset="utf-8"><body style="font:16px system-ui;padding:40px">{page}'.encode())

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Callback)
    redirect = f'http://127.0.0.1:{server.server_address[1]}'
    url = AUTH_URL + '?' + urllib.parse.urlencode({
        'client_id': c['client_id'], 'redirect_uri': redirect, 'response_type': 'code', 'scope': SCOPE,
        'access_type': 'offline', 'prompt': 'consent', 'state': state,
        'code_challenge': challenge, 'code_challenge_method': 'S256'})
    print('Opening the Google sign-in in your browser. If it does not open, visit:\n' + url, flush=True)
    webbrowser.open(url)
    while not got:
        server.handle_request()
    server.server_close()
    if 'code' not in got:
        sys.exit(f'Sign-in refused: {got.get("error")}. "access_denied" or "admin_policy_enforced" after an '
                 '"Access blocked" page means the Workspace administrator does not allow this app.')
    tok = post_form(TOKEN_URL, {
        'code': got['code'], 'client_id': c['client_id'], 'client_secret': c.get('client_secret', ''),
        'redirect_uri': redirect, 'grant_type': 'authorization_code', 'code_verifier': verifier})
    if 'refresh_token' not in tok:
        sys.exit('Google returned no refresh token; run login again.')
    write_json(TOKEN, {'refresh_token': tok['refresh_token']}, secret=True)
    settings()
    print(f'Signed in. Token saved in {TOKEN}.')


class Access:
    def __init__(self):
        self.token, self.until = None, 0.0

    def get(self):
        if self.token and time.time() < self.until - 60:
            return self.token
        c, t = client(), read_json(TOKEN)
        if not t:
            raise RuntimeError('not signed in: run "python gcal_bridge.py login"')
        tok = post_form(TOKEN_URL, {'client_id': c['client_id'], 'client_secret': c.get('client_secret', ''),
                                    'refresh_token': t['refresh_token'], 'grant_type': 'refresh_token'})
        self.token, self.until = tok['access_token'], time.time() + int(tok.get('expires_in', 3600))
        return self.token


# ---------- Calendar API ----------

def get_json(url, token):
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + token})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get('error', {}).get('message', '')
        except Exception:
            msg = ''
        raise RuntimeError(f'Calendar API HTTP {e.code} {msg}'.strip()) from None


def fetch(access, cfg):
    now = dt.datetime.now(dt.timezone.utc)
    start = (now - dt.timedelta(days=1)).isoformat().replace('+00:00', 'Z')
    end = (now + dt.timedelta(days=int(cfg['days']) + 1)).isoformat().replace('+00:00', 'Z')
    events = []
    for cal in cfg['calendars']:
        page = None
        while True:
            q = {'timeMin': start, 'timeMax': end, 'singleEvents': 'true', 'orderBy': 'startTime', 'maxResults': '250',
                 'fields': 'nextPageToken,items(id,status,summary,location,start,end,attendees(self,responseStatus))'}
            if page:
                q['pageToken'] = page
            data = get_json(f'{API}/calendars/{urllib.parse.quote(cal, safe="")}/events?' + urllib.parse.urlencode(q),
                            access.get())
            events += data.get('items', [])
            page = data.get('nextPageToken')
            if not page:
                break
    return events


# ---------- iCalendar ----------

def esc(text):
    return (text or '').replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\r\n', '\\n').replace('\n', '\\n')


def fold(line):
    """RFC 5545: lines of at most 75 octets, continued with a leading space, never splitting a UTF-8 character."""
    out, cur, size = [], '', 0
    for ch in line:
        n = len(ch.encode('utf-8'))
        if size + n > 75:
            out.append(cur)
            cur, size = ' ', 1
        cur += ch
        size += n
    out.append(cur)
    return '\r\n'.join(out)


def when(prop, value):
    if 'date' in value:
        return f'{prop};VALUE=DATE:' + value['date'].replace('-', '')
    t = dt.datetime.fromisoformat(value['dateTime'].replace('Z', '+00:00')).astimezone(dt.timezone.utc)
    return f'{prop}:' + t.strftime('%Y%m%dT%H%M%SZ')


def declined(event):
    return any(a.get('self') and a.get('responseStatus') == 'declined' for a in event.get('attendees') or [])


def to_ics(events):
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//phonebox-gcal-bridge//EN', 'CALSCALE:GREGORIAN']
    for e in events:
        if e.get('status') == 'cancelled' or declined(e) or 'start' not in e or 'end' not in e:
            continue
        lines += ['BEGIN:VEVENT', f'UID:{esc(e.get("id", secrets.token_hex(8)))}@gcal-bridge', f'DTSTAMP:{stamp}',
                  when('DTSTART', e['start']), when('DTEND', e['end']),
                  'SUMMARY:' + esc(e.get('summary') or '(sem título)')]
        if e.get('location'):
            lines.append('LOCATION:' + esc(e['location']))
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ('\r\n'.join(fold(l) for l in lines) + '\r\n').encode('utf-8')


# ---------- server ----------

class State:
    ics = to_ics([])
    ok = False


def refresher(cfg):
    access = Access()
    while True:
        try:
            events = fetch(access, cfg)
            State.ics, State.ok = to_ics(events), True
            log(f'refreshed: {len(events)} events')
        except Exception as e:  # keep serving the last good copy
            log(f'refresh failed: {e}')
        time.sleep(REFRESH_S)


def serve():
    cfg = settings()
    if not read_json(TOKEN):
        sys.exit('Not signed in: run "python gcal_bridge.py login" first.')
    path = '/' + cfg['path'] + '.ics'

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != path or not State.ok:
                self.send_response(404 if self.path != path else 503)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header('Content-Type', 'text/calendar; charset=utf-8')
            self.send_header('Content-Length', str(len(State.ics)))
            self.end_headers()
            self.wfile.write(State.ics)

        def log_message(self, *a):
            pass

    try:
        server = ThreadingHTTPServer(('127.0.0.1', int(cfg['port'])), Handler)
    except OSError as e:
        sys.exit(f'Port {cfg["port"]} is taken ({e}); change "port" in {SETTINGS}.')
    threading.Thread(target=refresher, args=(cfg,), daemon=True).start()
    log(f'serving on 127.0.0.1:{cfg["port"]} (only this computer)')
    server.serve_forever()


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'login':
        login()
    elif cmd == 'url':
        cfg = settings()
        print(f'http://127.0.0.1:{cfg["port"]}/{cfg["path"]}.ics')
    elif cmd == 'serve':
        serve()
    elif cmd == 'check':
        events = fetch(Access(), settings())
        print(f'{len(events)} events in the next {settings()["days"]} days')
    else:
        print(__doc__.strip())
        sys.exit(2 if cmd else 0)


if __name__ == '__main__':
    socket.setdefaulttimeout(60)
    main()
