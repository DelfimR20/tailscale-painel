# Tailscale Painel

Painel gráfico em **Python/Tkinter** para instalar, atualizar e controlar o **Tailscale** no **Zorin OS** e em outras distribuições baseadas no Ubuntu. É distribuído como um pacote `.deb`.

Ele faz no painel o que normalmente se faz pelo terminal: login com QR code, lista das máquinas da rede, exit node, SSH, atualização do Tailscale e liberação de apps `http://` no Chrome.

![Visão geral](docs/geral.png)

| Máquinas | Apps HTTP |
|---|---|
| ![Máquinas](docs/maquinas.png) | ![Apps HTTP](docs/apps.png) |
| **Configurações** | **Login com QR** |
| ![Configurações](docs/config.png) | ![Login](docs/login.png) |

---

## Recursos

- **Instalação automática do Tailscale** pelo repositório oficial, usando a base Ubuntu do sistema (`UBUNTU_CODENAME`).
- **Migração do Snap:** quando o Tailscale vem da loja Snap, que fica com a versão atrasada, o instalador troca para o pacote oficial e guarda o login atual para restaurá-lo.
- **Verificação de versão:** ao abrir, compara a versão instalada com a mais recente publicada. Se houver atualização, mostra o botão **⬆ Atualizar Tailscale**.
- **Login com QR code:** escaneie com o celular ou abra o link no navegador. A tela de login fecha sozinha quando a máquina conecta.
- **Visão geral:** máquina, IP Tailscale (clique para copiar), nome DNS, chave de conexão e contadores de dispositivos, exit node e conta.
- **Máquinas na rede:** lista com IP, sistema e status (online, ou a data em que foi vista pela última vez). Dois cliques copiam o IP.
- **Opções:** Tailscale SSH, Aceitar DNS, Aceitar rotas e seleção de **exit node**.
- **🔓 Liberar HTTP no Chrome:** cadastra endereços `http://` ou `https://` (IP com porta, ou nome `.ts.net`) como origens seguras no Chrome, Chromium, Brave ou Edge, para que câmera, GPS e microfone funcionem em apps internos. É o mesmo ajuste de `chrome://flags/#unsafely-treat-insecure-origin-as-secure`.
- **Interface com menu lateral:** Visão geral, Máquinas, Apps HTTP e Configurações, com botões e cartões arredondados, chaves liga/desliga e avisos flutuantes.
- **Máquinas:** busca, filtros (todas, online, offline), painel de detalhes (IPv4, IPv6, nome DNS, sistema, conta), medição de latência, abrir no navegador, SSH e menu de botão direito.
- **Modo demonstração:** `TSP_DEMO=1 tailscale-painel` abre o painel com dados de exemplo.

## Requisitos

- Zorin OS 17 ou 18, Ubuntu 22.04 ou 24.04, ou outra distribuição derivada dessas
- Python 3 com Tkinter
- Conexão com a internet, para instalar ou atualizar o Tailscale

As dependências (`python3-tk`, `python3-qrcode`, `python3-pil`, `python3-pil.imagetk`, `pkexec`, `curl` e `psmisc`) são instaladas pelo próprio `apt`.

## Instalação

```bash
sudo apt install ./tailscale-painel_3.1.3_all.deb
```

Quando a instalação do pacote termina, o Tailscale é instalado ou atualizado em segundo plano. O andamento fica registrado em:

```bash
cat /var/log/tailscale-painel-install.log
```

Abra o painel pelo menu (**Tailscale Painel**) ou pelo terminal:

```bash
tailscale-painel
```

## Primeiro uso

Clique em **Entrar com QR code** e entre com a sua conta (Google, Microsoft, GitHub etc.). O QR aparece no próprio painel.

### Permissões (sem terminal, sem senha)

A única senha pedida é a do `sudo apt install`. Depois disso:

- O usuário que instalou o pacote vira *operator* do Tailscale e controla tudo sem `sudo`.
- O que ainda precisa de root (liberar o usuário, instalar ou atualizar o Tailscale) passa pelo auxiliar `/usr/share/tailscale-painel/helper`, chamado com `pkexec`.
- Uma regra do polkit libera esse auxiliar **sem senha** para administradores locais (grupos `sudo`, `admin` ou `wheel`). O auxiliar só aceita comandos fixos: `set-operator`, `install`, `start`, `login`, `cancel-login`, `up`, `down` e `logout`.

| Arquivo | Para que serve |
|---|---|
| `/usr/share/polkit-1/actions/br.com.cronisa.tailscale-painel.policy` | Define a ação do polkit |
| `/var/lib/polkit-1/localauthority/10-vendor.d/tailscale-painel.pkla` | Regra para o polkit antigo (Ubuntu 22.04 / Zorin 17) |
| `/usr/share/polkit-1/rules.d/50-tailscale-painel.rules` | Regra para o polkit novo (Ubuntu 24.04+ / Zorin 18) |

## Acessar apps de outras máquinas

### Por IP (http)

```
http://100.x.x.x:PORTA
```

No navegador, digite sempre com `http://` na frente.

### Por HTTPS com certificado válido (recomendado)

Na máquina onde o app roda:

```bash
sudo tailscale serve --bg PORTA
```

O app fica disponível em `https://maquina.seu-tailnet.ts.net`, só dentro da sua rede Tailscale. Com HTTPS válido, câmera e GPS funcionam em qualquer navegador e aparelho, sem precisar de flags.

### Liberar http:// no Chrome

1. Clique em **🔓 Liberar HTTP no Chrome**.
2. Escolha o navegador, o protocolo, a máquina ou nome `.ts.net` e a porta.
3. Clique em **+ Adicionar** e depois em **Salvar**. O navegador precisa estar fechado; se estiver aberto, o painel oferece fechar.

Antes de gravar, o painel salva uma cópia da configuração em `Local State.bak-painel`.

## Solução de problemas

| Problema | Solução |
|---|---|
| `Request dismissed` ou `checkprefs access denied` | Reinstale o pacote com `sudo apt install ./tailscale-painel_*.deb`. Seu usuário precisa estar no grupo `sudo`. |
| `Unit tailscaled.service not found` | O Tailscale veio pelo Snap ou não foi instalado. Reinstale o pacote, que faz a migração. |
| `Could not get lock /var/lib/apt/lists/lock` | Outro apt está rodando. O instalador espera até 10 minutos. |
| `apt update` falha com 404 em outro repositório | Um repositório de terceiros está quebrado. O instalador continua mesmo assim. Para corrigir, comente a linha em `/etc/apt/sources.list.d/`. |
| `requires mentioning all non-default flags` | Use `tailscale set` em vez de `tailscale up`. |
| `Conexão recusada` ao acessar outra máquina | O app não está rodando ou está escutando só em `127.0.0.1`, ou o firewall está bloqueando. Na máquina de destino: `sudo ss -tlnp` e `sudo ufw allow in on tailscale0`. |
| Uma VPN (ProtonVPN etc.) bloqueia o Tailscale | Desative o kill switch ou exclua a faixa `100.64.0.0/10` no split tunneling. |

Diagnóstico rápido:

```bash
tailscale status
tailscale ping 100.x.x.x
ip route get 100.x.x.x        # deve mostrar "dev tailscale0"
```

## Estrutura do pacote

```
tailscale-painel/
├── DEBIAN/
│   ├── control
│   └── postinst                         # instala/atualiza o Tailscale após o dpkg
└── usr/
    ├── bin/tailscale-painel             # lançador
    └── share/
        ├── applications/tailscale-painel.desktop
        └── tailscale-painel/
            ├── painel.py                # interface (Tkinter)
            ├── helper                   # auxiliar root (pkexec + polkit)
            └── instalar-tailscale.sh    # instalação, atualização e migração do Snap
```

## Gerar o .deb

```bash
./build.sh
```

## Remover

```bash
sudo apt remove tailscale-painel
```

O Tailscale continua instalado. Para removê-lo também: `sudo apt remove tailscale`.

## Versões

| Versão | Mudanças |
|---|---|
| 3.1.3 | Modo demonstração e prints com dados fictícios |
| 3.1.2 | Login roda como root pelo auxiliar (operator não pode fazer login no Tailscale 1.106) |
| 3.1.1 | Sair da conta funciona (via auxiliar se preciso) e confere o estado real |
| 3.1.0 | Ações privilegiadas pelo auxiliar com polkit: sem terminal e sem senha para administradores |
| 3.0.2 | Corrige "checkprefs access denied": login passa --operator |
| 3.0.1 | Login mostra o erro na tela e grava log em ~/.cache/tailscale-painel.log |
| 3.0.0 | Interface nova: menu lateral, páginas, detalhes da máquina, ping, SSH, busca e filtros |
| 2.5.3 | A instalação libera o usuário como operator: login e ações sem senha |
| 2.5.2 | Login: o terminal só pede a senha uma vez e o QR aparece no painel |
| 2.5.1 | Escolha entre `http://` e `https://` e suporte a nomes `.ts.net` na liberação do Chrome |
| 2.5.0 | Liberação de origens HTTP no Chrome, Chromium, Brave e Edge; login com `tailscale set --operator` |
| 2.4.0 | Login sem senha, depois `pkexec`, depois terminal com `sudo` |
| 2.3.x | Migração do Snap, repositório oficial, espera pelo apt, tolerância a repositórios quebrados |
| 2.2.x | Verificação de versão e botão de atualização |
| 2.0.0 | Nova interface com tema escuro; login com QR que volta sozinho para a tela principal |
| 1.0.0 | Primeira versão |

## Licença

MIT

---

Desenvolvido por **Delfim Rodrigues** · Capelinha, MG
