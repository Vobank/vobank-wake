# Wake — allumez votre PC de n'importe où et continuez à travailler

[English](README.md) | [Deutsch](README.de.md) | [**Français**](README.fr.md) | [Italiano](README.it.md) | [Español](README.es.md) | [Português (Brasil)](README.pt-BR.md) | [日本語](README.ja.md) | [简体中文](README.zh-CN.md) | [한국어](README.ko.md) | [Polski](README.pl.md) | [Türkçe](README.tr.md) | [Русский](README.ru.md) | [Українська](README.uk.md)

**Site web :** [vobank.github.io/vobank-site](https://vobank.github.io/vobank-site/fr/index.html) — tous les plugins Vobank pour Claude Code au même endroit

Votre PC est éteint et vous n'êtes pas chez vous. Appuyez sur **Allumer le PC** sur votre téléphone, attendez que ce soit écrit *en ligne*, connectez-vous
avec Remote Desktop, saisissez votre mot de passe Windows — et Visual Studio est déjà ouvert avec votre projet.

Fait partie de la famille de plugins Claude Code [Vobank](https://github.com/Vobank). Fonctionne seul ; l'
[appli autopilot pour téléphone](https://github.com/Vobank/claude-code-autopilot/tree/main/remote) peut aussi afficher le bouton.
Bibliothèque standard de Python uniquement, sans compte ni cloud de notre part.

## Comment ça marche

### Aucun appareil à la maison ? Utilisez Veille + check-in (fonctionne avec n'importe quel routeur)
Pas d'appareil toujours allumé et pas de Wake-on-LAN sur votre routeur ? Mettez le PC en **Veille** (pas Arrêter) et activez le mode check-in :
```
vobank-wake checkin enable [--every 10] [--stay 3] [--server https://your-ntfy.example.org]
```
- Une tâche du Planificateur de tâches (par utilisateur) réveille le PC de la veille toutes les N minutes (5-60, 10 par défaut ; « Réveiller l'ordinateur pour exécuter
  cette tâche ») et lance `checkin run`. Elle lit une petite boîte aux lettres sur [ntfy.sh](https://ntfy.sh) (publication/abonnement
  gratuit via HTTPS). Si votre téléphone y a laissé le mot de réveil, le PC reste éveillé `--stay` heures (3 par défaut) et publie
  « PC is awake » dans le même topic ; sinon la vérification se termine en quelques secondes et Windows se remet en veille.
- `enable` affiche le bouton pour le téléphone (un lien et un QR code) : ouvrez-le sur le téléphone, puis menu Chrome, **Ajouter à l'écran
  d'accueil**, nommez-le *Turn on PC*. Ensuite, Remote Desktop via Tailscale comme d'habitude.
- Pas de changement du BIOS, pas de changement du routeur, pas de droits administrateur, pas de mot de passe stocké (la tâche ne s'exécute que lorsque vous êtes
  connecté, donc verrouillez l'écran au lieu de fermer la session).
- Compromis : le PC se réveille **jusqu'à N minutes** après l'appui sur le bouton. La veille consomme environ 2-5 W. Un **Arrêt** complet
  ne peut pas être réveillé sans appareil à la maison : utilisez la veille. Il faut la veille (S3 ou veille moderne) et les minuteurs de réveil
  autorisés sur secteur (`doctor --checkin` le vérifie). Il faut aussi un **délai de mise en veille** (« Mettre en veille après », pas
  Jamais ; 30 minutes recommandées : `powercfg /change standby-timeout-ac 30`), sinon après un réveil le PC reste
  allumé jusqu'à ce que vous le mettiez en veille. Le mode check-in vise la veille S3 classique ; sur un PC avec uniquement la veille moderne (S0ix), le
  maintien peut ne pas remarquer une mise en veille (`doctor --checkin` avertit) : lancez `checkin release` avant de le mettre en veille.
- Un maintien se termine quand le temps est écoulé, quand vous mettez le PC en veille (le processus qui le maintient s'en aperçoit grâce à l'horloge de Windows qui ne compte pas la veille, pas grâce à un saut de l'horloge murale, donc les corrections d'heure n'ont pas d'importance ; il vérifie alors encore une fois la boîte aux lettres immédiatement, de sorte qu'un appui fait pendant cette veille
  reçoit une réponse aussitôt) ou avec `checkin release`. `checkin disable` le libère aussi. `enable` prend le contenu actuel de la boîte aux lettres comme
  référence, donc les anciens appuis ne déclenchent jamais rien. Un appui plus ancien que 2 x `every` + 15 minutes (`wake_grace` dans checkin.json ; il survit à une
  vérification manquée) est abandonné, son âge étant pris sur l'horloge du serveur ntfy (HTTP `Date`), donc une mauvaise horloge du PC n'a pas d'importance : si le PC était déconnecté ou en train de redémarrer, appuyez de nouveau. Les appuis faits alors que le PC
  est déjà éveillé sont ignorés après la fin du maintien, afin que la mise en veille ne soit pas annulée à la vérification suivante.
- Autres commandes : `checkin status` (topic masqué, tâche, dernière vérification, dernier réveil), `checkin test` (publie le mot de réveil
  et vérifie la boîte, la relisant jusqu'à deux fois de plus si le serveur tarde), `checkin release` (termine un maintien), `checkin disable [--forget]`, `checkin enable --rotate` (nouveau topic et nouveau mot).
- Confidentialité et sécurité : **le topic est le secret.** Qui l'a ne peut que réveiller le PC : se connecter exige toujours
  Tailscale et le mot de passe Windows. ntfy.sh voit le topic et que le PC l'interroge ; utilisez `--server` avec votre propre serveur ntfy
  pour l'éviter. Ne mettez jamais rien d'autre dans le topic. Traitez le lien du bouton du téléphone comme un mot de passe ; `--rotate`
  le remplace. Le topic et le mot de réveil se trouvent dans `%LOCALAPPDATA%\vobank-wake\checkin.json` (votre propre fichier) ; le journal est
  `checkin.log`, à côté.

### Avec un appareil toujours allumé
```
phone / laptop ── Tailscale ──► relay at home (always on) ── Wake-on-LAN ──► PC
      └──────────── Remote Desktop over Tailscale (you type the password) ──────┘
```
- Un PC éteint ne se réveille que par un *paquet magique* envoyé **à l'intérieur** de votre réseau domestique. C'est donc quelque chose à la maison, toujours
  allumé, qui l'envoie : **votre routeur** (beaucoup ont un bouton Wake-on-LAN dans leur appli) ou un petit **relais** sur un vieux téléphone Android,
  un Raspberry Pi ou un NAS.
- Remote Desktop ne fonctionne qu'à l'intérieur de [Tailscale](https://tailscale.com), un réseau privé gratuit entre vos propres appareils.
  Il n'est **jamais** ouvert sur Internet : la règle du pare-feu n'autorise le port 3389 que depuis les adresses Tailscale.
- Quand vous ouvrez une session, Visual Studio (ou VS Code) s'ouvre avec votre projet.

## Installation
```
claude plugin marketplace add Vobank/claude-code-autopilot
claude plugin install wake@vobank
```
Alternative autonome (choisissez l'une, n'installez pas les deux) : `claude plugin marketplace add Vobank/vobank-wake` puis `claude plugin install wake@vobank-wake`.
Puis dans Claude Code : `/wake:setup` — il vous guide à chaque étape et demande avant chaque changement. Sans Claude Code :
`launcher/vobank-wake` (Windows : `launcher\vobank-wake.cmd`) avec les commandes ci-dessous (Python 3.9+).

## Commandes
| Commande | Ce qu'elle fait |
|---|---|
| `doctor` | Vérification en lecture seule du PC : carte réseau filaire et son MAC, paramètres de réveil, démarrage rapide, Remote Desktop et NLA, pare-feu, Tailscale, l'entrée d'ouverture de session ; une correction en une ligne pour chaque problème ; étapes du BIOS. `--json` pour les scripts. La vérification du pare-feu nécessite une invite administrateur (sinon il le dit et affiche la commande) ; elle signale chaque règle qui laisse entrer le port 3389 depuis l'extérieur de Tailscale. |
| `setup --project <folder> [--editor vs\|code] [--dry-run] [--yes]` | Prépare le PC (invite administrateur) : réveil sur la carte filaire, démarrage rapide désactivé, Remote Desktop avec NLA, une règle de pare-feu pour Tailscale uniquement (liée à l'adaptateur Tailscale, donc Tailscale doit être installé d'abord), toute règle Remote Desktop d'origine activée (TCP et UDP, tout profil) désactivée (la règle réservée à Tailscale les remplace ; `undo` les réactive), l'entrée d'ouverture de session. Un paramètre illisible est laissé tel quel. Enregistre d'abord chaque ancienne valeur dans le registre, là où seuls les administrateurs peuvent écrire (`HKLM\SOFTWARE\Vobank\vobank-wake`, valeur `undo`) ; s'arrête sans rien modifier si le pare-feu est illisible ; `--dry-run` montre les commandes exactes. Un `--project` relatif est pris depuis le dossier où vous lancez la commande. Il refuse d'activer Remote Desktop tant qu'une autre règle de pare-feu peut laisser entrer le port 3389 depuis l'extérieur de Tailscale (il affiche chaque règle et la commande pour la désactiver ou la limiter ; les autres étapes s'exécutent quand même), et ignore l'entrée d'ouverture de session quand le compte élevé n'est pas celui qui a lancé la commande (il affiche quel compte reçoit l'entrée ; lancez une fois `setup --project <folder> --logon-only` sans droits administrateur : il n'écrit que cette entrée et garde son enregistrement d'annulation dans `HKCU\Software\Vobank\vobank-wake` ; `undo --logon-only` la remet en place). |
| `undo [--dry-run]` | Remet en place ce que `setup` a enregistré dans `HKLM\SOFTWARE\Vobank\vobank-wake`. Une étape enregistrée qui ne correspond plus à ce PC (par exemple un adaptateur renommé) est ignorée avec un avertissement, le reste est restauré, et le code de sortie est 1. |
| `wake --mac <MAC> [--broadcast <addr>]` | Envoie un paquet magique depuis n'importe quelle machine du réseau domestique. |
| `relay init --mac <MAC> --pc-host <Tailscale name>` | Sur l'appareil toujours allumé : écrit la configuration avec un nouveau secret et affiche le lien d'appairage et le QR. |
| `relay serve` | Lance le relais (se lie à l'adresse Tailscale ; `--lan` seulement si vous voulez vraiment le réseau domestique). |
| `relay status` | Affiche à nouveau la configuration et le lien d'appairage. |
| `relay rotate` | Téléphone perdu : remplace uniquement le secret, affiche le nouveau lien d'appairage et le QR. |

## Étapes uniques que vous faites vous-même
1. **BIOS/UEFI :** activez *Wake on LAN* / *Power On By PCI-E* / *Resume by PME* ; désactivez *ErP* / *EuP* / *Deep Sleep*.
2. **Câble :** le réveil par Wi-Fi fonctionne rarement ; utilisez la carte réseau filaire.
3. **Tailscale** sur le PC et sur votre téléphone/portable, même compte (une clé de sécurité ou la 2FA est une bonne idée).
4. **Routeur ou relais :** si l'appli de votre routeur a Wake-on-LAN (FRITZ!Box, Keenetic, ASUS, TP-Link Deco/Tether, MikroTik,
   OpenWrt), ajoutez le MAC qu'affiche `doctor`. Les box des fournisseurs d'accès n'en ont généralement pas : lancez le relais sur un
   appareil toujours allumé (Android : Termux + `pkg install python` ; Raspberry Pi : python3 est préinstallé).
5. **Appli Remote Desktop :** *Windows App* (Android, iOS, macOS) ou `mstsc` sous Windows, adresse = le nom Tailscale du PC.
   Remote Desktop exige Windows Pro/Enterprise sur le PC.

## Lancer le relais sur un appareil toujours allumé
Installez d'abord Tailscale sur cet appareil, connectez-vous avec le même compte, puis lancez une fois `relay init --mac <PC MAC>
--pc-host <PC Tailscale name>` et scannez le QR / ouvrez le lien sur votre téléphone. `relay serve` n'écoute que sur l'adresse
Tailscale de l'appareil (ou la boucle locale) ; sans `--lan`, toute autre adresse `--bind` est refusée. Si la commande `tailscale`
est absente (Android), l'adresse est trouvée en demandant au système quelle adresse source il utiliserait pour
le `100.100.100.100` de Tailscale ; cette adresse source n'est acceptée que si une connexion TCP à `100.100.100.100:53` (le résolveur propre à Tailscale, qui ne répond qu'à l'intérieur de votre tailnet) réussit en 1 s, de sorte que l'adresse 100.64/10 d'un opérateur mobile n'est jamais prise pour Tailscale. Sinon, passez `--bind <your Tailscale IPv4>`. Les adresses IPv6 sont refusées (IPv4 uniquement). Chaque connexion doit envoyer sa requête en 10 s, et une adresse cliente ne peut garder que 12 connexions au plus (32 au total).

**Téléphone Android (Termux).** Installez l'appli *Tailscale* depuis Google Play et connectez-vous (gardez son VPN activé), installez
*Termux* (et *Termux:Boot*) depuis F-Droid, puis :
```
pkg install python
git clone https://github.com/Vobank/vobank-wake && cd vobank-wake
python -m vobank_wake relay init --mac AA:BB:CC:DD:EE:FF --pc-host my-pc
termux-wake-lock
python -m vobank_wake relay serve --wait-tailscale 120
```
`termux-wake-lock` empêche Android de mettre Termux en veille (désactivez aussi l'optimisation de la batterie pour Termux et
Tailscale). Pour le démarrer après un redémarrage, créez `~/.termux/boot/vobank-wake` :
```
#!/data/data/com.termux/files/usr/bin/sh
termux-wake-lock
cd ~/vobank-wake
while true; do
  python -m vobank_wake relay serve --wait-tailscale 120 >> ~/vobank-wake-relay.log 2>&1
  sleep 30
done
```
Le relais attend Tailscale après le démarrage (`--wait-tailscale 120` réessaie la recherche de l'adresse toutes les 5 s pendant 120 s au plus) ; s'il s'arrête quand même, la boucle le relance après 30 s. Lancez ensuite `chmod +x ~/.termux/boot/vobank-wake` ; ouvrez Termux:Boot une fois pour qu'Android l'autorise.

**Raspberry Pi / tout Linux (service utilisateur systemd).** Après `relay init`, créez `~/.config/systemd/user/vobank-wake.service` :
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
puis `systemctl --user daemon-reload && systemctl --user enable --now vobank-wake` et, pour qu'il tourne sans session ouverte,
`sudo loginctl enable-linger $USER`. Journaux : `journalctl --user -u vobank-wake`. Si Tailscale démarre après le relais
(le relais l'attend jusqu'à 120 s, puis s'arrête), `Restart=on-failure` le relance.

**Téléphone perdu ?** Retirez-le d'abord de votre tailnet (console d'administration Tailscale, Machines, le téléphone, Remove : https://login.tailscale.com/admin/machines). Puis lancez `python -m vobank_wake relay rotate` sur l'appareil du relais (il ne remplace que le secret et garde le port, le PC et le reste) : l'ancien appairage cesse de fonctionner immédiatement (le relais en cours relit sa configuration à la requête suivante, sans redémarrage) ; appairez le nouveau téléphone avec le nouveau QR. Si le téléphone avait le mot de passe Windows enregistré dans l'appli Remote Desktop, changez aussi ce mot de passe.

Si une requête échoue avec *the relay has just started*, la page attend quelques secondes et réessaie d'elle-même.

## Sécurité
- Rien n'est ouvert sur Internet : le relais écoute sur son adresse Tailscale ; Remote Desktop uniquement depuis Tailscale.
- Le relais ne sait faire que deux choses : envoyer un paquet magique et dire si le PC est en ligne. Les requêtes sont signées (le secret
  ne circule jamais), les rejeux sont refusés, les réveils sont limités en fréquence (6 par 10 minutes) et journalisés.
- Setup ne touche jamais aux mots de passe, aux comptes ni à BitLocker et ne désactive jamais le pare-feu ; la vérification du pare-feu signale les règles qui peuvent laisser entrer Remote Desktop (entrantes, activées, règles Allow pouvant atteindre TCP/UDP 3389, lues dans le magasin de stratégies actif), pas tous les ports ouverts ; `undo` restaure chaque valeur enregistrée (une étape qu'il doit ignorer est nommée dans sa sortie). Son enregistrement se trouve dans le registre sous HKLM (administrateurs uniquement), et chaque valeur est vérifiée par rapport à une liste d'autorisation avant utilisation.
- Limite : la commande élevée exécute Python et le plugin depuis des dossiers où vous pouvez écrire, donc un processus non administrateur capable de modifier ces fichiers pourrait changer ce qui s'exécute avec élévation ; l'enregistrement HKLM protège les données d'annulation, pas le code. Pour une configuration plus solide, installez Python pour tous les utilisateurs et le plugin dans un dossier où seuls les administrateurs peuvent écrire.
- Votre mot de passe Windows n'est saisi que dans l'appli Remote Desktop ; cet outil ne le voit ni ne le stocke jamais.

## Tests
`python -m unittest discover -s tests -q`

Licence : MIT.
