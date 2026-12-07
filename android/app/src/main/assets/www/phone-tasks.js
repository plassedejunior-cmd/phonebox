// Personal build: "me lembra aí", the user's task list, shared with Claude.
//
// The list lives in a Supabase function (personal/me-lembra-ai). The phone reads it there and sends its own changes
// there, straight over the internet, so it no longer matters which computer the phone is connected to; Claude reaches
// the same function as a connector. A copy is kept on the phone (localStorage), and changes made while offline wait
// in a queue.
//
// A Checklist widget whose first item is "@claude" shows this list instead of its own items. The second item is the
// function's address (with its secret), needed once: the phone remembers it. It is never in this repository.
import { PREVIEW, h, haptic, icon } from './main.js';
import { W } from './registry.js';

const LOCAL = 'mlTasks';
const OLD_LOCAL = 'claudeTasks'; // the list from when the phone owned it; its tasks move over once
const POLL_MS = 20_000;

let S = load();
const views = new Set();

function load() {
  try {
    const s = JSON.parse(localStorage.getItem(LOCAL) || 'null');
    if (s && Array.isArray(s.items)) return { url: s.url || '', items: s.items, queue: Array.isArray(s.queue) ? s.queue : [], moved: !!s.moved, ok: true };
  } catch (_) {}
  return { url: '', items: [], queue: [], moved: false, ok: true };
}

function save() {
  localStorage.setItem(LOCAL, JSON.stringify({ url: S.url, items: S.items, queue: S.queue.slice(-200), moved: S.moved }));
  for (const v of views) v();
}

/** The address as the user pasted it: the connector's (…/mcp) is fine too. Empty when it is not one of ours. */
function address(v) {
  const m = /^https:\/\/[a-z0-9.-]+\/functions\/v1\/me-lembra-ai\/[A-Za-z0-9_-]{24,}/.exec(String(v || '').trim());
  return m ? m[0] : '';
}

/** A change of the phone's own, on the copy here; the function gets the same one from the queue. */
function applyLocal(op) {
  const t = S.items.find((x) => x.id === op.task);
  if (!t) return;
  if (op.op === 'done' || op.op === 'undo') {
    t.done = op.op === 'done';
    t.doneAt = t.done ? Date.now() : undefined;
  }
}

async function request(path, body) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 12_000);
  try {
    // text/plain keeps this a "simple" request: no preflight round trip before each change
    const r = await fetch(S.url + path, body
      ? { method: 'POST', headers: { 'Content-Type': 'text/plain' }, body: JSON.stringify(body), signal: ctl.signal, cache: 'no-store' }
      : { signal: ctl.signal, cache: 'no-store' });
    if (!r.ok) throw new Error('http ' + r.status);
    const j = await r.json();
    if (!Array.isArray(j.items)) throw new Error('bad answer');
    return j.items;
  } finally { clearTimeout(timer); }
}

function moveOldList() {
  if (S.moved) return;
  S.moved = true;
  try {
    const old = JSON.parse(localStorage.getItem(OLD_LOCAL) || 'null');
    for (const t of Array.isArray(old?.items) ? old.items : []) {
      if (!t || !t.text || t.done) continue; // done tasks were about to go anyway
      S.queue.push({ op: 'add', task: String(t.id || ''), text: String(t.text), at: t.at });
    }
  } catch (_) {}
}

let busy = false, again = false;
async function sync() {
  if (PREVIEW || !S.url) return;
  if (busy) { again = true; return; }
  busy = true;
  try {
    moveOldList();
    const sent = S.queue.length;
    const items = await (sent ? request('/ops', { ops: S.queue.slice(0, 100) }) : request('/tasks'));
    S.queue.splice(0, Math.min(sent, 100));
    S.items = items;
    for (const op of S.queue) applyLocal(op); // taps made while the request was on its way
    S.ok = true;
  } catch (_) {
    S.ok = false; // the copy here stays on screen; the queue is sent the next time
  } finally {
    busy = false;
    save();
    if (again) { again = false; sync(); }
  }
}

setInterval(() => { if (document.visibilityState !== 'hidden') sync(); }, POLL_MS);
document.addEventListener('visibilitychange', () => { if (document.visibilityState !== 'hidden') sync(); });
window.addEventListener('online', sync);
setTimeout(sync, 2_000);

// ---- the widget: a Checklist whose first item is "@claude"
const plain = W.checklist;
W.checklist = {
  ...plain,
  create(box, ctx) {
    const items = (Array.isArray(ctx.o.items) ? ctx.o.items : String(ctx.o.items || '').split('\n')).map((x) => String(x).trim()).filter(Boolean);
    if (items[0] !== '@claude' || items.length > 2) return plain.create(box, ctx);
    const given = address(items[1]);
    if (given && given !== S.url) { S.url = given; save(); sync(); }
    box.classList.add('w-checklist', 'tk');
    const head = h('span', 'w-sub');
    const list = h('div', 'cl-list');
    box.replaceChildren(h('div', 'w-title', ctx.o.title || 'Tarefas', head), list);
    const render = () => {
      const open = S.items.filter((t) => !t.done);
      const done = S.items.filter((t) => t.done).sort((a, b) => (b.doneAt || 0) - (a.doneAt || 0));
      head.textContent = (open.length ? String(open.length) : '') + (S.ok ? '' : ' · offline');
      box.classList.toggle('all', !open.length && done.length > 0);
      if (!S.url) { list.replaceChildren(h('div', 'empty', 'Cole o endereço do "me lembra aí" na 2ª linha dos itens')); return; }
      if (!S.items.length) { list.replaceChildren(h('div', 'empty', 'Peça ao Claude: "me lembra aí de…"')); return; }
      list.replaceChildren(...[...open, ...done].map((t) => {
        const row = h('button', 'cl-i' + (t.done ? ' done' : ''), h('span', 'cl-box', t.done ? icon('check') : ''), h('span', 'cl-t', t.text));
        row.type = 'button';
        row.addEventListener('click', () => {
          haptic();
          const op = { op: t.done ? 'undo' : 'done', task: t.id };
          applyLocal(op);
          S.queue.push(op);
          save();
          sync();
        });
        return row;
      }));
    };
    views.add(render);
    render();
    return { update() {}, destroy() { views.delete(render); } };
  },
};
