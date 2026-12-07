"""personal build: keeps the PhoneBox layout the same on every computer the phone uses.

The agent has no sync of its own, so this script runs every minute on each computer (launchd on the Mac, Task
Scheduler on Windows) and moves the synced part of the settings through a private Git repository:

  - what syncs: "pages" (pages and widgets) and "display" (appearance, theme, wallpaper dim/blur, page bar...).
  - what stays on each computer: everything else (Wi-Fi pairing and keys, shortcuts, sensors, Discord, Steam...),
    and uploaded pictures (wallpaper image, page photos), which are files, not settings.

It only uses the agent's own settings API (GET/PUT /api/settings with X-Config-Version), so the agent is not changed.
If the settings page is open while a change arrives, its next Save says the settings changed in another tab:
reload the page.

  python layout_sync.py sync          one round (what the scheduler runs)
  python layout_sync.py status        what would happen, changes nothing
  python layout_sync.py seed          make THIS computer's layout the standard (overwrites the shared copy)

Rules for each round: a change made here is sent; a change made on another computer is applied here; if both
changed since the last round, the most recent one wins. The first round on a computer that never synced takes the
shared copy, if there is one; it never sends a layout by itself (use seed for that).

Standard library and the git command only; Windows and macOS.
"""
import datetime as dt
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

AGENT = os.environ.get('PHONEBOX_AGENT', 'http://127.0.0.1:8765').rstrip('/')
REPO_URL = os.environ.get('PHONEBOX_LAYOUT_REPO', 'https://github.com/plassedejunior-cmd/phonebox-layout.git')
HOME = os.environ.get('PHONEBOX_LAYOUT_HOME', os.path.join(os.path.expanduser('~'), '.phonebox-layout-sync'))
CLONE = os.path.join(HOME, 'repo')
STATE = os.path.join(HOME, 'state.json')
LOCK = os.path.join(HOME, 'lock')
LOG = os.path.join(HOME, 'sync.log')
FILE = 'layout.json'
BRANCH = 'main'
SYNCED = ('pages', 'display')
HOST = socket.gethostname()[:60]

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


class Skip(Exception):
    """Nothing can be done this round (agent off, no internet...): try again next round."""


def log(msg):
    line = f'{dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")} {msg}'
    print(line)
    try:
        os.makedirs(HOME, exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > 512_000:
            os.replace(LOG, LOG + '.old')
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except OSError:
        pass


def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def digest(data):
    canon = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(canon.encode('utf-8')).hexdigest()


# ---- agent ----

def read_settings():
    try:
        with urllib.request.urlopen(f'{AGENT}/api/settings', timeout=10) as r:
            return json.load(r), r.headers.get('X-Config-Version')
    except (urllib.error.URLError, OSError) as e:
        raise Skip(f'PhoneBox agent not reachable at {AGENT}: {e}')


def synced_part(settings):
    return {k: settings.get(k) for k in SYNCED}


def write_settings(settings, version):
    body = json.dumps(settings, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(f'{AGENT}/api/settings', data=body, method='PUT',
                                 headers={'Content-Type': 'application/json; charset=utf-8'})
    if version:
        req.add_header('X-Config-Version', version)
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', 'replace')[:300]
        if e.code == 409:
            raise Skip('settings changed while applying (settings page saving?): retry next round')
        raise RuntimeError(f'agent refused the layout ({e.code}): {detail}')
    except (urllib.error.URLError, OSError) as e:
        raise Skip(f'PhoneBox agent not reachable at {AGENT}: {e}')


# ---- shared copy (git) ----

def git(*args, check=True):
    p = subprocess.run(['git', '-C', CLONE, *args], capture_output=True, text=True, encoding='utf-8',
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if check and p.returncode != 0:
        raise Skip(f'git {args[0]} failed: {(p.stderr or p.stdout).strip()[:300]}')
    return p


def fetch_shared():
    """Brings the clone up to date with the shared repository. Returns the shared document, or None if it is empty."""
    if not os.path.isdir(os.path.join(CLONE, '.git')):
        os.makedirs(HOME, exist_ok=True)
        p = subprocess.run(['git', 'clone', '-q', REPO_URL, CLONE], capture_output=True, text=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if p.returncode != 0:
            raise Skip(f'git clone failed: {p.stderr.strip()[:300]}')
        git('config', 'user.name', 'PhoneBox layout sync')
        git('config', 'user.email', 'layout-sync@phonebox.invalid')
    git('fetch', '-q', 'origin')
    if git('rev-parse', '--verify', '-q', f'origin/{BRANCH}', check=False).returncode != 0:
        return None  # empty repository: nobody has sent a layout yet
    git('checkout', '-q', '-B', BRANCH, f'origin/{BRANCH}')
    git('reset', '-q', '--hard', f'origin/{BRANCH}')
    path = os.path.join(CLONE, FILE)
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    doc['hash'] = digest(doc['data'])  # never trust the stored one
    return doc


def send_shared(data, changed_at):
    doc = {'format': 1, 'updatedAt': changed_at, 'from': HOST, 'data': data}
    if git('rev-parse', '--verify', '-q', 'HEAD', check=False).returncode != 0:
        git('checkout', '-q', '-B', BRANCH)
    with open(os.path.join(CLONE, FILE), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(doc, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')
    git('add', FILE)
    git('commit', '-q', '-m', f'Layout from {HOST}')
    p = git('push', '-q', 'origin', BRANCH, check=False)
    if p.returncode != 0:
        git('reset', '-q', '--hard', f'origin/{BRANCH}', check=False)
        raise Skip('the shared copy changed meanwhile: retry next round')
    return digest(data)


# ---- state ----

def load_state():
    try:
        with open(STATE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_state(state):
    os.makedirs(HOME, exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE)


def acquire_lock():
    os.makedirs(HOME, exist_ok=True)
    try:
        if time.time() - os.path.getmtime(LOCK) < 300:
            return False
        os.remove(LOCK)
    except OSError:
        pass
    try:
        os.close(os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except OSError:
        return False


# ---- one round ----

def apply_shared(doc, state):
    settings, version = read_settings()
    for k in SYNCED:
        if doc['data'].get(k) is not None:
            settings[k] = doc['data'][k]
    write_settings(settings, version)
    after, _ = read_settings()
    # the agent may tidy what it saves (defaults, ids): remember what it actually keeps, so that tidying is not
    # taken for a change made here and sent back
    state.update(local=digest(synced_part(after)), shared=doc['hash'], localChangedAt=None)
    log(f'applied the layout from {doc.get("from")} ({doc.get("updatedAt")})')


def round_(mode):
    state = load_state()
    settings, _ = read_settings()
    local = synced_part(settings)
    local_hash = digest(local)
    doc = fetch_shared()

    state.pop('lastSkip', None)
    if mode == 'seed':
        h = send_shared(local, now_iso())
        state.update(local=local_hash, shared=h, localChangedAt=None)
        save_state(state)
        return log('sent this computer\'s layout as the standard (seed)')

    if 'local' not in state:  # first round here: take the shared copy, never send
        if doc is None:
            return print('no shared layout yet: run "seed" on the computer whose layout is the standard')
        if mode_dry:
            return print(f'first round: would apply the layout from {doc.get("from")}')
        apply_shared(doc, state)
        return save_state(state)

    local_changed = local_hash != state['local']
    shared_changed = doc is not None and doc['hash'] != state.get('shared')
    if local_changed and not state.get('localChangedAt'):
        state['localChangedAt'] = now_iso()  # first seen now: within a round of when it was made
        if not mode_dry:
            save_state(state)

    if not local_changed and not shared_changed:
        return print('in sync') if mode_dry else None
    if shared_changed and (not local_changed or doc.get('updatedAt', '') > state['localChangedAt']):
        if local_changed:
            log(f'both changed: the one from {doc.get("from")} is newer, the change made here is replaced')
        if mode_dry:
            return print(f'would apply the layout from {doc.get("from")} ({doc.get("updatedAt")})')
        apply_shared(doc, state)
    else:
        if mode_dry:
            return print('would send the layout changed here')
        h = send_shared(local, state['localChangedAt'])
        state.update(local=local_hash, shared=h, localChangedAt=None)
        log('sent the layout changed here')
    save_state(state)


mode_dry = False


def main(argv):
    global mode_dry
    cmd = argv[0] if argv else 'sync'
    if cmd not in ('sync', 'status', 'seed'):
        print(__doc__)
        sys.exit(2)
    mode_dry = cmd == 'status'
    if not acquire_lock():
        return print('another round is running')
    try:
        round_(cmd)
    except Skip as e:
        # a computer with the agent off or without internet would write this every minute: only log when it changes
        state = load_state()
        if cmd != 'sync' or state.get('lastSkip') != str(e):
            log(f'skipped: {e}')
        if cmd == 'sync' and state.get('lastSkip') != str(e) and 'local' in state:
            state['lastSkip'] = str(e)
            save_state(state)
        return
    except Exception as e:  # keep the scheduler quiet, but leave a trace
        log(f'error: {type(e).__name__}: {e}')
        sys.exit(1)
    finally:
        try:
            os.remove(LOCK)
        except OSError:
            pass


if __name__ == '__main__':
    main(sys.argv[1:])
