"""Claude's side of the phone's task list (see phone-tasks.js in the panel).

The list lives on the phone. This script only talks to the PhoneBox agent on this computer:
  - reads the list the phone last published there ("claude-tasks"),
  - leaves operations for the phone in "claude-tasks-inbox"; the phone applies them within ~15 s while it is
    connected to this computer, and later (when it connects here again) otherwise.

  python tasks.py list [--json]
  python tasks.py add "Text" ["Another"...]
  python tasks.py done N|ID ...      undo N|ID ...      rm N|ID ...
  python tasks.py edit N|ID "New text"
  python tasks.py clear-done

N is the number `list` shows. Standard library only; Windows and macOS.
"""
import json
import os
import secrets
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

AGENT = os.environ.get('PHONEBOX_AGENT', 'http://127.0.0.1:8765').rstrip('/')
INBOX, STATE = 'claude-tasks-inbox', 'claude-tasks'
BY = socket.gethostname()[:40]

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def get(key):
    try:
        with urllib.request.urlopen(f'{AGENT}/api/push/{key}', timeout=5) as r:
            data = json.load(r).get('data')
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except urllib.error.URLError as e:
        sys.exit(f'PhoneBox agent not reachable at {AGENT}: {e.reason}')
    if isinstance(data, str):
        try:
            return json.loads(data)
        except ValueError:
            return None
    return data


def put(key, value):
    body = json.dumps(value, ensure_ascii=False).encode()
    req = urllib.request.Request(f'{AGENT}/api/push/{key}', data=body, method='POST',
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=5) as r:
        r.read()


def state():
    s = get(STATE) or {}
    return s.get('items') or [], set(s.get('applied') or []), s


def pending(applied):
    inbox = get(INBOX) or {}
    return [op for op in inbox.get('ops') or [] if op.get('id') not in applied]


def send(new_ops):
    """Adds operations to the inbox, dropping those the phone has already applied (so it never grows)."""
    _, applied, _ = state()
    ops = pending(applied)
    now = int(time.time() * 1000)
    for op in new_ops:
        op.update(id='o' + secrets.token_hex(6), at=now, by=BY)
        ops.append(op)
    put(INBOX, {'ops': ops[-200:]})


def view():
    """The list as the phone published it, with this computer's operations it has not applied yet laid over it."""
    items, applied, s = state()
    items = [dict(t) for t in items]
    waiting = pending(applied)
    for op in waiting:
        t = next((t for t in items if t['id'] == op.get('task')), None)
        if op['op'] == 'add' and not t:
            items.append({'id': op['task'], 'text': op['text'], 'done': False, 'pending': True})
        elif t and op['op'] in ('done', 'undo'):
            t.update(done=op['op'] == 'done', pending=True)
        elif t and op['op'] == 'edit':
            t.update(text=op['text'], pending=True)
        elif t and op['op'] == 'remove':
            t['removed'] = True
    items = [t for t in items if not t.get('removed')]
    if any(op['op'] == 'clear-done' for op in waiting):
        items = [t for t in items if not t.get('done')]
    items.sort(key=lambda t: bool(t.get('done')))
    return items, s, waiting


def resolve(ref, items):
    if ref.isdigit() and 1 <= int(ref) <= len(items):
        return items[int(ref) - 1]['id']
    if any(t['id'] == ref for t in items):
        return ref
    sys.exit(f'No task "{ref}". Run "list" for the numbers.')


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    items, s, waiting = view()
    if cmd == 'list':
        if '--json' in args:
            print(json.dumps({'items': items, 'phoneUpdated': s.get('at'), 'waiting': len(waiting)}, ensure_ascii=False, indent=1))
            return
        if not s:
            print('(the phone has not published the list on this computer yet)')
        for i, t in enumerate(items, 1):
            print(f"{i:>2}. [{'x' if t.get('done') else ' '}] {t['text']}{'  (waiting for the phone)' if t.get('pending') else ''}")
        if not items:
            print('(empty)')
        if waiting:
            print(f'{len(waiting)} change(s) waiting for the phone to connect to this computer.')
        return
    if cmd == 'add':
        texts = [a.strip() for a in args if a.strip()]
        if not texts:
            sys.exit('add needs a text')
        send([{'op': 'add', 'task': 't' + secrets.token_hex(5), 'text': x[:300]} for x in texts])
    elif cmd in ('done', 'undo', 'rm', 'remove'):
        if not args:
            sys.exit(f'{cmd} needs a number or id')
        op = 'remove' if cmd == 'rm' else cmd
        send([{'op': op, 'task': resolve(a, items)} for a in args])
    elif cmd == 'edit':
        if len(args) < 2:
            sys.exit('edit needs a number or id and the new text')
        send([{'op': 'edit', 'task': resolve(args[0], items), 'text': ' '.join(args[1:])[:300]}])
    elif cmd == 'clear-done':
        send([{'op': 'clear-done'}])
    else:
        sys.exit(f'Unknown command "{cmd}". See --help.')
    print('Sent. The phone applies it within ~15 s while connected to this computer.')


if __name__ == '__main__':
    main(sys.argv[1:])
