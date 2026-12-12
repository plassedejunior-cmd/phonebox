"""Proof of concept: puts the mascot's shop (loja_prototype.html) on the phone as a page of the panel.

    python install_page.py                 the shop: add the page after "Roteador", or refresh its HTML after the prototype changed
    python install_page.py mini            the small widget (the mascot, the clock, the time left), on a page of its own to look at
    python install_page.py home            the small widget on the Home page, in the place of its clock (same box)
    python install_page.py [mini|home] --fps    the same, with a frames-a-second readout on the stage (to check the phone)
    python install_page.py [mini|home] --remove take the page off again; for `home`, put the clock back

The small widget's page shows it twice, in a tall box and in a wide one, since it lays itself out for the box it
gets. To have it on another page, add a Custom HTML widget there in the panel's settings and paste the HTML that
`python install_page.py mini --print` writes out.

It goes through the agent's own settings API, like personal/exitlag/install_widget.py: the page is one Custom HTML
widget that fills it. The widget runs in a sandboxed frame that cannot load files, so the sprite atlas
(mascot_forms.png) is written into the HTML as a data URI. Before the page is added for the first time the agent's
config.json is copied beside itself as config.before-mascot-<time>.json. The clock that `home` takes off the Home
page is kept in replaced_home_clock.json, beside this script, for --remove to put back.
"""
import base64
import json
import os
import pathlib
import shutil
import sys
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
AGENT = os.environ.get('PHONEBOX_AGENT', 'http://127.0.0.1:8765').rstrip('/')
# what to say on the command line -> the page: its id, title, the page it comes after when that one is there, and its
# widgets (id, x, y, w, h); `mini` is the build flag that makes the prototype the small widget
PAGES = {
    'shop': {'id': 'mascot', 'title': 'Mascote', 'after': 'router', 'mini': False,
             'widgets': [('exitlag-mascot', 0, 0, 12, 6)]},
    'mini': {'id': 'mascot-mini', 'title': 'Mascote mini', 'after': 'mascot', 'mini': True,
             'widgets': [('exitlag-mascot-mini', 0, 0, 3, 6), ('exitlag-mascot-mini-wide', 3, 0, 4, 3)]},
}
ICON = '⚡'
# `home`: the small widget takes the box of this widget of this page
HOME_PAGE, HOME_REPLACES, HOME_WIDGET = 'home', 'clock', 'exitlag-mascot-mini'
KEPT = HERE / 'replaced_home_clock.json'

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def flag(html, name):
    off = name + ' = false'
    if html.count(off) != 1:
        raise SystemExit('loja_prototype.html no longer has the flag ' + off)
    return html.replace(off, name + ' = true')


def widget_html(mini=False, fps=False):
    """The prototype as one self-contained document."""
    html = (HERE / 'loja_prototype.html').read_text(encoding='utf-8')
    atlas = base64.b64encode((HERE / 'mascot_forms.png').read_bytes()).decode('ascii')
    ref = 'url(mascot_forms.png)'
    if html.count(ref) != 1:
        raise SystemExit('loja_prototype.html no longer refers to the atlas as ' + ref)
    html = html.replace(ref, 'url(data:image/png;base64,' + atlas + ')')
    if mini:
        html = flag(html, 'MINI_BUILD')
    if fps:
        html = flag(html, 'SHOW_FPS')
    return html


def backup(tag):
    config = pathlib.Path(os.environ.get('APPDATA', '')) / 'PhoneBox' / 'config.json'
    if config.is_file():
        copy = config.with_name('config.before-' + tag + '-' + time.strftime('%Y%m%d-%H%M%S') + '.json')
        shutil.copy2(config, copy)
        print(f'Cópia da configuração: {copy}')


def home(settings, argv):
    """Changes `settings` so that the small widget is where the Home page's clock is (or the clock is back).
    Returns what was done, or None with the reason printed when there is nothing to send."""
    page = next((p for p in settings.get('pages', []) if p.get('id') == HOME_PAGE), None)
    if page is None:
        print(f'O painel não tem a página "{HOME_PAGE}".')
        return None
    widgets = page.setdefault('widgets', [])
    mine = next((w for w in widgets if w.get('id') == HOME_WIDGET and w.get('type') == 'html'), None)
    if '--remove' in argv:
        if mine is None:
            print('O widget pequeno não está na Home.')
            return None
        at = widgets.index(mine)
        if KEPT.is_file():
            widgets[at] = json.loads(KEPT.read_text(encoding='utf-8'))
            return 'Relógio de volta na Home, no lugar do widget pequeno.'
        del widgets[at]
        return 'Widget pequeno tirado da Home (o relógio que estava lá não foi guardado: adicione-o nas configurações).'
    html = widget_html(True, '--fps' in argv)
    if mine is not None:
        mine.setdefault('options', {})['html'] = html
        return f'Widget pequeno da Home atualizado ({len(html) // 1024} KB).'
    old = next((w for w in widgets if w.get('id') == HOME_REPLACES), None)
    if old is None:
        print(f'A Home não tem o widget "{HOME_REPLACES}" para dar lugar ao pequeno.')
        return None
    backup('mascot-home')
    KEPT.write_text(json.dumps(old, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    widgets[widgets.index(old)] = {'id': HOME_WIDGET, 'type': 'html', 'x': old.get('x', 0), 'y': old.get('y', 0),
                                   'w': old.get('w', 4), 'h': old.get('h', 3),
                                   'options': {'html': html, 'transparent': False, 'url': ''}}
    return f'Widget pequeno na Home, no lugar do relógio ({len(html) // 1024} KB).'


def put(settings, version):
    req = urllib.request.Request(f'{AGENT}/api/settings', data=json.dumps(settings, ensure_ascii=False).encode('utf-8'),
                                 method='PUT', headers={'Content-Type': 'application/json; charset=utf-8'})
    if version:
        req.add_header('X-Config-Version', version)
    try:
        with urllib.request.urlopen(req, timeout=20):
            return True
    except urllib.error.HTTPError as e:
        print(f'O agente recusou a mudança ({e.code}): {e.read().decode("utf-8", "replace")[:300]}')
        return False


def main(argv):
    names = [a for a in argv if not a.startswith('-')]
    if len(names) > 1 or (names and names[0] not in PAGES and names[0] != 'home'):
        print('Páginas: ' + ', '.join(PAGES) + ', home')
        return 2
    if names and names[0] == 'home':
        try:
            with urllib.request.urlopen(f'{AGENT}/api/settings', timeout=10) as r:
                settings, version = json.load(r), r.headers.get('X-Config-Version')
        except (urllib.error.URLError, OSError) as e:
            print(f'O agente não respondeu em {AGENT}: {e}')
            return 1
        done = home(settings, argv)
        if done is None:
            return 1
        if not put(settings, version):
            return 1
        print(done)
        return 0
    spec = PAGES[names[0] if names else 'shop']
    page_id, title, ids = spec['id'], spec['title'], [w[0] for w in spec['widgets']]
    if '--print' in argv:
        sys.stdout.write(widget_html(spec['mini'], '--fps' in argv))
        return 0
    try:
        with urllib.request.urlopen(f'{AGENT}/api/settings', timeout=10) as r:
            settings, version = json.load(r), r.headers.get('X-Config-Version')
    except (urllib.error.URLError, OSError) as e:
        print(f'O agente não respondeu em {AGENT}: {e}')
        return 1
    pages = settings.setdefault('pages', [])
    mine = next((p for p in pages if p.get('id') == page_id), None)

    if '--remove' in argv:
        if mine is None:
            print(f'A página "{title}" não está no painel.')
            return 0
        pages.remove(mine)
        done = f'Página "{title}" removida.'
    else:
        html = widget_html(spec['mini'], '--fps' in argv)
        if mine is not None:
            for w in mine.get('widgets', []):
                if w.get('id') in ids and w.get('type') == 'html':
                    w.setdefault('options', {})['html'] = html
            done = f'Página "{mine.get("title")}" atualizada (posição {pages.index(mine) + 1}, {len(html) // 1024} KB por widget).'
        else:
            backup(page_id)
            new = {'id': page_id, 'title': title, 'icon': ICON, 'enabled': True, 'widgets': [
                {'id': wid, 'type': 'html', 'x': x, 'y': y, 'w': w, 'h': h,
                 'options': {'html': html, 'transparent': False, 'url': ''}} for wid, x, y, w, h in spec['widgets']]}
            at = next((i + 1 for i, p in enumerate(pages) if p.get('id') == spec['after']), len(pages))
            pages.insert(at, new)
            done = f'Página "{title}" adicionada como página {at + 1} ({len(html) // 1024} KB por widget).'

    if not put(settings, version):
        return 1
    print(done)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
