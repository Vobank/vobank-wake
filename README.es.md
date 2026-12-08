# Wake — enciende tu PC desde cualquier lugar y sigue trabajando

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [**Español**](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Português (Brasil)](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Sitio web:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/es/index.html) — todos los plugins de Vobank para Claude Code en un solo lugar

Tu PC está apagado y no estás en casa. Pulsa **Encender PC** en el móvil, espera a que ponga *activo*,
conéctate con Escritorio remoto, escribe tu contraseña de Windows — y Visual Studio ya está abierto con tu proyecto.

Forma parte de la familia [Vobank](https://github.com/Vobank) de plugins para Claude Code. Funciona por sí solo; la
[app móvil de autopilot](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) también puede mostrar el botón.
Solo biblioteca estándar de Python, sin cuentas ni nube nuestras.

<p align="center"><img src="docs/screenshots/phone-page.png" alt="The Wake phone page: the PC is off, one button turns it on" width="320"></p>

## Qué hace
- Enciende tu PC desde el móvil con un botón; luego te conectas con Escritorio remoto y se abre tu proyecto.
- Funciona con un dispositivo siempre encendido en casa (el Wake-on-LAN de tu router o un pequeño relé), o con cualquier router mediante Suspensión + check-in.
- Escritorio remoto solo es accesible a través de Tailscale; no se abre nada a internet.
- `doctor` comprueba el PC, `setup` lo prepara y `undo` lo deja todo como estaba.

## Requisitos
PC con Windows (Pro/Enterprise para Escritorio remoto), Tailscale en el PC y en el móvil, Python 3.9+; sin cuentas ni nube nuestras.

## Instalación
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Después ejecuta `/wake:setup` en Claude Code. Otras formas de instalar (plugin independiente, sin Claude Code): consulta la [guía](docs/guide.md#install) (en inglés).

## Uso
| Comando | Qué hace |
|---|---|
| `doctor` | Comprobación de solo lectura del PC, con una solución para cada problema |
| `setup --project <folder>` | Prepara el PC (pregunta antes de cada cambio); `undo` lo revierte |
| `wake --mac <MAC>` | Envía un paquete mágico desde la red doméstica |
| `relay init` / `serve` | Configura y ejecuta el relé en un dispositivo siempre encendido |
| `checkin enable` | Modo Suspensión + check-in para cualquier router |

## Documentación
- [Guía: todo en detalle](docs/guide.md) (en inglés)
- [Routers](docs/routers.md)
- [Arquitectura](docs/architecture.md)
- [Política de seguridad](SECURITY.md)

Licencia: MIT.
