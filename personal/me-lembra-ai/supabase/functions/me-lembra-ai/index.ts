// Personal build: the "me lembra aí" function on Supabase (see core.ts). Secrets: ML_TOKEN and ML_KEY.
// Deploy with --no-verify-jwt: the secret path segment is the access control.
import postgres from 'npm:postgres@3.4.5';
import { handle, type Row, type Store } from './core.ts';

const sql = postgres(Deno.env.get('SUPABASE_DB_URL')!, { prepare: false, max: 2, idle_timeout: 20 });

// The function makes its own table on first use, so nobody has to handle the database password. Row level security
// with no policy keeps the table out of the project's public API; this function connects as the owner.
let ready: Promise<unknown> | null = null;
const migrate = () => (ready ??= sql.unsafe(`
  create table if not exists public.ml_tasks (
    id text primary key,
    body text not null,
    done boolean not null default false,
    done_at bigint,
    created_at bigint not null
  );
  alter table public.ml_tasks enable row level security;
`).catch((e) => { ready = null; throw e; }));

const num = (v: unknown) => (v === null || v === undefined ? null : Number(v));

const store: Store = {
  async all() {
    const rows = await sql`select id, body, done, done_at, created_at from public.ml_tasks`;
    return rows.map((r) => ({ id: r.id, body: r.body, done: r.done, done_at: num(r.done_at), created_at: Number(r.created_at) }) as Row);
  },
  async insert(rows) {
    if (rows.length) await sql`insert into public.ml_tasks ${sql(rows, 'id', 'body', 'done', 'done_at', 'created_at')} on conflict (id) do nothing`;
  },
  async setDone(ids, done, at) {
    if (ids.length) await sql`update public.ml_tasks set done = ${done}, done_at = ${done ? at : null} where id in ${sql(ids)} and done <> ${done}`;
  },
  async setBody(id, body) {
    await sql`update public.ml_tasks set body = ${body} where id = ${id}`;
  },
  async remove(ids) {
    if (ids.length) await sql`delete from public.ml_tasks where id in ${sql(ids)}`;
  },
  async removeDone(before) {
    if (before === null) await sql`delete from public.ml_tasks where done`;
    else await sql`delete from public.ml_tasks where done and done_at < ${before}`;
  },
};

Deno.serve(async (req) => {
  try {
    await migrate();
    return await handle(req, { token: Deno.env.get('ML_TOKEN') || '', key: Deno.env.get('ML_KEY') || '', store });
  } catch (e) {
    console.error(e);
    return new Response('Server error', { status: 500 });
  }
});
