# ExitLag on the panel (personal build)

A page for playing: the ping to the ExitLag node with its last minute as a graph, jitter, packet loss, the game's
FPS, and the computer's CPU and GPU. ExitLag has no public API, so `exitlag_bridge.py` reads only what the installed
client leaves in the open, as an ordinary process, and pushes it to the agent (`POST /api/push/exitlag`). Neither the
agent nor the app is changed: the widget is a stock **Custom HTML** widget holding `widget.html`.

| On the widget | Where it comes from |
|---|---|
| Connected or not, the node, the routed apps | The system's TCP table: ExitLag's own connections, and other processes connected to its local proxy |
| Ping, jitter, loss | Measured by the script once a second: an ICMP echo to the node (a TCP handshake when it does not answer ICMP) |
| FPS | ExitLag's PresentMon service (`ExitLagPmService`), through the `PresentMonAPI2.dll` in ExitLag's folder, for the full-screen window in front |
| Game, route, plan, last session | ExitLag's `storage.db` (`%LOCALAPPDATA%\ExitLag`), opened read-only |
| CPU, GPU | The panel's own data |

Nothing is injected into ExitLag or the game, nothing is written to ExitLag's files, and no elevation is needed.

## What it is not

- **The ping is the PC → node leg**, not the end-to-end ping the ExitLag overlay shows: the node → game server part is
  known only inside the client. The trend, the spikes and the losses of your own connection show; the number is lower.
- **A UDP-only game shows no node of its own.** The node is found through ExitLag's TCP connections. With a browser
  routed as well, the ping shown can be the browser's node. Not yet checked in a real match.
- **The game is the full-screen window in front.** A windowed game gets no FPS and is named only if it uses TCP.

The client's debug log (`ExitLag.exe --logging`, `client.log` in its folder) carries the real per-route RTT and jitter;
reading it, or the client's own data once it is exposed, would replace the measured ping.

## Set up (Windows PC)

```powershell
python personal\exitlag\exitlag_bridge.py --once                                   # one look, prints the value, pushes nothing
python personal\exitlag\install_widget.py                                          # the page "Jogo" with the widget (done on 2026-12-08)
powershell -ExecutionPolicy Bypass -File personal\exitlag\install-windows.ps1     # run the bridge hidden, from every logon
```

`install_widget.py` finds the widget again by its id (`exitlag`): move or resize it in the settings, and run the script
again after changing `widget.html` to refresh it. `install_widget.py --remove` takes it off. The layout sync carries
the page to the other computers; where no bridge runs, the widget says "Sem dados".

The value expires 30 seconds after the bridge stops. `--no-fps` leaves the PresentMon service alone. A stock
**Pushed value** widget with the key `exitlag` shows the ping too.
