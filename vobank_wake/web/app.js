/* vobank-wake relay page: "Turn on PC" button, PC status, and a Connect (Remote Desktop) link.
 * Every API call is signed with sign.js (copied from autopilot-remote); the secret comes from the pairing link's
 * #pair=... fragment, is kept in localStorage and never sent over the network. */
'use strict';

const SUPPORTED = ['en', 'ru', 'zh-CN', 'es', 'pt-BR', 'de', 'fr', 'it', 'ja', 'ko', 'tr', 'pl', 'uk'];
const T = {
  en: { title: 'Turn on PC', turnOn: 'Turn on PC', up: 'PC is on', down: 'PC is off', checking: 'Checking…', connect: 'Connect (Remote Desktop)',
    sent: 'Wake signal sent. The PC needs about a minute to start.', rate: 'Too many wake requests. Try again in a few minutes.',
    needPair: 'Not paired. Open the pairing link printed by "relay init" on this device (it ends with #pair=…).',
    unauth: 'Rejected: not paired with this relay, or this phone\'s clock is wrong. Pair again.', fake: 'The reply is not authentic and was ignored.',
    error: 'Something went wrong', offline: 'Cannot reach the relay.', starting: 'The relay has just started; trying again in a few seconds…' },
  ru: { title: 'Включить ПК', turnOn: 'Включить ПК', up: 'ПК включён', down: 'ПК выключен', checking: 'Проверяю…', connect: 'Подключиться (удалённый рабочий стол)',
    sent: 'Сигнал отправлен. ПК запускается около минуты.', rate: 'Слишком много запросов. Попробуй через несколько минут.',
    needPair: 'Нет сопряжения. Открой ссылку сопряжения, которую вывела команда «relay init» (она заканчивается на #pair=…).',
    unauth: 'Отклонено: нет сопряжения с этим реле или неверные часы на телефоне. Сопряги заново.', fake: 'Ответ не подлинный и проигнорирован.',
    error: 'Что-то пошло не так', offline: 'Реле недоступно.', starting: 'Реле только что запустилось; повторю через несколько секунд…' },
  de: { title: 'PC einschalten', turnOn: 'PC einschalten', up: 'PC ist an', down: 'PC ist aus', checking: 'Prüfe…', connect: 'Verbinden (Remotedesktop)',
    sent: 'Wecksignal gesendet. Der PC braucht etwa eine Minute zum Starten.', rate: 'Zu viele Weckanfragen. Versuche es in ein paar Minuten erneut.',
    needPair: 'Nicht gekoppelt. Öffne den Kopplungslink von „relay init“ (er endet auf #pair=…).',
    unauth: 'Abgelehnt: nicht mit diesem Relay gekoppelt oder die Uhr des Handys geht falsch. Neu koppeln.', fake: 'Die Antwort ist nicht authentisch und wurde ignoriert.',
    error: 'Etwas ist schiefgelaufen', offline: 'Das Relay ist nicht erreichbar.', starting: 'Das Relay wurde gerade gestartet; neuer Versuch in wenigen Sekunden…' },
  es: { title: 'Encender el PC', turnOn: 'Encender el PC', up: 'El PC está encendido', down: 'El PC está apagado', checking: 'Comprobando…', connect: 'Conectar (Escritorio remoto)',
    sent: 'Señal enviada. El PC tarda aproximadamente un minuto en arrancar.', rate: 'Demasiadas solicitudes. Inténtalo de nuevo en unos minutos.',
    needPair: 'Sin emparejar. Abre el enlace de emparejamiento que muestra «relay init» (termina en #pair=…).',
    unauth: 'Rechazado: no está emparejado con este relé o el reloj del teléfono es incorrecto. Empareja de nuevo.', fake: 'La respuesta no es auténtica y se ignoró.',
    error: 'Algo salió mal', offline: 'No se puede acceder al relé.', starting: 'El relé acaba de iniciarse; reintentando en unos segundos…' },
  fr: { title: 'Allumer le PC', turnOn: 'Allumer le PC', up: 'Le PC est allumé', down: 'Le PC est éteint', checking: 'Vérification…', connect: 'Se connecter (Bureau à distance)',
    sent: 'Signal envoyé. Le PC met environ une minute à démarrer.', rate: 'Trop de demandes. Réessayez dans quelques minutes.',
    needPair: 'Non appairé. Ouvrez le lien d’appairage affiché par « relay init » (il se termine par #pair=…).',
    unauth: 'Refusé : non appairé avec ce relais, ou l’horloge du téléphone est fausse. Appairez à nouveau.', fake: 'La réponse n’est pas authentique et a été ignorée.',
    error: 'Une erreur est survenue', offline: 'Le relais est injoignable.', starting: 'Le relais vient de démarrer ; nouvelle tentative dans quelques secondes…' },
  it: { title: 'Accendi il PC', turnOn: 'Accendi il PC', up: 'Il PC è acceso', down: 'Il PC è spento', checking: 'Controllo…', connect: 'Connetti (Desktop remoto)',
    sent: 'Segnale di accensione inviato. Il PC impiega circa un minuto ad avviarsi.', rate: 'Troppe richieste di accensione. Riprova tra qualche minuto.',
    needPair: 'Non associato. Apri il link di associazione mostrato da «relay init» (termina con #pair=…).',
    unauth: 'Rifiutato: non associato a questo relay, oppure l’orologio del telefono è sbagliato. Associa di nuovo.', fake: 'La risposta non è autentica ed è stata ignorata.',
    error: 'Qualcosa è andato storto', offline: 'Impossibile raggiungere il relay.', starting: 'Il relay è appena stato avviato; riprovo tra pochi secondi…' },
  ja: { title: 'PCを起動', turnOn: 'PCを起動', up: 'PCは起動中です', down: 'PCは停止中です', checking: '確認中…', connect: '接続(リモートデスクトップ)',
    sent: '起動信号を送信しました。PCが起動するまで約1分かかります。', rate: 'リクエストが多すぎます。数分後にもう一度お試しください。',
    needPair: 'ペアリングされていません。「relay init」が表示したペアリングリンク(末尾が #pair=…)を開いてください。',
    unauth: '拒否されました。このリレーとペアリングされていないか、スマートフォンの時計が正しくありません。再度ペアリングしてください。', fake: '応答が本物ではないため無視しました。',
    error: 'エラーが発生しました', offline: 'リレーに接続できません。', starting: 'リレーが起動したばかりです。数秒後にもう一度試します…' },
  ko: { title: 'PC 켜기', turnOn: 'PC 켜기', up: 'PC가 켜져 있습니다', down: 'PC가 꺼져 있습니다', checking: '확인 중…', connect: '연결(원격 데스크톱)',
    sent: '부팅 신호를 보냈습니다. PC가 시작되려면 약 1분이 걸립니다.', rate: '요청이 너무 많습니다. 몇 분 뒤에 다시 시도하세요.',
    needPair: '페어링되지 않았습니다. "relay init"이 출력한 페어링 링크(#pair=…로 끝남)를 여세요.',
    unauth: '거부됨: 이 릴레이와 페어링되지 않았거나 휴대폰 시계가 틀렸습니다. 다시 페어링하세요.', fake: '응답이 진짜가 아니어서 무시했습니다.',
    error: '문제가 발생했습니다', offline: '릴레이에 연결할 수 없습니다.', starting: '릴레이가 방금 시작되었습니다. 몇 초 후 다시 시도합니다…' },
  pl: { title: 'Włącz komputer', turnOn: 'Włącz komputer', up: 'Komputer jest włączony', down: 'Komputer jest wyłączony', checking: 'Sprawdzam…', connect: 'Połącz (Pulpit zdalny)',
    sent: 'Sygnał wysłany. Uruchomienie komputera trwa około minuty.', rate: 'Zbyt wiele żądań. Spróbuj ponownie za kilka minut.',
    needPair: 'Brak parowania. Otwórz link parowania wypisany przez „relay init” (kończy się na #pair=…).',
    unauth: 'Odrzucono: brak parowania z tym przekaźnikiem albo zły zegar telefonu. Sparuj ponownie.', fake: 'Odpowiedź nie jest autentyczna i została zignorowana.',
    error: 'Coś poszło nie tak', offline: 'Nie można połączyć się z przekaźnikiem.', starting: 'Przekaźnik właśnie wystartował; ponowię próbę za kilka sekund…' },
  'pt-BR': { title: 'Ligar o PC', turnOn: 'Ligar o PC', up: 'O PC está ligado', down: 'O PC está desligado', checking: 'Verificando…', connect: 'Conectar (Área de Trabalho Remota)',
    sent: 'Sinal enviado. O PC leva cerca de um minuto para iniciar.', rate: 'Pedidos demais. Tente novamente em alguns minutos.',
    needPair: 'Não pareado. Abra o link de pareamento mostrado por "relay init" (termina com #pair=…).',
    unauth: 'Recusado: não pareado com este relay ou o relógio do celular está errado. Pareie novamente.', fake: 'A resposta não é autêntica e foi ignorada.',
    error: 'Algo deu errado', offline: 'Não foi possível acessar o relay.', starting: 'O relay acabou de iniciar; tentando de novo em alguns segundos…' },
  tr: { title: 'Bilgisayarı aç', turnOn: 'Bilgisayarı aç', up: 'Bilgisayar açık', down: 'Bilgisayar kapalı', checking: 'Kontrol ediliyor…', connect: 'Bağlan (Uzak Masaüstü)',
    sent: 'Uyandırma sinyali gönderildi. Bilgisayarın açılması yaklaşık bir dakika sürer.', rate: 'Çok fazla istek. Birkaç dakika sonra tekrar dene.',
    needPair: 'Eşleşmedi. "relay init" çıktısındaki eşleştirme bağlantısını aç (#pair=… ile biter).',
    unauth: 'Reddedildi: bu röle ile eşleşmedi veya telefonun saati yanlış. Yeniden eşleştir.', fake: 'Yanıt gerçek değil, yok sayıldı.',
    error: 'Bir şeyler ters gitti', offline: 'Röleye ulaşılamıyor.', starting: 'Röle az önce başladı; birkaç saniye içinde yeniden denenecek…' },
  uk: { title: 'Увімкнути ПК', turnOn: 'Увімкнути ПК', up: 'ПК увімкнено', down: 'ПК вимкнено', checking: 'Перевіряю…', connect: 'Підключитися (віддалений робочий стіл)',
    sent: 'Сигнал надіслано. ПК запускається близько хвилини.', rate: 'Забагато запитів. Спробуй за кілька хвилин.',
    needPair: 'Немає сполучення. Відкрий посилання сполучення, яке вивела команда «relay init» (воно закінчується на #pair=…).',
    unauth: 'Відхилено: немає сполучення з цим реле або неправильний годинник телефона. Спар заново.', fake: 'Відповідь не автентична й проігнорована.',
    error: 'Щось пішло не так', offline: 'Реле недоступне.', starting: 'Реле щойно запустилося; повторю за кілька секунд…' },
  'zh-CN': { title: '开机', turnOn: '开机', up: '电脑已开机', down: '电脑已关机', checking: '检查中…', connect: '连接(远程桌面)',
    sent: '已发送唤醒信号。电脑大约需要一分钟启动。', rate: '请求过多,请几分钟后再试。',
    needPair: '尚未配对。请打开 “relay init” 输出的配对链接(以 #pair=… 结尾)。',
    unauth: '被拒绝:未与此中继配对,或手机时钟不正确。请重新配对。', fake: '回复不可信,已忽略。',
    error: '出错了', offline: '无法连接中继。', starting: '中继刚刚启动，几秒后重试…' },
};

function pickLang() {
  const tags = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language || 'en'];
  for (const tag of tags) {
    const p = String(tag).toLowerCase().split(/[-_]/)[0];
    if (p === 'zh') return 'zh-CN';
    if (p === 'pt') return 'pt-BR';
    const hit = SUPPORTED.find(l => l.toLowerCase() === p);
    if (hit) return hit;
  }
  return 'en';
}
const lang = pickLang();
const L = Object.assign({}, T.en, T[lang] || {});
const $ = id => document.getElementById(id);
document.documentElement.lang = lang;
document.title = L.title;
$('title').textContent = L.title;
$('wake').textContent = L.turnOn;
$('connect').textContent = L.connect;

// Pairing: #pair=<secret> in the URL is stored, then removed from the address bar.
const KEY = 'vobank-wake-secret';
(function adoptPairing() {
  const m = /[#&]pair=([A-Za-z0-9_-]{32,128})/.exec(location.hash);
  if (m) {
    try { localStorage.setItem(KEY, m[1]); } catch (e) { /* private mode: the secret lasts for this page only */ window.__secret = m[1]; }
    history.replaceState(null, '', location.pathname);
  }
})();
const secret = () => { try { return localStorage.getItem(KEY) || window.__secret || ''; } catch (e) { return window.__secret || ''; } };

let clockOffsetMs = 0;   // relay's clock minus the phone's, learned from a signed 401

async function api(method, path, payload, tries = 0, replayRetried = false) {
  const body = payload === undefined ? '' : JSON.stringify(payload);
  const headers = ArSign.headers(secret(), method, path, body, Date.now() + clockOffsetMs);
  const init = { method, headers: Object.assign({}, headers), cache: 'no-store' };
  if (method !== 'GET') { init.body = body; init.headers['Content-Type'] = 'application/json'; }
  const res = await fetch(path, init);
  const buf = new Uint8Array(await res.arrayBuffer());
  if (res.status !== 401 && !ArSign.verifyReply(secret(), headers['X-AR-Nonce'], res.status, buf, res.headers.get('X-AR-Reply-Sig'))) {
    const e = new Error(L.fake); e.code = 'fake'; throw e;
  }
  let data = {};
  try { data = JSON.parse(new TextDecoder().decode(buf)); } catch (e) { /* not JSON */ }
  if (res.status === 401 && data.now && data.now_sig) {
    const n = Number(data.now);
    if (ArSign.equal(data.now_sig, ArSign.hmacHex(secret(), `clock\n${headers['X-AR-Nonce']}\n${n}`))) {
      const off = n * 1000 - Date.now();
      if (Math.abs(off - clockOffsetMs) > 5000) { clockOffsetMs = off; return api(method, path, payload, tries); }
    }
  }
  // "replay": the signature was right but that nonce was already used; sign a fresh request (new nonce/time), once.
  if (res.status === 401 && data.code === 'replay' && !replayRetried) return api(method, path, payload, tries, true);
  // The relay has just (re)started and refuses signed requests for a few seconds: wait and sign again.
  if (res.status === 503 && data.code === 'just_started' && tries < 3) {
    const wait = Math.min(15, Math.max(3, parseInt(res.headers.get('Retry-After') || '5', 10) || 5));
    say(L.starting);
    await new Promise(r => setTimeout(r, wait * 1000));
    return api(method, path, payload, tries + 1);
  }
  if (!res.ok) { const e = new Error(data.error || L.error); e.status = res.status; e.code = data.code; throw e; }
  return data;
}

function say(text) { $('msg').textContent = text || ''; }
function explain(e) {
  if (e.status === 401 && e.code === 'unauthorized') return L.unauth;
  if (e.status === 401) return L.error + (e.message ? ': ' + e.message : '');
  if (e.status === 429) return L.rate;
  if (e.code === 'just_started') return L.starting;
  if (e.code === 'fake') return L.fake;
  if (e instanceof TypeError) return L.offline;
  return L.error + (e.message ? ': ' + e.message : '');
}

async function refresh() {
  if (!secret()) { $('state').textContent = ''; $('pairHelp').hidden = false; $('pairHelp').textContent = L.needPair; return; }
  try {
    const s = await api('GET', '/api/status');
    const up = s.pc === 'up';
    $('state').textContent = up ? L.up : L.down;
    $('state').className = 'state ' + (up ? 'up' : 'down');
    $('wake').disabled = false;
    const link = $('connect');
    link.hidden = !(up && s.pc_host);
    if (s.pc_host) link.href = 'rdp://full%20address=s:' + encodeURIComponent(s.pc_host);
  } catch (e) { say(explain(e)); $('wake').disabled = false; }
}

$('wake').addEventListener('click', async () => {
  if (!secret()) { say(L.needPair); return; }
  $('wake').disabled = true;
  try { await api('POST', '/api/wake', {}); say(L.sent); } catch (e) { say(explain(e)); }
  setTimeout(() => { $('wake').disabled = false; }, 3000);
});

$('state').textContent = L.checking;
refresh();
setInterval(refresh, 10000);
