# Lista de tarefas do Claude no celular

A lista mora **no celular**. O Claude, em qualquer computador pareado, deixa pedidos no agente do PhoneBox daquele
computador, e o celular aplica esses pedidos e publica a lista de volta.

```
Claude (Windows) ─┐                         ┌─ claude-tasks-inbox  (pedidos: add, done, edit…)
                  ├─ tasks.py → agente local ┤
Claude (Mac) ─────┘                         └─ claude-tasks        (a lista, publicada pelo celular)
                                   ▲
                    celular: aplica os pedidos a cada 15 s e guarda a lista
```

- Conectado a um computador, o celular aplica os pedidos de lá em até 15 s.
- Os pedidos feitos no outro computador esperam no agente de lá e entram quando o celular se conecta a ele.
- Tocar numa tarefa no celular marca ou desmarca. A tarefa feita fica riscada por um dia e depois some.

## No celular

No editor de layout, adicione um widget **Checklist** e deixe em *Itens* só a linha:

```
@claude
```

O título do widget fica como você quiser (o padrão é "Tarefas").

## Comandos (para o Claude)

```sh
python personal/tasks/tasks.py list            # a lista, numerada
python personal/tasks/tasks.py add "Texto" ...  # uma ou mais tarefas
python personal/tasks/tasks.py done 2          # marcar (número do list, ou o id)
python personal/tasks/tasks.py undo 2
python personal/tasks/tasks.py edit 2 "Novo texto"
python personal/tasks/tasks.py rm 2
python personal/tasks/tasks.py clear-done
```

Só biblioteca padrão. No Mac use `python3`. O agente é `http://127.0.0.1:8765`; outro endereço vai em
`PHONEBOX_AGENT`.
