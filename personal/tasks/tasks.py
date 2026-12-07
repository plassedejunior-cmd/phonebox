"""Claude's side of "me lembra aí", the user's task list (shown on the phone by phone-tasks.js in the panel).

The list lives in a Supabase function (personal/me-lembra-ai). This script talks to it directly, so it works on any
computer, whichever one the phone is connected to. The function's address carries a secret; it comes from the
environment variable ML_BASE_URL or from the line ML_BASE_URL=... in ~/.phonebox-keys/me-lembra-ai.env, never from
the repository.

  python tasks.py list [--json]
  python tasks.py add "Text" ["Another"...]
  python tasks.py done N|ID ...      undo N|ID ...      rm N|ID ...
  python tasks.py edit N|ID "New text"
  python tasks.py clear-done

N is the number `list` shows. Standard library only; Windows and macOS.
"""
import json
import os
import sys
import urllib.error
import urllib.request

ENV_FILE = os.path.join(os.path.expanduser('~'), '.phonebox-keys', 'me-lembra-ai.env')

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def base_url():
    url = os.environ.get('ML_BASE_URL', '')
    if not url:
        try:
            with open(ENV_FILE, encoding='utf-8') as f:
                for line in f:
                    if line.startswith('ML_BASE_URL='):
                        url = line.split('=', 1)[1].strip()
        except OSError:
            pass
    if not url.startswith('https://'):
        sys.exit(f'No address for the task list: set ML_BASE_URL or create {ENV_FILE} (see personal/tasks/README.md).')
    return url.rstrip('/')


def call(path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(base_url() + path, data=data, method='POST' if data else 'GET',
                                 headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)['items']
    except urllib.error.HTTPError as e:
        # the address is a secret: never echo it
        sys.exit(f'The task list answered {e.code}.' + (' The address (ML_BASE_URL) is not accepted.' if e.code == 404 else ''))
    except urllib.error.URLError as e:
        sys.exit(f'The task list is not reachable: {e.reason}')


def resolve(ref, items):
    if ref.isdigit() and 1 <= int(ref) <= len(items):
        return items[int(ref) - 1]['id']
    if any(t['id'] == ref for t in items):
        return ref
    sys.exit(f'No task "{ref}". Run "list" for the numbers.')


def show(items):
    for i, t in enumerate(items, 1):
        print(f"{i:>2}. [{'x' if t.get('done') else ' '}] {t['text']}")
    if not items:
        print('(empty)')


def main(argv):
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__)
        return
    cmd, args = argv[0], argv[1:]
    if cmd == 'list':
        items = call('/tasks')
        if '--json' in args:
            print(json.dumps({'items': items}, ensure_ascii=False, indent=1))
        else:
            show(items)
        return
    if cmd == 'add':
        texts = [a.strip() for a in args if a.strip()]
        if not texts:
            sys.exit('add needs a text')
        ops = [{'op': 'add', 'text': x[:300]} for x in texts]
    elif cmd in ('done', 'undo', 'rm', 'remove'):
        if not args:
            sys.exit(f'{cmd} needs a number or id')
        items = call('/tasks')
        ops = [{'op': 'remove' if cmd == 'rm' else cmd, 'task': resolve(a, items)} for a in args]
    elif cmd == 'edit':
        if len(args) < 2:
            sys.exit('edit needs a number or id and the new text')
        ops = [{'op': 'edit', 'task': resolve(args[0], call('/tasks')), 'text': ' '.join(args[1:])[:300]}]
    elif cmd == 'clear-done':
        ops = [{'op': 'clear-done'}]
    else:
        sys.exit(f'Unknown command "{cmd}". See --help.')
    show(call('/ops', {'ops': ops}))  # the list as it is now


if __name__ == '__main__':
    main(sys.argv[1:])
