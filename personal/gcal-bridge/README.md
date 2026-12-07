# Ponte da agenda de trabalho

Traz uma agenda do Google que não tem "endereço secreto no formato iCal" (conta Google Workspace com o
compartilhamento externo bloqueado) para o widget **Agenda** do PhoneBox, sem mexer no app nem no agente.

O script faz login na sua conta com permissão **só de leitura dos eventos**, busca os próximos 14 dias a cada
10 minutos e serve um `.ics` em `http://127.0.0.1:8791/<código>.ics`. O endereço é acessível **só deste
computador**: o agente do PhoneBox lê o arquivo e manda os eventos ao celular pela conexão pareada. Nenhum link
público é criado.

Cada evento leva só título, horário e local. Descrição, convidados e links de reunião ficam de fora. Eventos
recusados e cancelados também.

Se o administrador do Workspace bloquear o app no login, **pare aí**: o bloqueio é decisão da empresa.

## 1. Criar a credencial no Google Cloud (uma vez, ~10 min)

Use a sua conta **pessoal** do Google em <https://console.cloud.google.com>.

1. **Projeto:** no seletor de projetos, no topo, clique em *Novo projeto*, dê um nome (ex.: `phonebox-agenda`) e crie.
2. **API:** em *APIs e serviços › Biblioteca*, procure **Google Calendar API** e clique em *Ativar*.
3. **Tela de consentimento** (*APIs e serviços › Tela de permissão OAuth*, ou *Google Auth Platform*):
   - Tipo de usuário: **Externo**.
   - Nome do app: `PhoneBox agenda`. E-mails de suporte e de contato: o seu pessoal.
   - Em **Público-alvo**, adicione o seu e-mail **de trabalho** como *usuário de teste*.
   - Em **Status de publicação**, clique em **Publicar app** (*Em produção*). Em modo de teste, o Google invalida o
     login a cada 7 dias. Em produção, sem verificação, ele só mostra um aviso na hora do login.
4. **Credencial:** em *Credenciais › Criar credenciais › ID do cliente OAuth*, escolha o tipo **App para computador**
   e clique em *Criar*. Depois, **Fazer download do JSON**.
5. **Arquivo:** salve o JSON como `client_secret.json` dentro da pasta `.phonebox-gcal` do seu usuário:
   - Windows: `C:\Users\<você>\.phonebox-gcal\client_secret.json`
   - Mac: `~/.phonebox-gcal/client_secret.json`

## 2. Fazer login com a conta de trabalho

```powershell
python personal\gcal-bridge\gcal_bridge.py login
```

O navegador abre o login do Google. Entre com a conta **de trabalho**.

- **"O Google não verificou este app":** clique em *Avançado* e depois em *Acessar PhoneBox agenda*. O app é seu.
- **"Acesso bloqueado" / "admin_policy_enforced":** o Workspace não permite. Fim da linha.

Depois confira:

```powershell
python personal\gcal-bridge\gcal_bridge.py check
```

## 3. Deixar rodando e ligar no PhoneBox

Windows (sobe a cada login, sem janela):

```powershell
.\personal\gcal-bridge\install-autostart.ps1
```

Mac:

```sh
sh personal/gcal-bridge/install-autostart-mac.sh
```

Os dois scripts mostram no final o endereço `http://127.0.0.1:8791/….ics`. Ele também sai com
`python gcal_bridge.py url`. No PhoneBox, em **Calendários**, adicione uma agenda chamada `Trabalho` com esse
endereço e salve.

Cada computador roda a sua própria ponte, com o seu login. O endereço é diferente em cada um, então no Mac
cadastre o do Mac.

## Ajustes

`~/.phonebox-gcal/settings.json`:

| Chave | Padrão | O que faz |
|---|---|---|
| `port` | `8791` | Porta local |
| `calendars` | `["primary"]` | IDs das agendas a ler. `primary` é a principal; outras aparecem como "ID da agenda" nas configurações dela no Google |
| `days` | `14` | Dias à frente (o PhoneBox mostra até 14) |
| `path` | aleatório | O código no endereço |

Depois de mudar, reinicie a ponte. No Windows, reinicie a tarefa "PhoneBox calendar bridge" no Agendador de
Tarefas ou faça logoff e login.

## Desfazer

- Windows: `.\personal\gcal-bridge\install-autostart.ps1 -Remove`
- Mac: `sh personal/gcal-bridge/install-autostart-mac.sh --remove`
- Revogar o acesso: <https://myaccount.google.com/permissions> na conta de trabalho, em *PhoneBox agenda* › *Remover acesso*.
- Apagar a pasta `~/.phonebox-gcal`.

Registro: `~/.phonebox-gcal/bridge.log`.
