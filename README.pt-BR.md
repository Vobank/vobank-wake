# Wake — ligue seu PC de qualquer lugar e continue trabalhando

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [**Português (Brasil)**](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Site:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/pt-BR/index.html) — todos os plugins Vobank para Claude Code em um só lugar

Seu PC está desligado e você não está em casa. Toque em **Ligar o PC** no celular, espere aparecer *ligado*,
conecte-se com a Área de Trabalho Remota, digite sua senha do Windows — e o Visual Studio já está aberto com o seu projeto.

Faz parte da família [Vobank](https://github.com/Vobank) de plugins para o Claude Code. Funciona sozinho; o
[app de celular do autopilot](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) também pode mostrar o botão.
Apenas a biblioteca padrão do Python, sem contas nem nuvem nossa.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## O que ele faz
- Liga o seu PC pelo celular com um botão; depois você se conecta com a Área de Trabalho Remota e o projeto abre.
- Funciona com um dispositivo sempre ligado em casa (o Wake-on-LAN do roteador ou um pequeno relay) ou com qualquer roteador via Suspensão + check-in.
- A Área de Trabalho Remota só é acessível pelo Tailscale; nada é aberto para a internet.
- `doctor` verifica o PC, `setup` o prepara e `undo` coloca tudo de volta.

## Requisitos
PC com Windows (Pro/Enterprise para a Área de Trabalho Remota), Tailscale no PC e no celular, Python 3.9+; sem contas nem nuvem nossa.

## Instalação
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Depois execute `/wake:setup` no Claude Code. Outras formas de instalar (plugin independente, sem o Claude Code): veja o [guia](docs/guide.md#install) (em inglês).

## Uso
| Comando | O que faz |
|---|---|
| `doctor` | Verificação somente leitura do PC, com uma correção para cada problema |
| `setup --project <folder>` | Prepara o PC (pergunta antes de cada mudança); `undo` reverte |
| `wake --mac <MAC>` | Envia um magic packet a partir da rede doméstica |
| `relay init` / `serve` | Configura e executa o relay em um dispositivo sempre ligado |
| `checkin enable` | Modo Suspensão + check-in para qualquer roteador |

## Documentação
- [Guia: tudo em detalhe](docs/guide.md) (em inglês)
- [Roteadores](docs/routers.md)
- [Arquitetura](docs/architecture.md)
- [Política de segurança](SECURITY.md)

Licença: MIT.
