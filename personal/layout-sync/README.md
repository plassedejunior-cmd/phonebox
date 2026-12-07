# Layout sync (personal build)

Keeps the PhoneBox layout the same on every computer the phone uses (today: the Windows PC and the Mac). The agent
has no sync of its own; `layout_sync.py` runs every minute on each computer and moves the synced part of the
settings through a **private** repository, <https://github.com/plassedejunior-cmd/phonebox-layout>. Never put that
layout in this public fork: some widgets keep private addresses.

| Syncs | Stays on each computer |
|---|---|
| `pages`: pages and widgets (order, place, options) | Wi-Fi pairing and keys, shortcuts, sensors, Discord, Steam and the other connections |
| `display`: appearance, theme, wallpaper dim/blur, page bar… | Uploaded pictures (wallpaper image, page photos): upload them once on each computer |

A change made on one computer reaches the other within about a minute, also later if that computer was off. If both
changed since the last round, the most recent one wins. It only uses the agent's own settings API, so neither the
agent nor the app is changed. If the settings page is open while a change arrives, its next Save reports that the
settings changed in another tab: reload the page.

```sh
python layout_sync.py status   # what would happen, changes nothing
python layout_sync.py sync     # one round (what the scheduler runs)
python layout_sync.py seed     # make THIS computer's layout the standard (overwrites the shared copy)
```

Log: `~/.phonebox-layout-sync/sync.log` (`%USERPROFILE%\.phonebox-layout-sync\sync.log` on Windows). The first round
on a computer that never synced takes the shared copy; it never sends a layout by itself.

## Set up

**Mac** (done on 2026-12-07): `sh personal/layout-sync/install-mac.sh` (launchd job `personal.phonebox.layout-sync`).

**Windows PC** (its layout is the standard; done on 2026-12-07), from the repository root, after `git pull`:

1. `git` must reach the private repository: `git ls-remote https://github.com/plassedejunior-cmd/phonebox-layout.git`
   must not fail (sign in with `gh auth login` or Git Credential Manager if it asks).
2. `python personal\layout-sync\layout_sync.py seed`: sends the Windows layout as the standard. Within a minute
   the Mac takes it.
3. `powershell -ExecutionPolicy Bypass -File personal\layout-sync\install-windows.ps1`: runs it every minute
   (scheduled task `PhoneBoxLayoutSync`, hidden).
4. `python personal\layout-sync\layout_sync.py status` should say `in sync`.
