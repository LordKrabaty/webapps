# Sync test (dvě zařízení + falešný GitHub Gist API)

Regresní test autosyncu ve všech appkách (`workout`, `tea`, `vision`, `todo`, `dip`, `template`).
Lokální server hraje GitHub Gist API včetně hlaviček, které posílá GitHub (`ETag`, `Cache-Control: max-age=60`),
dva headless Chromy s vlastními profily hrají dvě zařízení jednoho uživatele a skript je provede stejným příběhem.

```sh
py tests/sync/sync_test.py                 # všechny appky, pracovní kopie (~2 min)
py tests/sync/sync_test.py workout tea     # jen některé
py tests/sync/sync_test.py -j 1 -v         # po jedné appce, s průběhem
py tests/sync/sync_test.py --rev HEAD~1    # stejné kontroly nad starším commitem (kontrolní běh)
py tests/sync/sync_test.py --mutate "cache:'no-cache',=>"   # vyndat opravu → musí selhat
```

Jen standardní knihovna Pythonu a Chrome (`C:\Program Files\Google\Chrome\Application\chrome.exe`, jinak env `CHROME`).
Profily vznikají v `C:\Temp\claude-test-profile\sync-tests\` a po běhu se smažou; Chromy se zavírají přes
`taskkill /PID` (jen ty, které test spustil). Ven z `127.0.0.1` se nic nedostane (`--host-resolver-rules`),
tokeny i data jsou falešné. Návratový kód 0 = vše zelené.

## Co se kontroluje

| Krok | Kontrola |
|---|---|
| bootstrap | A zapne sync, založí gist (POST) a nahraje položku |
| join | B se připojí ke stejnému gistu a při startu data stáhne |
| fresh read | B po editaci na A čte opravdu ze serveru (ne z HTTP cache prohlížeče) a změnu vidí hned |
| no echo | pull, který přinesl jen data z cloudu, nic nenahrává (jinak přepíše, co mezitím nahrálo druhé zařízení) |
| general notes | text obecných poznámek z A dorazí na B (`workout`, `tea` — původně nahlášený případ; `vision`) |
| reload | B načte cloud i po F5 (sessionStorage přežije reload) |
| read before push | B po zastaralém čtení nejdřív stáhne a sloučí, teprve pak nahraje — editace z A v cloudu zůstane |
| hidden page | skrytá stránka s čekajícím pushem ho pošle hned (telefon může tab zmrazit) |
| delete | smazání na A (tombstone) zmizí i na B |
| rate limit | při 403 na čtení se nic nenahraje naslepo, appka nezkouší čtení dokola, odložený push odejde po uvolnění limitu |
| item history (jen `todo`) | ⏱ historie položky najde v revizích gistu její tři verze (nejnovější první), revize bez změny položky přeskočí nečtené (60 „cizích“ revizí → čte se zlomek), podruhé nečte z GitHubu nic (cache v IndexedDB), obnovená verze se nahraje a dorazí na druhé zařízení |
| deleted items (jen `todo`) | 🗑 koš drží položku na zařízení, které ji smazalo, i na tom, kam smazání dorazilo syncem („removed by sync“); obnova z koše ji vrátí a projde i přes tombstone na druhé zařízení; blok jde do koše i zpět se svými úkoly |
| text history (`vision`, `template`) | text uložený v textovém editoru (`openMdEditor`, pole plní `mdEdSet`; ve `vision` blok vize, v šabloně položka knihovny) se uloží; ⏱ historie (otevřená z editoru) najde jeho tři verze, revize bez změny textu přeskočí nečtené — ve `vision` se v 60 „cizích“ revizích mění celá vize (`mt`, název), takže to stojí na `sigSpan` —, podruhé nečte z GitHubu nic, obnova vrátí verzi a znovu otevře editor, verze dorazí na druhé zařízení |
| deleted items (`vision`, `template`) | položka smazaná v kroku „delete“ je v 🗑 na A i na B („removed by sync“), obnova z B projde přes tombstone na A; text smazaný z editoru (delete) je v koši na obou zařízeních a obnova ho vrátí na místo i na druhé zařízení |
| categories + unknown field (jen `vision`) | kategorie vytvořená na A a projekt s ní dorazí na B, záložka Categories ho započítá; pole dat vize, které build nezná (zapsal ho novější build), se po samotném pullu nenahrává zpátky a přežije editaci vize i upload (preserve-unknown v `getSessionData`) |
| vision edits (jen `vision`) | běžné úpravy dorazí na druhé zařízení oběma směry: uložená verze (nová, název, poznámka, ★, smazaná, zatímco ji druhé zařízení prohlíží → prohlížení skončí), projekt (hotový + datum, znovu otevřený, text, přesun, kategorie), kategorie (nová, přejmenovaná, smazaná), odpověď ve Strengths, název a poznámka vize, datum narození, průvodce; otevřená vize na přijímacím zařízení (živý buffer) sedí s uloženou; seznam verzí a záložka Categories to ukážou. Pak obě zařízení naráz mění různé záznamy (poznámka verze / projekt vize) — obojí přežije na obou zařízeních i v cloudu |
| newer schema | starší build nenahraje nic, když v cloudu je `schema` novější verze |

`dip-app` má gist šifrovaný → kontroly obsahu gistu se u něj přeskakují a ověřuje se stav zařízení;
nastavení jde přes skutečný ⚙ flow s testovací passphrase.

## Jak to funguje

- Skript si postaví **testovací kopii** každé appky (nic v repu nemění): `GIST_API` → `location.origin + '/gists'`,
  `PULL_MIN_INTERVAL` → 0, `PUSH_PULL_MAX_AGE` → 2 s (čtení zastará rychle), `PUSH_MIN_INTERVAL` zůstává 4 s.
  Vloží seed (token, autosync, jméno zařízení — jen při prvním načtení profilu), hook před sync skript
  (tichý `customAlert` / `customConfirm` / `showStatusMsg`, počítadlo gist requestů), sondu do sync IIFE
  (`window.__t.st()` = `pushing` / `pulling` / čekající push…) a driver, který běží příkazy od skriptu.
- Zařízení zůstávají otevřená celou dobu; příkazy jdou přes long-poll (`/__cmd`), výsledky zpět (`/__res`).
  „Idle“ = žádný gist request, push, pull ani naplánovaný push 5 vzorků po sobě.
- Server loguje každý gist request (zařízení se pozná podle tokenu, druh čtení `k`: gist / `commits` / `rev`),
  umí vrátit 304 na `If-None-Match` a vstříknout chybu (403 s `Retry-After`). Jako GitHub drží obsah každé revize
  (`GET /gists/{id}/{version}`) a celý seznam revizí po stránkách (`GET /gists/{id}/commits?per_page&page`);
  do samotného gistu vkládá jen nejnovějších 30.
- Test pracuje s kolekcí `library` přes `saveLibrary()` (obalená sync funkce ve všech appkách). Když appka
  přejmenuje `library` / `saveLibrary`, nebo změní tvar položky, uprav `APPS` v `sync_test.py`.

## Když měníš sync

1. Spusť test před změnou i po ní (`py tests/sync/sync_test.py`) — musí být zelený.
2. Opravuješ chybu? Přidej do `story()` kontrolu, která ji zachytí, a ověř, že **selže bez opravy**:
   `--rev <commit před opravou>`, nebo `--mutate "OLD=>NEW"` (vyndá opravu z aktuálního kódu).
   Zelený běh bez kontrolního běhu nic nedokazuje.
3. Nová appka se syncem → přidej ji do `APPS` (složka, prefix klíčů, výraz pro platnou položku knihovny).

Ověřeno 2026-12-18 (84 kontrol): pracovní kopie vše zelené; kontrolní běh před opravou sync čtení
(`0842118` workout, `0f564e1` ostatní) 34 selhání; aktuální kód bez `cache:'no-cache'` 48 selhání.

Historie položky + koš (todo, 12 kontrol navíc, 2026-12-18): zelené (historie přečetla 12 ze 72 revizí); kontrolní
běhy — bez přeskakování úseků se stejným `mt` (`--mutate "if (ihSame(ka, kb)) s.cur.oldest = b; =>if (false) s.cur.oldest = b; "`)
historie po 30 čteních stojí a nenajde starší verze; bez čtení z cache (`revCacheGet` → `null`) druhé otevření čte 12 revizí;
bez štítku syncu (`_trashSync = true;` → `;`) se smazání ze syncu tváří jako místní.

Textový editor + historie textu + koš (vision, template, 15 kontrol navíc u každé, 2026-12-21): všech 126 kontrol
zelených; kontrolní běhy — vision bez `sigSpan` (`--mutate "sigSpan: 24,=>"`) historie po 30 čteních ze 75 revizí
stojí a najde jen nejnovější verzi (5 selhání); bez štítku syncu (`--mutate "if (typeof window.syncApplyingRemote ===
'function' && window.syncApplyingRemote()) _trashSync = true;=>"`) se smazání ze syncu tváří jako místní (2 + 2 selhání).

Textový editor nahrazený editorem popisu z `todo-app` (živá editace po řádcích, záložka Checklist; vision, template,
2026-12-21): test plní pole přes `mdEdSet` místo přímého zápisu do textarea; všech 126 kontrol zelených.

Kategorie projektů + neznámé pole dat vize (vision, 5 kontrol navíc, 2026-12-21): vision 34 kontrol zelených;
kontrolní běh bez zachování neznámých polí (`--mutate "else if (k in visExtra) d[k] = JSON.parse(JSON.stringify(visExtra[k]));=>"`)
nahraje vizi bez pole (1 selhání).

Běžné úpravy vize (vision, 7 kontrol navíc, 2026-12-21): vision 41 kontrol zelených; kontrolní běh bez razítka `mt`
u poznámky verze (`--mutate "if (name) s.name = name; s.note = note; s.mt = Date.now(); saveArchive();=>if (name) s.name = name;
s.note = note; saveArchive();"`) — poznámka napsaná naráz s úpravou projektu na druhém zařízení se ztratí (1 selhání; v krocích 1–2
ji „zachrání“ ★, které hned po ní razítkuje verzi).
