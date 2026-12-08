"""personal build: puts widget.html on the panel as a Custom HTML widget, through the agent's own settings API.

  python install_widget.py            add it, or refresh its HTML after widget.html changed
  python install_widget.py --remove   take it off again (and the page, if this script made it and nothing else is on it)

The first run makes a page "Jogo" with the widget filling it. The widget is found again by its id ("exitlag"), so
it can be moved, resized or put on another page in the settings: a later run only replaces its HTML.
The layout sync carries the page to the other computers; where no bridge runs the widget says so and stays quiet.
"""
import json
import os
import sys
import urllib.error
import urllib.request

AGENT = os.environ.get('PHONEBOX_AGENT', 'http://127.0.0.1:8765').rstrip('/')
WIDGET_ID = 'exitlag'
PAGE = {'id': 'game', 'title': 'Jogo', 'icon': '🎮', 'enabled': True}

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def main(argv):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'widget.html'), encoding='utf-8') as f:
        html = f.read()
    try:
        with urllib.request.urlopen(f'{AGENT}/api/settings', timeout=10) as r:
            settings, version = json.load(r), r.headers.get('X-Config-Version')
    except (urllib.error.URLError, OSError) as e:
        print(f'O agente do PhoneBox não respondeu em {AGENT}: {e}')
        return 1
    pages = settings.setdefault('pages', [])
    found = [(p, w) for p in pages for w in p.get('widgets', []) if w.get('id') == WIDGET_ID and w.get('type') == 'html']

    if '--remove' in argv:
        if not found:
            print('O widget do ExitLag não está no painel.')
            return 0
        for page, widget in found:
            page['widgets'].remove(widget)
            if page.get('id') == PAGE['id'] and not page['widgets']:
                pages.remove(page)
        done = 'Widget do ExitLag removido.'
    elif found:
        for _, widget in found:
            widget.setdefault('options', {})['html'] = html
        done = f'Widget do ExitLag atualizado (página "{found[0][0].get("title")}").'
    else:
        page = next((p for p in pages if p.get('id') == PAGE['id']), None)
        if page is None:
            page = dict(PAGE, widgets=[])
            pages.append(page)
        elif page.get('widgets'):
            print(f'A página "{page.get("title")}" já tem widgets: adicione um Custom HTML com o id "{WIDGET_ID}" nas '
                  'configurações e rode de novo.')
            return 1
        page.setdefault('widgets', []).append({'id': WIDGET_ID, 'type': 'html', 'x': 0, 'y': 0, 'w': 12, 'h': 6,
                                               'options': {'html': html, 'url': '', 'transparent': False}})
        done = f'Widget do ExitLag adicionado na página nova "{PAGE["title"]}".'

    req = urllib.request.Request(f'{AGENT}/api/settings', data=json.dumps(settings, ensure_ascii=False).encode('utf-8'),
                                 method='PUT', headers={'Content-Type': 'application/json; charset=utf-8'})
    if version:
        req.add_header('X-Config-Version', version)
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except urllib.error.HTTPError as e:
        print(f'O agente recusou a mudança ({e.code}): {e.read().decode("utf-8", "replace")[:300]}')
        return 1
    print(done)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
