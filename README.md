<p align="center"><img src="agent/PhoneBox.Agent/phonebox.ico" width="72" alt="Ícone do PhoneBox"></p>

<h1 align="center">PhoneBox · variação pessoal</h1>

<p align="center"><b>Este repositório é um fork do <a href="https://github.com/ersinkoc/phonebox">PhoneBox</a>, criado por
<a href="https://github.com/ersinkoc">Ersin KOÇ</a>.</b><br>
Não é o projeto oficial e não é mantido pelo autor original.</p>

> **Procurando o PhoneBox?** Use o original: [github.com/ersinkoc/phonebox](https://github.com/ersinkoc/phonebox).
> Lá estão os downloads, a demo, a documentação e o lugar certo para relatar problemas e pedir recursos.
> Nada deste fork é enviado de volta para o projeto original.

## O que é o PhoneBox

O PhoneBox transforma um celular Android antigo num painel de mesa para o computador: um app Android em tela cheia e
um pequeno agente no computador (Windows, Linux e macOS). Todo o projeto, o app, o agente, os widgets e o editor, é
trabalho do Ersin KOÇ e dos colaboradores dele. O README original está guardado em
[docs/README.upstream.md](docs/README.upstream.md), junto com a documentação dele em [docs/](docs/).

## O que esta variação muda

É o meu painel pessoal, montado em cima do PhoneBox. As mudanças ficam quase todas em pastas próprias, para que o
código original continue intacto e as atualizações do projeto original entrem sem conflito.

| Mudança | Onde |
|---|---|
| **Visual próprio**: uma camada de estilo carregada por último, que só sobrescreve (tokens `--sk-*`); o widget do Discord redesenhado, com botões grandes de Mute e Deafen | [`custom.css`](android/app/src/main/assets/www/custom.css) |
| **Agenda do próprio celular** no widget Agenda, e lembrete de reuniões | [`PhoneCalendar.kt`](android/app/src/main/java/net/oxog/phonebox/deskpanel/PhoneCalendar.kt), [`phone-calendar.js`](android/app/src/main/assets/www/phone-calendar.js) |
| **"Me lembra aí"**: uma lista de tarefas compartilhada com o Claude, numa função do Supabase, que aparece no painel | [`personal/tasks`](personal/tasks/), [`personal/me-lembra-ai`](personal/me-lembra-ai/), [`phone-tasks.js`](android/app/src/main/assets/www/phone-tasks.js) |
| **Ponte do Google Agenda** para uma agenda de trabalho sem link iCal | [`personal/gcal-bridge`](personal/gcal-bridge/) |
| **Layout sincronizado** entre os computadores que o celular usa | [`personal/layout-sync`](personal/layout-sync/) |
| **Página de jogo com o ExitLag**: ping até o nó, jitter, perda e FPS, com um gráfico de ping em escala de qualidade de conexão | [`personal/exitlag`](personal/exitlag/) |

Fora isso, o app e o agente são os do projeto original. Cada pasta em `personal/` tem o próprio README explicando o
que faz e como instalar.

## Para quem é

Para mim. Várias dessas partes dependem das minhas contas e dos meus computadores (Supabase, Google, ExitLag), então
servem mais como exemplo do que como algo pronto para instalar. Para usar o PhoneBox, instale o
[original](https://github.com/ersinkoc/phonebox/releases/latest).

## Branches

- `exitlag-modded`: a branch principal desta variação, e a padrão do repositório.
- `main`: cópia do `main` do projeto original, sem as mudanças daqui (pode estar atrás do original).

## Licença e créditos

O PhoneBox é distribuído sob a [licença MIT](LICENSE), © 2026 Ersin KOÇ. Este fork mantém a mesma licença e o mesmo
aviso de copyright. As mudanças desta variação também ficam sob MIT. As bibliotecas de terceiros estão listadas em
[THIRD-PARTY-NOTICES.txt](agent/PhoneBox.Agent/THIRD-PARTY-NOTICES.txt).
