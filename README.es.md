# Wake — enciende tu PC desde cualquier lugar y sigue trabajando

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [**Español**](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Українська](README.uk.md)

**Sitio web:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/es/index.html) — todos los plugins de Vobank para Claude Code en un solo lugar

Tu PC está apagado y no estás en casa. Pulsa **Encender PC** en el móvil, espera hasta que diga *activo*, conéctate con
Escritorio remoto (Remote Desktop), escribe tu contraseña de Windows — y Visual Studio ya está abierto con tu proyecto.

Parte de la familia de plugins de Claude Code [Vobank](https://github.com/Vobank). Funciona por sí solo; la
[app de autopilot para el móvil](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) también puede mostrar el botón.
Solo la biblioteca estándar de Python, sin cuentas ni nube nuestra.

## Cómo funciona

### ¿Sin dispositivo en casa? Usa Suspensión + check-in (funciona con cualquier router)
¿Sin dispositivo siempre encendido y sin Wake-on-LAN en tu router? Pon el PC en **Suspensión** (no Apagar) y activa el modo check-in:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Una tarea del Programador de tareas (por usuario) despierta el PC de la Suspensión cada N minutos (5-60, por defecto 10; «Reactivar el equipo para ejecutar
  esta tarea») y ejecuta `checkin run`. Lee un pequeño buzón en [ntfy.sh](https://ntfy.sh) (publicación/suscripción
  gratuita sobre HTTPS). Si tu móvil dejó allí la palabra de activación, el PC se mantiene despierto `--stay` horas (por defecto 3) y publica
  «PC is awake» en el mismo topic; si no, la comprobación termina en segundos y Windows vuelve a suspenderse.
- `enable` muestra el botón del móvil (un enlace y un código QR): ábrelo en el móvil, luego menú de Chrome, **Añadir a la pantalla
  de inicio**, ponle el nombre *Turn on PC*. Después, Remote Desktop sobre Tailscale como siempre.
- Sin cambios en la BIOS, sin cambios en el router, sin derechos de administrador, sin contraseña almacenada (la tarea solo se ejecuta mientras
  tienes la sesión iniciada, así que bloquea la pantalla en lugar de cerrar sesión).
- Contrapartidas: el PC se despierta **hasta N minutos** después de pulsar el botón. La Suspensión consume unos 2-5 W. Un **Apagado** completo
  no se puede despertar sin un dispositivo en casa: usa Suspensión. Requiere Suspensión (S3 o modern standby) y temporizadores de activación
  permitidos con corriente alterna (`doctor --checkin` lo comprueba). También requiere un **tiempo de espera de suspensión** («Suspender tras», no
  Nunca; se recomiendan 30 minutos: `powercfg /change standby-timeout-ac 30`), de lo contrario, tras despertar el PC se queda
  encendido hasta que lo pongas en suspensión. El modo check-in está pensado para la suspensión S3 clásica; en un PC con solo Modern Standby (S0ix) puede que
  la retención no detecte la suspensión (`doctor --checkin` avisa): ejecuta `checkin release` antes de ponerlo en suspensión.
- Una retención termina cuando se acaba el tiempo, cuando pones el PC en suspensión (el proceso que la mantiene lo detecta mediante el reloj de Windows que no cuenta la suspensión, no mediante un salto del reloj de pared, así que las correcciones de hora no importan; después revisa el buzón una vez más enseguida, de modo que una pulsación hecha durante esa suspensión
  se atiende al instante) o con `checkin release`. `checkin disable` también la libera. `enable` toma el contenido actual del buzón como
  referencia, así que las pulsaciones antiguas nunca activan nada. Una pulsación de más de 2 x `every` + 15 minutos (`wake_grace` en checkin.json; sobrevive a una comprobación
  perdida) se descarta, y su antigüedad se toma del reloj del servidor ntfy (HTTP `Date`), así que un reloj del PC erróneo no importa: si el PC tenía la sesión cerrada o se estaba reiniciando, pulsa de nuevo. Las pulsaciones hechas mientras el PC
  ya está despierto se ignoran cuando termina la retención, para que poner el PC en suspensión no se deshaga en la siguiente comprobación.
- Otros comandos: `checkin status` (topic enmascarado, tarea, última comprobación, última activación), `checkin test` (publica la palabra de activación
  y comprueba el buzón, releyéndolo hasta dos veces más si el servidor tarda), `checkin release` (termina una retención), `checkin disable [--forget]`, `checkin enable --rotate` (nuevo topic y nueva palabra).
- Privacidad y seguridad: **el topic es el secreto.** Quien lo tenga solo puede despertar el PC: iniciar sesión sigue requiriendo
  Tailscale y la contraseña de Windows. ntfy.sh ve el topic y que el PC lo consulta; usa `--server` con tu propio servidor ntfy
  para evitarlo. No pongas nunca nada más en el topic. Trata el enlace del botón del móvil como una contraseña; `--rotate`
  lo reemplaza. El topic y la palabra de activación están en `%LOCALAPPDATA%\vobank-wake\checkin.json` (tu propio archivo); el registro es
  `checkin.log`, junto a él.

### Con un dispositivo siempre encendido
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Un PC apagado solo se despierta con un *paquete mágico* enviado **dentro** de tu red doméstica. Así que lo envía algo en casa que está
  siempre encendido: **tu router** (muchos tienen un botón de Wake-on-LAN en su app) o un pequeño **relay** en un viejo móvil Android,
  una Raspberry Pi o un NAS.
- Remote Desktop funciona solo dentro de [Tailscale](https://tailscale.com), una red privada gratuita entre tus propios dispositivos.
  **Nunca** se abre a internet: la regla del firewall permite el puerto 3389 solo desde direcciones de Tailscale.
- Cuando inicias sesión, Visual Studio (o VS Code) se abre con tu proyecto.

## Instalación
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Alternativa independiente (elija una; no instale ambas): `claude plugin marketplace add Vobank/vobank-wake` y luego `claude plugin install wake@vobank-wake`.
Luego, en Claude Code: `/wake:setup` — te guía por cada paso y pregunta antes de cada cambio. Sin Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) con los comandos de abajo (Python 3.9+).

## Comandos
| Comando | Qué hace |
|---|---|
| `doctor` | Comprobación de solo lectura del PC: tarjeta de red por cable y su MAC, ajustes de activación, inicio rápido, Remote Desktop y NLA, firewall, Tailscale, la entrada de inicio de sesión; una solución de una línea para cada problema; pasos de la BIOS. `--json` para scripts. La comprobación del firewall necesita un aviso de administrador (si no, lo dice e imprime el comando); marca cada regla que deja entrar el puerto 3389 desde fuera de Tailscale. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Prepara el PC (aviso de administrador): activación por la tarjeta de red por cable, inicio rápido desactivado, Remote Desktop con NLA, una regla de firewall solo para Tailscale (ligada al adaptador de Tailscale, por lo que Tailscale debe estar instalado antes), se desactiva toda regla de Remote Desktop de serie que esté habilitada (TCP y UDP, cualquier perfil) (la regla solo para Tailscale las sustituye; `undo` las vuelve a activar), la entrada de inicio de sesión. Un ajuste que no se puede leer se deja como está. Guarda antes cada valor antiguo en el registro, donde solo los administradores pueden escribir (`HKLM\SOFTWARE\Vobank\vobank-wake`, valor `undo`); se detiene sin cambios si no se puede leer el firewall; `--dry-run` muestra los comandos exactos. Un `--project` relativo se toma de la carpeta donde lo ejecutas. Se niega a activar Remote Desktop mientras otra regla del firewall pueda dejar entrar el puerto 3389 desde fuera de Tailscale (imprime cada regla y el comando para desactivarla o limitarla; los demás pasos se ejecutan igualmente), y omite la entrada de inicio de sesión cuando la cuenta elevada no es la que inició el comando (imprime qué cuenta recibe la entrada; ejecuta `setup --project <folder> --logon-only` una vez sin derechos de administrador: solo escribe esa entrada y guarda su registro de deshacer en `HKCU\Software\Vobank\vobank-wake`; `undo --logon-only` la restaura). |
| `undo [--dry-run]` | Restaura lo que `setup` registró en `HKLM\SOFTWARE\Vobank\vobank-wake`. Un paso registrado que ya no coincide con este PC (por ejemplo, un adaptador renombrado) se omite con una advertencia, el resto se restaura y el código de salida es 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Envía un paquete mágico desde cualquier equipo de la red doméstica. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | En el dispositivo siempre encendido: escribe la configuración con un secreto nuevo e imprime el enlace de emparejamiento y el QR. |
| `relay serve` | Ejecuta el relay (se enlaza a la dirección de Tailscale; `--lan` solo si de verdad quieres la red doméstica). |
| `relay status` | Muestra de nuevo la configuración y el enlace de emparejamiento. |
| `relay rotate` | Móvil perdido: reemplaza solo el secreto e imprime el nuevo enlace de emparejamiento y QR. |

## Pasos únicos que haces tú mismo
1. **BIOS/UEFI:** activa *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*; desactiva *ErP* / *EuP* / *Deep Sleep*.
2. **Cable:** despertar por Wi-Fi rara vez funciona; usa la tarjeta de red por cable.
3. **Tailscale** en el PC y en tu móvil/portátil, con la misma cuenta (una llave de seguridad o 2FA es buena idea).
4. **Router o relay:** si la app de tu router tiene Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), añade la MAC que imprime `doctor`. Los routers de cable de los operadores normalmente no lo tienen: ejecuta el relay en un
   dispositivo siempre encendido (Android: Termux + `pkg install python`; Raspberry Pi: python3 viene preinstalado).
5. **App de Remote Desktop:** *Windows App* (Android, iOS, macOS) o `mstsc` en Windows, dirección = el nombre de Tailscale del PC.
   Remote Desktop requiere Windows Pro/Enterprise en el PC.

## Ejecutar el relay en un dispositivo siempre encendido
Instala primero Tailscale en ese dispositivo, inicia sesión con la misma cuenta y luego ejecuta una vez `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` y escanea el QR / abre el enlace en tu móvil. `relay serve` escucha solo en la
dirección de Tailscale del dispositivo (o en loopback); sin `--lan` se rechaza cualquier otra dirección de `--bind`. Si falta el comando
`tailscale` (Android), la dirección se encuentra preguntando al sistema qué dirección de origen usaría para
`100.100.100.100` de Tailscale; esa dirección de origen solo se acepta si una conexión TCP a `100.100.100.100:53` (el resolvedor propio de Tailscale, que solo responde dentro de tu tailnet) tiene éxito en 1 s, de modo que la dirección 100.64/10 de un operador móvil nunca se toma por Tailscale. En caso contrario, pasa `--bind <your Tailscale IPv4>`. Las direcciones IPv6 se rechazan (solo IPv4). Cada conexión debe entregar su petición en 10 s, y una dirección de cliente puede mantener como máximo 12 conexiones (32 en total).

**Móvil Android (Termux).** Instala la app *Tailscale* desde Google Play e inicia sesión (mantén su VPN activada), instala
*Termux* (y *Termux:Boot*) desde F-Droid y luego:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` evita que Android ponga Termux en suspensión (desactiva también la optimización de batería para Termux y
Tailscale). Para iniciarlo tras un reinicio, crea `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
El relay espera a Tailscale tras el arranque (`--wait-tailscale 120` reintenta la búsqueda de la dirección cada 5 s durante hasta 120 s); si aun así termina, el bucle lo inicia de nuevo tras 30 s. Después ejecuta `chmod +x ~/.termux/boot/vobank-wake`; abre Termux:Boot una vez para que Android lo permita.

**Raspberry Pi / cualquier Linux (servicio de usuario de systemd).** Tras `relay init`, crea `~/.config/systemd/user/vobank-wake.service`:
```
[Unit]
Description=vobank-wake relay
After=network-online.target tailscaled.service

[Service]
WorkingDirectory=%h/vobank-wake
ExecStart=/usr/bin/python3 -m vobank_wake relay serve --wait-tailscale 120
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```
luego `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` y, para que se ejecute sin iniciar sesión,
`sudo loginctl enable-linger $USER`. Registros: `journalctl --user -u vobank-wake`. Si Tailscale arranca después del relay
(el relay lo espera hasta 120 s y luego termina), `Restart=on-failure` lo inicia de nuevo.

**¿Perdiste el móvil?** Primero quítalo de tu tailnet (consola de administración de Tailscale, Machines, el móvil, Remove: https://login.tailscale.com/admin/machines). Luego ejecuta `python -m vobank_wake relay rotate` en el dispositivo del relay (reemplaza solo el secreto y conserva el puerto, el PC y lo demás): el emparejamiento antiguo deja de funcionar al instante (el relay en ejecución vuelve a leer su configuración en la siguiente petición, sin reiniciar); empareja el móvil nuevo con el QR nuevo. Si el móvil tenía la contraseña de Windows guardada en la app de Remote Desktop, cambia también esa contraseña.

Si una petición falla con *the relay has just started*, la página espera unos segundos y lo reintenta sola.

## Seguridad
- No se abre nada a internet: el relay escucha en su dirección de Tailscale; Remote Desktop solo desde Tailscale.
- El relay puede hacer dos cosas: enviar un paquete mágico e indicar si el PC está activo. Las peticiones van firmadas (el secreto
  nunca viaja), se rechazan las repeticiones, las activaciones tienen límite de frecuencia (6 cada 10 minutos) y se registran.
- Setup nunca toca contraseñas, cuentas ni BitLocker y nunca apaga el firewall; la comprobación del firewall marca las reglas que pueden dejar entrar Remote Desktop (entrantes, habilitadas, reglas Allow que pueden alcanzar TCP/UDP 3389, leídas del almacén de directivas activo), no todos los puertos abiertos; `undo` restaura cada valor que registró (un paso que tiene que omitir se nombra en su salida). Su registro vive en el registro de Windows bajo HKLM (solo administradores), y cada valor se comprueba contra una lista de permitidos antes de usarse.
- Límite: el comando elevado ejecuta Python y el plugin desde carpetas en las que puedes escribir, así que un proceso sin privilegios de administrador que pueda modificar esos archivos podría cambiar lo que se ejecuta con privilegios elevados; el registro en HKLM protege los datos de deshacer, no el código. Para una configuración más robusta, instala Python para todos los usuarios y el plugin en una carpeta donde solo escriban los administradores.
- Tu contraseña de Windows se escribe solo en la app de Remote Desktop; esta herramienta nunca la ve ni la guarda.

## Pruebas
`python -m unittest discover -s tests -q`

Licencia: MIT.
