# Wake — ligue seu PC de qualquer lugar e continue trabalhando

[English](README.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [**Português (Brasil)**](README.pt-BR.md) | [Українська](README.uk.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md)

**Site:** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/pt-BR/index.html) — todos os plugins Vobank para Claude Code em um só lugar

Seu PC está desligado e você não está em casa. Toque em **Ligar o PC** no celular, espere aparecer *online*, conecte-se com
o Remote Desktop, digite sua senha do Windows — e o Visual Studio já está aberto com o seu projeto.

Parte da família de plugins do Claude Code [Vobank](https://github.com/Vobank). Funciona sozinho; o
[app de autopilot para celular](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) também pode mostrar o botão.
Somente a biblioteca padrão do Python, sem contas nem nuvem nossa.

## Como funciona

### Sem dispositivo em casa? Use Suspensão + check-in (funciona com qualquer roteador)
Sem dispositivo sempre ligado e sem Wake-on-LAN no roteador? Coloque o PC em **Suspensão** (não em Desligar) e ative o modo check-in:
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Uma tarefa do Agendador de Tarefas (por usuário) desperta o PC da Suspensão a cada N minutos (5-60, padrão 10; "Reativar o computador para executar
  esta tarefa") e executa `checkin run`. Ela lê uma pequena caixa de correio no [ntfy.sh](https://ntfy.sh) (publicação/assinatura
  gratuita via HTTPS). Se o seu celular deixou lá a palavra de despertar, o PC permanece ligado por `--stay` horas (padrão 3) e publica
  "PC is awake" no mesmo topic; caso contrário, a verificação termina em segundos e o Windows volta a suspender.
- `enable` mostra o botão do celular (um link e um QR code): abra-o no celular, depois menu do Chrome, **Adicionar à tela
  inicial**, com o nome *Turn on PC*. Depois, Remote Desktop pelo Tailscale como de costume.
- Sem alteração na BIOS, sem alteração no roteador, sem direitos de administrador, sem senha armazenada (a tarefa só roda enquanto você está
  conectado, então bloqueie a tela em vez de sair da conta).
- Contrapartidas: o PC desperta **até N minutos** depois que você aperta o botão. A Suspensão consome cerca de 2-5 W. Um **Desligamento** completo
  não pode ser despertado sem um dispositivo em casa: use a Suspensão. É preciso ter Suspensão (S3 ou modern standby) e temporizadores de despertar
  permitidos na tomada (`doctor --checkin` verifica isso). Também é preciso um **tempo limite de suspensão** ("Suspender após", não
  Nunca; recomendam-se 30 minutos: `powercfg /change standby-timeout-ac 30`); caso contrário, depois de um despertar o PC continua
  ligado até você colocá-lo em suspensão. O modo check-in visa a suspensão S3 clássica; em um PC somente com Modern Standby (S0ix), a
  retenção pode não perceber a suspensão (`doctor --checkin` avisa): execute `checkin release` antes de colocá-lo em suspensão.
- Uma retenção termina quando o tempo acaba, quando você coloca o PC em suspensão (o processo que a mantém percebe isso pelo relógio do Windows que não conta a suspensão, não por um salto do relógio de parede, então correções de hora não importam; depois ele verifica a caixa de correio mais uma vez na hora, de modo que um toque feito durante essa suspensão
  é atendido de imediato) ou com `checkin release`. `checkin disable` também a libera. `enable` toma o conteúdo atual da caixa de correio como
  base, então toques antigos nunca disparam nada. Um toque mais antigo que 2 x `every` + 15 minutos (`wake_grace` em checkin.json; ele sobrevive a uma verificação
  perdida) é descartado, com a idade tomada do relógio do servidor ntfy (HTTP `Date`), então um relógio errado no PC não importa: se o PC estava desconectado ou reiniciando, toque de novo. Toques feitos enquanto o PC
  já está desperto são ignorados depois que a retenção termina, para que colocá-lo em suspensão não seja desfeito na próxima verificação.
- Outros comandos: `checkin status` (topic mascarado, tarefa, última verificação, último despertar), `checkin test` (publica a palavra de despertar
  e verifica a caixa, relendo até mais duas vezes se o servidor demorar), `checkin release` (encerra uma retenção), `checkin disable [--forget]`, `checkin enable --rotate` (novo topic e nova palavra).
- Privacidade e segurança: **o topic é o segredo.** Quem o tiver só pode despertar o PC: entrar ainda exige
  Tailscale e a senha do Windows. O ntfy.sh vê o topic e que o PC o consulta; use `--server` com o seu próprio servidor ntfy
  para evitar isso. Nunca coloque mais nada no topic. Trate o link do botão do celular como uma senha; `--rotate`
  o substitui. O topic e a palavra de despertar ficam em `%LOCALAPPDATA%\vobank-wake\checkin.json` (seu próprio arquivo); o log é
  `checkin.log`, ao lado.

### Com um dispositivo sempre ligado
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Um PC desligado só desperta com um *pacote mágico* enviado **dentro** da sua rede doméstica. Então algo em casa que fica
  sempre ligado o envia: **o seu roteador** (muitos têm um botão de Wake-on-LAN no app) ou um pequeno **relay** em um celular Android
  velho, um Raspberry Pi ou um NAS.
- O Remote Desktop funciona somente dentro do [Tailscale](https://tailscale.com), uma rede privada gratuita entre os seus próprios dispositivos.
  Ele **nunca** é aberto para a internet: a regra do firewall permite a porta 3389 somente a partir de endereços do Tailscale.
- Quando você entra, o Visual Studio (ou o VS Code) abre com o seu projeto.

## Instalação
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Alternativa independente (escolha uma; não instale as duas): `claude plugin marketplace add Vobank/vobank-wake` e depois `claude plugin install wake@vobank-wake`.
Depois, no Claude Code: `/wake:setup` — ele guia você por cada etapa e pergunta antes de cada alteração. Sem o Claude Code:
`launcher/vobank-wake` (Windows: `launcher\vobank-wake.cmd`) com os comandos abaixo (Python 3.9+).

## Comandos
| Comando | O que faz |
|---|---|
| `doctor` | Verificação somente leitura do PC: placa de rede cabeada e seu MAC, configurações de despertar, inicialização rápida, Remote Desktop e NLA, firewall, Tailscale, a entrada de logon; uma correção de uma linha para cada problema; etapas da BIOS. `--json` para scripts. A verificação do firewall precisa de um prompt de administrador (caso contrário, ele avisa e imprime o comando); ela sinaliza toda regra que deixa a porta 3389 entrar de fora do Tailscale. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Prepara o PC (prompt de administrador): despertar pela placa cabeada, inicialização rápida desativada, Remote Desktop com NLA, uma regra de firewall somente para o Tailscale (ligada ao adaptador do Tailscale, portanto o Tailscale precisa estar instalado antes), toda regra padrão de Remote Desktop habilitada (TCP e UDP, qualquer perfil) é desativada (a regra somente para o Tailscale as substitui; `undo` as reativa), a entrada de logon. Uma configuração que não pode ser lida é deixada como está. Salva antes cada valor antigo no registro, onde só administradores podem gravar (`HKLM\SOFTWARE\Vobank\vobank-wake`, valor `undo`); para sem alterações se o firewall não puder ser lido; `--dry-run` mostra os comandos exatos. Um `--project` relativo é tomado a partir da pasta em que você executa o comando. Ele se recusa a ativar o Remote Desktop enquanto outra regra de firewall puder deixar a porta 3389 entrar de fora do Tailscale (imprime cada regra e o comando para desativá-la ou limitá-la; as demais etapas continuam), e pula a entrada de logon quando a conta elevada não é a que iniciou o comando (imprime qual conta recebe a entrada; execute `setup --project <folder> --logon-only` uma vez sem direitos de administrador: ele grava somente essa entrada e guarda seu registro de desfazer em `HKCU\Software\Vobank\vobank-wake`; `undo --logon-only` a restaura). |
| `undo [--dry-run]` | Restaura o que o `setup` registrou em `HKLM\SOFTWARE\Vobank\vobank-wake`. Uma etapa registrada que não corresponde mais a este PC (por exemplo, um adaptador renomeado) é ignorada com um aviso, o resto é restaurado e o código de saída é 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Envia um pacote mágico de qualquer máquina da rede doméstica. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | No dispositivo sempre ligado: grava a configuração com um segredo novo e imprime o link de pareamento e o QR. |
| `relay serve` | Executa o relay (liga-se ao endereço do Tailscale; `--lan` somente se você realmente quiser a rede doméstica). |
| `relay status` | Mostra de novo a configuração e o link de pareamento. |
| `relay rotate` | Celular perdido: substitui somente o segredo e imprime o novo link de pareamento e QR. |

## Etapas únicas que você mesmo faz
1. **BIOS/UEFI:** ative *Wake on LAN* / *Power On By PCI-E* / *Resume by PME*; desative *ErP* / *EuP* / *Deep Sleep*.
2. **Cabo:** despertar por Wi-Fi raramente funciona; use a placa de rede cabeada.
3. **Tailscale** no PC e no seu celular/notebook, mesma conta (uma chave de segurança ou 2FA é uma boa ideia).
4. **Roteador ou relay:** se o app do seu roteador tem Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), adicione o MAC que o `doctor` imprime. Modems de operadoras de cabo geralmente não têm: execute o relay em um
   dispositivo sempre ligado (Android: Termux + `pkg install python`; Raspberry Pi: o python3 já vem instalado).
5. **App de Remote Desktop:** *Windows App* (Android, iOS, macOS) ou `mstsc` no Windows, endereço = o nome do PC no Tailscale.
   O Remote Desktop exige Windows Pro/Enterprise no PC.

## Executando o relay em um dispositivo sempre ligado
Instale primeiro o Tailscale nesse dispositivo, entre com a mesma conta, depois execute uma vez `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` e escaneie o QR / abra o link no celular. `relay serve` escuta somente no
endereço do Tailscale do dispositivo (ou no loopback); sem `--lan`, qualquer outro endereço `--bind` é recusado. Se o comando
`tailscale` estiver ausente (Android), o endereço é encontrado perguntando ao sistema qual endereço de origem ele usaria para o
`100.100.100.100` do Tailscale; esse endereço de origem só é aceito se uma conexão TCP a `100.100.100.100:53` (o resolvedor do próprio Tailscale, que só responde dentro da sua tailnet) for bem-sucedida em 1 s, de modo que o endereço 100.64/10 de uma operadora móvel nunca seja confundido com o Tailscale. Caso contrário, passe `--bind <your Tailscale IPv4>`. Endereços IPv6 são recusados (somente IPv4). Cada conexão deve entregar sua requisição em 10 s, e um endereço de cliente pode manter no máximo 12 conexões (32 no total).

**Celular Android (Termux).** Instale o app *Tailscale* pelo Google Play e entre (mantenha a VPN dele ligada), instale
o *Termux* (e o *Termux:Boot*) pelo F-Droid e então:
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` impede que o Android coloque o Termux para dormir (desative também a otimização de bateria do Termux e do
Tailscale). Para iniciá-lo após uma reinicialização, crie `~/.termux/boot/vobank-wake`:
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
O relay espera pelo Tailscale após a inicialização (`--wait-tailscale 120` repete a busca do endereço a cada 5 s por até 120 s); se ainda assim ele sair, o loop o inicia de novo após 30 s. Depois execute `chmod +x ~/.termux/boot/vobank-wake`; abra o Termux:Boot uma vez para que o Android o permita.

**Raspberry Pi / qualquer Linux (serviço de usuário do systemd).** Depois do `relay init`, crie `~/.config/systemd/user/vobank-wake.service`:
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
depois `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` e, para que rode sem login,
`sudo loginctl enable-linger $USER`. Logs: `journalctl --user -u vobank-wake`. Se o Tailscale subir depois do relay
(o relay espera por ele até 120 s e depois sai), `Restart=on-failure` o inicia de novo.

**Perdeu o celular?** Primeiro remova-o da sua tailnet (console de administração do Tailscale, Machines, o celular, Remove: https://login.tailscale.com/admin/machines). Depois execute `python -m vobank_wake relay rotate` no dispositivo do relay (ele substitui somente o segredo e mantém a porta, o PC e o resto): o pareamento antigo para de funcionar na hora (o relay em execução relê sua configuração na próxima requisição, sem reiniciar); pareie o celular novo com o QR novo. Se o celular tinha a senha do Windows salva no app de Remote Desktop, troque essa senha também.

Se uma requisição falhar com *the relay has just started*, a página espera alguns segundos e tenta de novo sozinha.

## Segurança
- Nada é aberto para a internet: o relay escuta no seu endereço do Tailscale; Remote Desktop somente a partir do Tailscale.
- O relay faz duas coisas: enviar um pacote mágico e dizer se o PC está ligado. As requisições são assinadas (o segredo nunca
  trafega), repetições são recusadas, os despertares têm limite de frequência (6 a cada 10 minutos) e são registrados em log.
- O setup nunca mexe em senhas, contas nem no BitLocker e nunca desliga o firewall; a verificação do firewall sinaliza as regras que podem deixar o Remote Desktop entrar (de entrada, habilitadas, regras Allow que podem alcançar TCP/UDP 3389, lidas do repositório de políticas ativo), não todas as portas abertas; `undo` restaura todos os valores que registrou (uma etapa que precisa pular é citada na saída). O registro fica no registro do Windows em HKLM (somente administradores), e cada valor é conferido com uma lista de permissões antes do uso.
- Limite: o comando elevado executa o Python e o plugin a partir de pastas em que você pode gravar, então um processo sem privilégios de administrador que possa alterar esses arquivos poderia mudar o que roda com privilégios elevados; o registro em HKLM protege os dados de desfazer, não o código. Para uma configuração mais forte, instale o Python para todos os usuários e o plugin em uma pasta onde só administradores possam gravar.
- Sua senha do Windows é digitada somente no app de Remote Desktop; esta ferramenta nunca a vê nem a armazena.

## Testes
`python -m unittest discover -s tests -q`

Licença: MIT.
