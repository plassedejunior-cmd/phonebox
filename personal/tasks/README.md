# Me lembra aí: a lista de tarefas compartilhada com o Claude

A lista mora numa **função do Supabase** (`personal/me-lembra-ai`). Todo mundo fala com ela pela internet, então a
lista é a mesma em qualquer lugar, não importa a qual computador o celular está conectado.

```
Claude (app do celular, claude.ai, Chat) ── conector ─┐
Claude Code (Windows, Mac) ── tasks.py ───────────────┼── função me-lembra-ai ── tabela (textos criptografados)
celular: widget Checklist "@claude" ──────────────────┘
```

- O texto de cada tarefa é criptografado (AES-256-GCM) antes de ir para a tabela. A chave fica nos segredos da função.
- A função só responde a quem tem o segredo que vai no endereço. A tabela é fechada para a API pública do projeto.
- Tocar numa tarefa no celular marca ou desmarca. A tarefa feita fica riscada por um dia e depois some.
- O celular guarda uma cópia: sem internet ele mostra a última lista, e os toques esperam numa fila.

## O endereço (segredo)

O endereço da função é a senha da lista. Ele **nunca** entra neste repositório (o fork é público). Em cada computador
ele fica em `~/.phonebox-keys/me-lembra-ai.env`:

| Linha | Para quê |
|---|---|
| `ML_BASE_URL` | o script `tasks.py` e a 2ª linha do widget no celular |
| `ML_CONNECTOR_URL` | conector personalizado na conta do Claude (Configurações › Conectores) |
| `ML_TOKEN`, `ML_KEY` | os segredos da função no Supabase (`ML_KEY` é a chave de criptografia: sem ela a lista não abre) |

## No celular

No editor de layout, adicione um widget **Checklist** e deixe em *Itens* duas linhas:

```
@claude
<o valor de ML_BASE_URL>
```

A segunda linha só é necessária uma vez: o celular guarda o endereço. O título do widget fica como você quiser.

## Comandos (para o Claude Code)

```sh
python personal/tasks/tasks.py list            # a lista, numerada
python personal/tasks/tasks.py add "Texto" ...  # uma ou mais tarefas
python personal/tasks/tasks.py done 2          # marcar (número do list, ou o id)
python personal/tasks/tasks.py undo 2
python personal/tasks/tasks.py edit 2 "Novo texto"
python personal/tasks/tasks.py rm 2
python personal/tasks/tasks.py clear-done
```

Só biblioteca padrão. No Mac use `python3`. A skill `me-lembra-ai` (em `.claude/skills/`, fora do git) ensina o Claude
a usar isso.

## A função

O código está em `personal/me-lembra-ai/supabase/functions/me-lembra-ai/` (`core.ts` é a lógica, `index.ts` liga no
banco). Ela cria a própria tabela (`ml_tasks`) no primeiro uso. Para publicar de novo depois de mudar o código, com o
CLI do Supabase logado na conta do projeto:

```sh
cd personal/me-lembra-ai
supabase functions deploy me-lembra-ai --project-ref <ref do projeto> --no-verify-jwt --use-api
```

`--no-verify-jwt` é necessário: o controle de acesso é o segredo no endereço.
