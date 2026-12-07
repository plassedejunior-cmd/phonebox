// Personal build: a task list that lives on the phone and that Claude (on any paired computer) edits.
//
// The phone owns the list (localStorage). Claude never writes it directly: personal/tasks/tasks.py leaves operations in
// the pushed value "claude-tasks-inbox" of the agent on its own computer. While the panel is connected to that agent it
// applies the operations it has not applied yet, and publishes the whole list as "claude-tasks", so Claude can read it
// back. With several computers, each one's inbox waits on its agent until the phone connects there.
//
// A Checklist widget whose items are the single line "@claude" shows this list instead of its own items.
import { PREVIEW, api, h, haptic, icon, online } from './main.js';
import { W } from './registry.js';

const LOCAL = 'claudeTasks';
const INBOX = 'claude-tasks-inbox';
const STATE = 'claude-tasks';
const MAX_ITEMS = 200;
const DONE_KEEP_MS = 24 * 3600_000; // a done task stays (struck through) for a day, then goes

let S = load();
const views = new Set();

function load() {
  try {
    const s = JSON.parse(localStorage.getItem(LOCAL) || 'null');
    if (s && Array.isArray(s.items)) return { rev: s.rev || 0, items: s.items, applied: s.applied || [] };
  } catch (_) {}
  return { rev: 0, items: [], applied: [] };
}

const clean = (v, n = 300) => String(v ?? '').replace(/\s+/g, ' ').trim().slice(0, n);
const newId = () => 't' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

function save() {
  S.rev = Date.now();
  // done tasks older than a day go; the list never grows past MAX_ITEMS
  S.items = S.items.filter((t) => !t.done || Date.now() - (t.doneAt || 0) < DONE_KEEP_MS).slice(-MAX_ITEMS);
  S.applied = S.applied.slice(-300);
  localStorage.setItem(LOCAL, JSON.stringify(S));
  for (const v of views) v();
}

/** One operation from Claude. True when the list changed. */
function apply(op) {
  const find = () => S.items.find((t) => t.id === op.task);
  const now = Date.now();
  switch (op.op) {
    case 'add': {
      const text = clean(op.text);
      if (!text || S.items.some((t) => t.id === op.task)) return false;
      S.items.push({ id: clean(op.task, 40) || newId(), text, done: false, at: op.at || now, by: clean(op.by, 40) });
      return true;
    }
    case 'done': case 'undo': {
      const t = find();
      if (!t || t.done === (op.op === 'done')) return false;
      t.done = op.op === 'done';
      t.doneAt = t.done ? now : undefined;
      return true;
    }
    case 'edit': {
      const t = find(), text = clean(op.text);
      if (!t || !text || t.text === text) return false;
      t.text = text;
      return true;
    }
    case 'remove': {
      const n = S.items.length;
      S.items = S.items.filter((t) => t.id !== op.task);
      return S.items.length !== n;
    }
    case 'clear-done': {
      const n = S.items.length;
      S.items = S.items.filter((t) => !t.done);
      return S.items.length !== n;
    }
    default: return false;
  }
}

const pushed = (r) => {
  const d = r?.data;
  if (typeof d === 'string') { try { return JSON.parse(d); } catch (_) { return null; } }
  return d;
};

async function publish() {
  // the app's proxy does not pass a request body on, so the list goes in ?value= (the agent keeps it as text)
  const value = JSON.stringify({ rev: S.rev, at: Date.now(), items: S.items, applied: S.applied.slice(-100) });
  try { await api(`/push/${STATE}?value=${encodeURIComponent(value)}`, 'POST', 5000); return true; } catch (_) { return false; }
}

let busy = false;
async function sync() {
  if (busy || PREVIEW || online === false) return;
  busy = true;
  try {
    let changed = false;
    const inbox = pushed(await api(`/push/${INBOX}`).catch(() => null));
    for (const op of Array.isArray(inbox?.ops) ? inbox.ops : []) {
      if (!op || typeof op.id !== 'string' || S.applied.includes(op.id)) continue;
      S.applied.push(op.id);
      apply(op);
      changed = true; // also when nothing in the list moved: the op is applied, and Claude must see that
    }
    if (changed) save();
    const there = pushed(await api(`/push/${STATE}`).catch(() => null));
    if (changed || there?.rev !== S.rev) await publish();
  } finally { busy = false; }
}

setInterval(sync, 15_000);
setTimeout(sync, 3_000);

// ---- the widget: a Checklist whose items are just "@claude"
const plain = W.checklist;
W.checklist = {
  ...plain,
  create(box, ctx) {
    const items = Array.isArray(ctx.o.items) ? ctx.o.items : String(ctx.o.items || '').split('\n');
    if (!(items.length === 1 && String(items[0]).trim() === '@claude')) return plain.create(box, ctx);
    box.classList.add('w-checklist', 'tk');
    const head = h('span', 'w-sub');
    const list = h('div', 'cl-list');
    box.replaceChildren(h('div', 'w-title', ctx.o.title || 'Tarefas', head), list);
    const render = () => {
      const open = S.items.filter((t) => !t.done);
      const done = S.items.filter((t) => t.done).sort((a, b) => (b.doneAt || 0) - (a.doneAt || 0));
      head.textContent = open.length ? String(open.length) : '';
      box.classList.toggle('all', !open.length && done.length > 0);
      if (!S.items.length) { list.replaceChildren(h('div', 'empty', 'Peça ao Claude para adicionar tarefas')); return; }
      list.replaceChildren(...[...open, ...done].map((t) => {
        const row = h('button', 'cl-i' + (t.done ? ' done' : ''), h('span', 'cl-box', t.done ? icon('check') : ''), h('span', 'cl-t', t.text));
        row.type = 'button';
        row.addEventListener('click', () => {
          haptic();
          t.done = !t.done;
          t.doneAt = t.done ? Date.now() : undefined;
          save();
          publish();
        });
        return row;
      }));
    };
    views.add(render);
    render();
    return { update() {}, destroy() { views.delete(render); } };
  },
};
