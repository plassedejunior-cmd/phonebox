// Personal build: "me lembra aí", the user's task list, kept in Supabase.
//
// One function is the only thing that touches the table. It answers two kinds of callers, both under a secret path
// segment (ML_TOKEN):
//   /<token>/mcp     (or just /<token>) an MCP server (Streamable HTTP, stateless) for Claude: a custom connector in the Claude account
//   /<token>/tasks   GET: the list, for the phone's widget and the scripts
//   /<token>/ops     POST {ops:[...]}: changes from the phone's widget and the scripts; answers with the list
//
// Task texts are encrypted (AES-256-GCM, key in ML_KEY) before they reach the table, so the table alone says nothing.
// This file has no Deno or database code, so it also runs under Node for the tests; index.ts wires it up.

export type Row = { id: string; body: string; done: boolean; done_at: number | null; created_at: number };
export type Task = { id: string; text: string; done: boolean; doneAt?: number; at: number };
export type Op = { op: string; task?: string; text?: string; at?: number };

export interface Store {
  all(): Promise<Row[]>;
  insert(rows: Row[]): Promise<void>; // an id that exists already is left alone
  setDone(ids: string[], done: boolean, at: number): Promise<void>;
  setBody(id: string, body: string): Promise<void>;
  remove(ids: string[]): Promise<void>;
  removeDone(before: number | null): Promise<void>; // done before that moment; null: every done task
}

export type Env = { token: string; key: string; store: Store; now?: () => number };

const NAME = 'me-lembra-ai';
const MAX_TEXT = 300;
const MAX_OPEN = 200;
const MAX_OPS = 100;
const DONE_KEEP_MS = 24 * 3600_000; // a done task stays (struck through) for a day, then goes
const PROTOCOLS = ['2025-06-18', '2025-03-26', '2024-11-05'];

const enc = new TextEncoder();
const dec = new TextDecoder();
const clean = (v: unknown, n = MAX_TEXT) => String(v ?? '').replace(/\s+/g, ' ').trim().slice(0, n);
const validId = (v: unknown): v is string => typeof v === 'string' && /^[A-Za-z0-9_-]{1,40}$/.test(v);
const newId = () => 't' + [...crypto.getRandomValues(new Uint8Array(4))].map((b) => b.toString(16).padStart(2, '0')).join('');

const b64 = (u: Uint8Array) => btoa(String.fromCharCode(...u));
const unb64 = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

const keys = new Map<string, Promise<CryptoKey>>();
function aesKey(raw: string) {
  let k = keys.get(raw);
  if (!k) {
    const bytes = unb64(raw);
    if (bytes.length !== 32) throw new Error('ML_KEY must be 32 bytes, base64');
    k = crypto.subtle.importKey('raw', bytes, 'AES-GCM', false, ['encrypt', 'decrypt']);
    keys.set(raw, k);
  }
  return k;
}

// the task id is bound in (additional data), so a body moved to another row does not decrypt
async function seal(key: string, id: string, text: string) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: enc.encode(id) }, await aesKey(key), enc.encode(text)));
  const out = new Uint8Array(12 + ct.length);
  out.set(iv);
  out.set(ct, 12);
  return b64(out);
}

async function open(key: string, id: string, body: string) {
  const raw = unb64(body);
  const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.slice(0, 12), additionalData: enc.encode(id) }, await aesKey(key), raw.slice(12));
  return dec.decode(pt);
}

function same(a: string, b: string) {
  const x = enc.encode(a), y = enc.encode(b);
  let d = x.length ^ y.length;
  for (let i = 0; i < x.length; i++) d |= x[i] ^ y[i % (y.length || 1)];
  return d === 0;
}

/** The list: open tasks oldest first, then the done ones, latest first. */
export async function list(env: Env): Promise<Task[]> {
  const now = (env.now || Date.now)();
  await env.store.removeDone(now - DONE_KEEP_MS);
  const out: Task[] = [];
  for (const r of await env.store.all()) {
    let text: string;
    try { text = await open(env.key, r.id, r.body); } catch (_) { continue; } // not ours (another key): not shown
    out.push({ id: r.id, text, done: r.done, doneAt: r.done ? r.done_at ?? undefined : undefined, at: r.created_at });
  }
  const open_ = out.filter((t) => !t.done).sort((a, b) => a.at - b.at);
  const done = out.filter((t) => t.done).sort((a, b) => (b.doneAt || 0) - (a.doneAt || 0));
  return [...open_, ...done];
}

/** Applies changes in order. Unknown ids and empty texts are skipped, so a repeated request does no harm. */
export async function applyOps(env: Env, ops: Op[]): Promise<void> {
  const now = (env.now || Date.now)();
  let openCount = -1;
  for (const op of ops.slice(0, MAX_OPS)) {
    if (!op || typeof op !== 'object') continue;
    const id = op.task;
    switch (op.op) {
      case 'add': {
        const text = clean(op.text);
        if (!text) break;
        if (openCount < 0) openCount = (await env.store.all()).filter((r) => !r.done).length;
        if (openCount >= MAX_OPEN) break;
        const tid = validId(id) ? id : newId();
        const at = typeof op.at === 'number' && op.at > 0 && op.at <= now ? Math.floor(op.at) : now;
        await env.store.insert([{ id: tid, body: await seal(env.key, tid, text), done: false, done_at: null, created_at: at }]);
        openCount++;
        break;
      }
      case 'done': case 'undo':
        if (validId(id)) await env.store.setDone([id], op.op === 'done', now);
        break;
      case 'edit': {
        const text = clean(op.text);
        if (validId(id) && text) await env.store.setBody(id, await seal(env.key, id, text));
        break;
      }
      case 'remove':
        if (validId(id)) await env.store.remove([id]);
        break;
      case 'clear-done':
        await env.store.removeDone(null);
        break;
    }
  }
}

// ---- MCP

const idList = { type: 'array', items: { type: 'string' }, minItems: 1, maxItems: 50, description: 'Task ids, as list_tasks gives them' };
const TOOLS = [
  {
    name: 'list_tasks',
    title: 'Ver tarefas',
    description: "The user's personal to-do list (the one shown on their desk phone). Returns every task with its id; done tasks stay for a day. Call it before changing a task, to get its id.",
    inputSchema: { type: 'object', properties: {} },
    annotations: { readOnlyHint: true },
  },
  {
    name: 'add_tasks',
    title: 'Adicionar tarefas',
    description: "Adds tasks to the user's to-do list (\"Me lembra aí\"), shown on their desk phone. This is what the user means by \"me lembra aí de X\", \"me lembra de X\", \"anota X\", \"põe X na lista\": use this tool for those, not a scheduled message or reminder, unless they name a time to be pinged. One task per item; short, imperative, in the user's own words and language.",
    inputSchema: { type: 'object', properties: { texts: { type: 'array', items: { type: 'string', maxLength: MAX_TEXT }, minItems: 1, maxItems: 20 } }, required: ['texts'] },
    annotations: { readOnlyHint: false, destructiveHint: false },
  },
  {
    name: 'set_done',
    title: 'Marcar tarefas',
    description: 'Marks tasks as done (done: true, the default) or not done (done: false).',
    inputSchema: { type: 'object', properties: { ids: idList, done: { type: 'boolean', default: true } }, required: ['ids'] },
    annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: true },
  },
  {
    name: 'edit_task',
    title: 'Editar tarefa',
    description: "Replaces a task's text.",
    inputSchema: { type: 'object', properties: { id: { type: 'string' }, text: { type: 'string', maxLength: MAX_TEXT } }, required: ['id', 'text'] },
    annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: true },
  },
  {
    name: 'remove_tasks',
    title: 'Apagar tarefas',
    description: 'Deletes tasks for good. For a task the user finished, use set_done instead.',
    inputSchema: { type: 'object', properties: { ids: idList }, required: ['ids'] },
    annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: true },
  },
  {
    name: 'clear_done',
    title: 'Limpar feitas',
    description: 'Deletes every task that is marked done.',
    inputSchema: { type: 'object', properties: {} },
    annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: true },
  },
];

const strings = (v: unknown) => (Array.isArray(v) ? v.filter((x) => typeof x === 'string') as string[] : []);

async function callTool(env: Env, name: string, a: Record<string, unknown>) {
  const before = name === 'list_tasks' ? [] : await list(env);
  const known = (ids: string[]) => {
    const missing = ids.filter((id) => !before.some((t) => t.id === id));
    if (missing.length) throw new Error(`No task with id ${missing.join(', ')}. Call list_tasks for the ids.`);
    return ids;
  };
  switch (name) {
    case 'list_tasks': break;
    case 'add_tasks': {
      const texts = strings(a.texts).map((t) => clean(t)).filter(Boolean);
      if (!texts.length) throw new Error('texts is empty');
      if (before.filter((t) => !t.done).length + texts.length > MAX_OPEN) throw new Error(`The list is full (${MAX_OPEN} open tasks).`);
      await applyOps(env, texts.map((text) => ({ op: 'add', text })));
      break;
    }
    case 'set_done':
      await applyOps(env, known(strings(a.ids)).map((task) => ({ op: a.done === false ? 'undo' : 'done', task })));
      break;
    case 'edit_task': {
      const text = clean(a.text);
      if (!text) throw new Error('text is empty');
      await applyOps(env, known([String(a.id)]).map((task) => ({ op: 'edit', task, text })));
      break;
    }
    case 'remove_tasks':
      await applyOps(env, known(strings(a.ids)).map((task) => ({ op: 'remove', task })));
      break;
    case 'clear_done':
      await applyOps(env, [{ op: 'clear-done' }]);
      break;
    default: throw new Error(`Unknown tool ${name}`);
  }
  const items = await list(env);
  const lines = items.map((t) => `${t.id}  [${t.done ? 'x' : ' '}] ${t.text}`);
  return (lines.length ? lines.join('\n') : '(the list is empty)') + `\n\n${items.filter((t) => !t.done).length} open, ${items.filter((t) => t.done).length} done`;
}

async function rpc(env: Env, m: any): Promise<unknown | null> {
  const ok = (result: unknown) => ({ jsonrpc: '2.0', id: m.id, result });
  const fail = (code: number, message: string) => ({ jsonrpc: '2.0', id: m?.id ?? null, error: { code, message } });
  if (!m || m.jsonrpc !== '2.0' || typeof m.method !== 'string') return fail(-32600, 'Invalid request');
  if (m.id === undefined || m.id === null) return null; // a notification: nothing to answer
  switch (m.method) {
    case 'initialize': {
      const asked = m.params?.protocolVersion;
      return ok({
        protocolVersion: PROTOCOLS.includes(asked) ? asked : PROTOCOLS[0],
        capabilities: { tools: {} },
        serverInfo: { name: NAME, title: 'Me lembra aí', version: '1.1.0' },
        instructions: "\"Me lembra aí\" is the user's personal to-do list, shown on their desk phone. When they say \"me lembra aí de X\", \"me lembra de X\" or \"anota X\", add X here with add_tasks: they mean this list, not a scheduled message or reminder (use those only when they name a time to be pinged). List before changing a task, to get its id.",
      });
    }
    case 'ping': return ok({});
    case 'tools/list': return ok({ tools: TOOLS });
    case 'tools/call':
      try {
        const text = await callTool(env, String(m.params?.name), m.params?.arguments && typeof m.params.arguments === 'object' ? m.params.arguments : {});
        return ok({ content: [{ type: 'text', text }] });
      } catch (e) {
        return ok({ content: [{ type: 'text', text: e instanceof Error ? e.message : String(e) }], isError: true });
      }
    default: return fail(-32601, `Method not found: ${m.method}`);
  }
}

// ---- HTTP

const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Access-Control-Allow-Headers': 'content-type', 'Access-Control-Max-Age': '86400' };
const json = (v: unknown, status = 200) => new Response(JSON.stringify(v), { status, headers: { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...CORS } });
const NOT_FOUND = () => new Response('Not found', { status: 404, headers: CORS });

async function body(req: Request) {
  const text = await req.text();
  if (text.length > 100_000) throw new Error('too large');
  return JSON.parse(text);
}

export async function handle(req: Request, env: Env): Promise<Response> {
  const segs = new URL(req.url).pathname.split('/').filter(Boolean);
  const [token, path, ...more] = segs.slice(segs.lastIndexOf(NAME) + 1);
  const what = path ?? 'mcp'; // the bare address works as the connector's too
  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: CORS });
  // without the token every address looks the same: nothing here
  if (!env.token || env.token.length < 24 || !token || !same(token, env.token) || more.length) return NOT_FOUND();

  if (what === 'tasks' && req.method === 'GET') return json({ items: await list(env) });

  if (what === 'ops' && req.method === 'POST') {
    let b: any;
    try { b = await body(req); } catch (_) { return json({ error: 'bad request' }, 400); }
    await applyOps(env, Array.isArray(b?.ops) ? b.ops : []);
    return json({ items: await list(env) });
  }

  if (what === 'mcp') {
    if (req.method !== 'POST') return new Response('Method not allowed', { status: 405, headers: { Allow: 'POST', ...CORS } });
    let b: any;
    try { b = await body(req); } catch (_) { return json({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }, 400); }
    if (Array.isArray(b)) {
      const out = [];
      for (const m of b.slice(0, 20)) { const r = await rpc(env, m); if (r) out.push(r); }
      return out.length ? json(out) : new Response(null, { status: 202, headers: CORS });
    }
    const r = await rpc(env, b);
    return r ? json(r) : new Response(null, { status: 202, headers: CORS });
  }
  return NOT_FOUND();
}
