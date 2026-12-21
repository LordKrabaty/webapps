# Claude Code — instrukce pro webapps monorepo

## Struktura projektu

```
C:\dev\webapps\
├── CLAUDE.md
├── README.md
├── _template\index.html   ← základ pro každou novou app
├── tea-app\index.html
├── workout-app\index.html
├── tests\sync\           ← regresní test syncu (viz „Regresní test syncu")
└── ...
```

Každá app = samostatná složka s `index.html`.
Před prací na konkrétní app si přečti její složku — může obsahovat vlastní `CLAUDE.md` s app-specifickými doplňky.

### `C:\dev\_inbox-webapps\` — podklady k promptům (MIMO repo)

Sem občas dám soubory, které upřesňují zadání (screenshoty, exporty dat, ukázky, specifikace, …). Složka leží **vedle** repa, ne v něm: `C:\dev\_inbox-webapps\`, z kořene repa `../_inbox-webapps/`. Na obou PC je na stejné cestě.

- Když se prompt odkazuje na soubor bez cesty („viz screenshot", „přiložil jsem", „soubor v inboxu"), **hledej nejdřív tady**.
- Je to jen vstup pro tebe: soubory **neměň, nemaž ani nepřesouvej**, pokud to neřeknu; nekopíruj je do repa ani do appek a neodkazuj na ně z rozcestníku.
- **Proč mimo repo:** repo je veřejné (GitHub Pages) a podklady bývají osobní nebo firemní data. Mimo repo je nejde omylem commitnout (`git add -A`) ani zveřejnit. `_inbox-webapps/` je navíc v `.gitignore` jako pojistka — složku **v repu nezakládej**.
- Složka se mezi PC nesynchronizuje (není v gitu) a vzdálená session (claude.ai/code) ji nevidí. Když v ní soubor, na který se odkazuju, chybí, řekni mi to a obsah netipuj.

---

## Jazyk aplikací

Aplikace se píšou **primárně v angličtině** — veškerý uživatelsky viditelný text (UI, tlačítka, tooltipy, hlášky, prompty, placeholdery), vstupní zkratky i komentáře v kódu. Platí to i pro `_template`.

Výjimka: napiš v jiném jazyce jen tehdy, když to výslovně zadám.

Zpětně-kompatibilní data (migrační mapy starých hodnot, legacy regexy) smí původní jazyk obsahovat — nejsou vidět a slouží jen k načtení existujících dat.

---

## Týden — VŽDY od pondělí

Týden ve **všech** appkách začíná **pondělím** a končí nedělí (ISO-8601), pokud výslovně neurčím jinak. Platí to všude: seskupení v logu, klíče týdne (`2026-W36`), popisky rozsahu (`Mon–Sun`), počítadla „tento týden", plánovací mřížky, filtry, badge i textové exporty.

- **Číslo týdne** = ISO (čtvrtek-based): `getISOWeek()` / `getISOWeekYear()` — referenční implementace `workout-app` ([logWeekKey](workout-app/index.html)) i `todo-app` (`isoWeekKey`). První týden roku je ten, který obsahuje 4. leden.
- **Pondělí daného data:** `d.setHours(0,0,0,0); d.setDate(d.getDate() - (d.getDay() + 6) % 7);`
  - ❌ nikdy `getDay()` přímo jako offset — `0` je **neděle**, ne pondělí
  - ❌ nikdy odčítání milisekund (`- n * 864e5`) od půlnoci — na přechodu letního času vyjde 01:00 / 23:00 a hranice týdne se posune o hodinu (položky z pondělního rána vypadnou z „tohoto týdne"). Vždy `setDate()` — počítá v lokálních dnech.
- **Pondělí z klíče týdne** (`YYYY-Www`): `new Date(y, 0, 4 - (new Date(y,0,4).getDay() + 6) % 7 + (w - 1) * 7)`.
- **Pole dnů** indexovaná `getDay()` musí začínat nedělí (`['Su','Mo',…]`), nebo index přemapuj — `DAY_ORDER` v `todo-app` je Mo-first a používá se s mapou `DAY_KEY_TO_NUM`, ne přímým indexem.

---

## Nová aplikace — postup

1. Zkopíruj `_template\index.html` do `nova-app\index.html`
2. Globálně nahraď `APP_NAME` názvem app (např. `workout`)
3. Implementuj 4 stub funkce (viz níže)
4. Naplň 3 panely obsahem
5. Nasazení: push na GitHub — vše jede přes GitHub Pages (`https://lordkrabaty.github.io/webapps/nova-app/`); úvodní rozcestník je kořenový `index.html` (přidej tam odkaz na novou app)

---

## 4 stub funkce k implementaci

Označeny komentářem `// APP LOGIC:` v šabloně.

| Funkce | Co implementovat |
|---|---|
| `sessionSnap()` | vrací `JSON.stringify` aktuálního stavu formuláře |
| `saveSession()` | uloží stav do `SESSION_KEY` + `activeLibId` |
| `loadSession()` | načte `SESSION_KEY`, zavolá `applySessionData()`, vrací bool |
| `saveToLibrary()` | sestaví entry objekt, pushne do `library[]`, uloží |
| `updateLibraryEntry()` | najde `activeLibId` v `library[]`, aktualizuje `entry.data` |
| `renderLibrary()` | vykreslí položky do `panel-library` |

---

## localStorage — konvence

Klíče v šabloně používají prefix `APP_NAME` — při kopírování nahradit všude, jinak dochází ke kolizi mezi appkami na stejné doméně.

- `APP_NAME-v1-session` · `APP_NAME-v1-library` · `APP_NAME-v1-archive`
- `APP_NAME-fs` · `APP_NAME-dark` · `APP_NAME-panel-fs`
- `APP_NAME-gist-token` · `APP_NAME-gist-id`

Pozn.: dřívější `APP_NAME-autosave` (přepínač ⟳ + tlačítko ✓ save changes) byl odstraněn — změny načtené položky se do knihovny ukládají vždy automaticky (debounced přes `schedSave`).
- `APP_NAME-autosync` · `APP_NAME-tombstones` · `APP_NAME-syncknown` (auto-sync — viz níže)
- `APP_NAME-text-view` (jak byl který text v textovém editoru naposled zobrazen — jen toto zařízení, nesynchronizuje se; viz „Texty — textový editor“)

---

## Panely (hotové v šabloně, jen naplnit)

| Panel ID | Pozice | Účel |
|---|---|---|
| `panel-library` | levý (210px) | seznam položek, filtery, tlačítka |
| `panel-main` | střed (1fr) | formulář, detail položky |
| `panel-notes` | pravý (440px) | poznámky, log, doplňkové info |

Každý panel má per-panel zoom + fullscreen expand — **neimplementovat znovu**.

---

## Export / import formát

```js
{ v: 1, items: [...], archive: [...] }
```

Import podporuje i starší klíč `teas` místo `items` (backward compat).
Import **slučuje podle `id`/data** (deduplikace, LWW — viz „Auto-sync" níže), neduplikuje. *(V `_template` zatím staré chování bez merge — portovat až na pokyn.)*

---

## Design systém — PŘÍSNĚ DODRŽOVAT

Pouze CSS proměnné, **nikdy hardcoded barvy**:

`--w` · `--off` · `--light` · `--mid` · `--muted` · `--dark` · `--black`

- Tmavý režim: třída `html.dark`, přepínač v headeru je hotový
- Bez barevných akcentů, bez gradientů
- Bez CSS animací — výjimka: `animation: blink step-end` (pulzující tečka)
- E-ink optimalizace: vysoký kontrast, žádné přechody

### Fonty (Google Fonts CDN, hotové v šabloně)

- `DM Sans` — UI text
- `DM Mono` — čísla, timestamps, kódy
- `Cormorant Garamond` — dekorativní nadpisy (volitelné)

### Zoom — nad 100 % roste jen text, mezery ne (`--pzc`)

Globální A± i per-panel ± zoom škálují přes `zoom` / `--fs`, ale bílé místo se kompenzuje: JS (`applyFs` / `applyPanelFs`) nastavuje proměnnou `--pzc` (= zoom faktor, jen nad 100 %; u panelu panel-zoom × globální) a klíčová spacing pravidla jsou psaná `calc(.7rem / var(--pzc, 1))` — zoom je vynásobí zpátky na původní vizuální velikost, takže nad 100 % roste jen text (a touch targety), mezery zůstávají. Pod 100 % se vše zmenšuje jako dřív (`--pzc` je 1). Line-height dlouhých textareí: `max(1.4, calc(1.8 / var(--pzc, 1)))`. Hotovo v `_template` i všech appkách.

- **Nové spacing pravidlo** (padding/gap/margin kontejnerů, karet, řádků seznamů) piš rovnou v calc tvaru; vnitřní padding tlačítek/inputů nech bez kompenzace (škáluje s textem).
- **Past — media queries:** override spacing vlastnosti v media query přebije i calc — kompenzaci v něm zopakuj, jinak na mobilu (kde na ní záleží nejvíc) vypadne.

---

## Hotové komponenty — nevynalézej znova

### Layout
`.card` `.card-title` `.card-title-text` — sekce obsahu s ikonou
`.setup-grid` — 2-sloupcový formulářový grid uvnitř panelu
`.notes-tabs` `.notes-tab` `.notes-pane` — záložky v panelu

### Tlačítka
`.btn-sm` `.btn-lib` `.btn-add` `.btn-io`

### Formuláře
`.field` + `label` — pole s uppercase popiskem

### Knihovna
`.lib-item` `.lib-item-name` `.lib-item-del` — řádek seznamu

### Checkbox
`.check-item` `.check-box` `.check-mark` — toggle s vizuálním stavem

### Texty (markdown) — `vision-app`, `_template`
`.md .md-view .md-click` + `mdViewHtml(text, placeholder)` — vykreslený text v panelu, klik otevře textový editor (viz „Texty — textový editor“)
`#trashBtn` 🗑 v hlavičce — koš smazaných položek (viz „Historie položky a koš smazaných“)

### Modaly
`.modal-bg` `.modal` `.modal-row` `.modal-btn` `.modal-btn.primary` `.modal-btn.danger` `.modal-foot`

**Dlouhý modal — tlačítka vždy na dosah** (hotové ve všech appkách i v `_template`): `.modal` má strop výšky (viditelná výška okna) a scrolluje a **poslední `.modal-row` je přilepený dole** (`position:sticky`). Potvrzovací tlačítka jsou tak vidět vždycky, i když je nad nimi spousta položek (export / import se stovkami záznamů) — dřív v některých appkách modal přetekl mimo obrazovku a k tlačítkům se nedalo dojet.
- Nový modal: tlačítka dej jako **poslední** `.modal-row`.
- Akční řádek, který není posledním prvkem (import: `#importActions` a `#importCancel` se střídají přes `display`), nebo akční blok, který není `.modal-row` (`finishModal` ve `workout-app`) → třída **`.modal-foot`**.
- `.modal-list` má `flex-shrink:0` — seznamy si drží svou výšku a scrolluje celý modal; bez toho by je strop výšky smáčkl skoro na nulu.

---

## Hotové funkce — volat, nepřepisovat

```js
changePanelFs('panel-id', ±1)    // zoom konkrétního panelu
toggleExpand('panel-id')          // fullscreen panel (Escape zavře)
await customConfirm(msg, label)   // nikdy nativní confirm()
await customAlert(msg)            // nikdy nativní alert()
showStatusMsg(msg, ms)            // status zpráva v headeru
showSave(msg)                     // zkratka pro showStatusMsg
schedSave()                       // debounced uložení (300ms)
pushUndo()                        // volat před každou uživatelskou změnou
closeModal('modal-id')            // zavřít modal
toggleDark()                      // přepínač dark mode
esc(value)                        // každá datová hodnota v HTML (text i atribut)
jsArg(value)                      // datová hodnota jako argument inline handleru
idOk(v) / okRecs(arr, key)        // kontrola ID / klíče záznamů zvenku (sync, import)
// vision-app + _template (sdílený blok, v todo-app vlastní varianty):
openMdEditor(spec)                // textový editor (markdown) — viz „Texty — textový editor“
mdEdSet(key, text)                // hodnota pole otevřeného editoru jako by ji napsal uživatel (testy)
mdViewHtml(text, ph) · mdRender(text)   // text → HTML (escapuje sám; odkazy jen http(s)/mailto)
mdLineAt(event) · mdLinkTapped(event)   // řádek zdroje pod klikem · klik byl na odkaz (pak editor neotvírat)
openItemHistory(spec)             // ⏱ verze jedné položky z revizí gistu
trashWatch([...]) · trashRebase() · openTrash()   // 🗑 koš smazaných
```

---

## Data v HTML — escapování (XSS) — POVINNÉ

Appky skládají HTML ze stringů (`innerHTML`). Data ze syncu / importu jsou **cizí vstup**: gist jde přepsat tokenem, soubor k importu může být upravený. Skript spuštěný v jedné appce dosáhne na data všech (sdílený origin — viz „GitHub Gist sync“), proto tři pravidla, hotová ve všech appkách i v `_template` (`dip-app` má pravidla 1 a 2; místo pravidla 3 má vlastní přísnější normalizéry `numId` / `refId`):

1. **Text i atribut → `esc()`** — `${esc(x.name)}`, `value="${esc(x.val)}"`, `data-id="${esc(x.id)}"`, `id="row-${esc(x.id)}"`. Platí i pro „čísla“ a „data“ z uložených záznamů (trvání, čas události, datum, emoji, pořadí kola…) — z cloudu může přijít cokoli. `esc()` escapuje `& < > " '`. Bez `esc()` smí jen hodnota, kterou appka sama **spočítala** (délka pole, `Math.*`, `+x`) nebo hotový kus HTML složený stejnými pravidly. **Výstup formátovače escapuj taky**, pokud formátovač umí vrátit vstup beze změny — `fmtTime(sec)` v `tea-app` vrací u nečíselného `sec` řetězec `${sec}s` (díra, kterou našel až smoke test); bezpečný je jen formátovač, jehož výstup vždy vznikne výpočtem z čísla (`mmss`, `fmtKg`).
2. **Argument inline handleru → `jsArg()`**, nikdy jinak: `onclick="openItem(${jsArg(e.id)})"`.
   - ❌ `onclick="fn('${id}')"` ani `fn('${esc(id)}')` — atribut se nejdřív HTML-dekóduje a teprve pak parsuje jako JS, takže apostrof (i jako `&#39;`) řetězec ukončí a zbytek běží jako kód
   - ❌ holé `onclick="fn(${id})"` — textové ID se vyhodnotí jako výraz
   - `jsArg(v)` = `esc(JSON.stringify(v))`: číslo zůstane číslem, text je řetězcový literál. Kde funkce čeká vždy řetězec (dřív `'${id}'`), piš `jsArg(String(id))`. Indexy z `.map((x, i) => …)` smí zůstat holé.
   - Totéž platí pro kusy kódu skládané mimo šablonu (`ctx.call()` v `todo-app`, `open` v `tea-app`).
3. **Záznamy zvenku s podivným ID / klíčem se zahodí** — `okRecs(pole, 'id')` před `lwwMerge()` v `autoImportSilent()` i v `parseImportJson()` (v `todo-app` souhrnně `cleanIncoming()`, navíc `idOk` v `mergeWindowRegistry` a `mergeBlocksLww`). `idOk` pustí konečné číslo nebo řetězec do 80 znaků z písmen, číslic, mezery a `_ . : -`. Je to druhá vrstva pro případ, že někde chybí pravidlo 1 nebo 2 — **nenahrazuje je** (vnořená ID a textová pole nekontroluje). Klíče z volného textu (prodejce v `tea-app` = normalizované jméno) se takhle nefiltrují.
   - **Při načtení z localStorage se nefiltruje** (záměrně): zahozený záznam by `reconcileTombstones()` vzal jako smazání a tombstone by ho smazal na všech zařízeních.
   - **Nový generátor ID / klíče** musí dávat hodnoty, které `idOk` pustí — jinak se záznam nikdy nenasynchronizuje (příjemce ho zahodí a zařízení si ho budou přepisovat tam a zpět).

Další místa téže chyby: `err.message` v hlášce (text chyby `JSON.parse` obsahuje kus vstupu → `esc()`), URL z dat v `href` (jen `http(s):` / `mailto:` — `sellerHref` v `tea-app`, `MD_LINK_RE` v `todo-app`, `vision-app` a `_template`), zástupné značky v textu (`mdInline` v `todo-app`, `vision-app` a `_template` parkuje odkazy za znak NUL → NUL ze vstupu se předem zahazuje). Porovnání `el.innerHTML === html` nepoužívej — prohlížeč vrací escapované znaky jinak, než byly zapsány; pamatuj si naposledy zapsaný string.

**Kontrola bez prohlížeče:** po větším zásahu do renderování projdi šablony, jestli každé `${…}` v HTML je `esc(…)` / `jsArg(…)`, literál, spočítané číslo, nebo ověřený kus HTML. `dip-app` má navíc vlastní přísnější normalizéry (`numId` / `refId`) — ty nerozvolňuj.

**Ověřeno** (2026-11-12, headless Chrome + falešný Gist API, 53 načtení, kontrolní běh proti commitu `ca45035` před opravou): s běžnými daty dávají stará i nová verze stejný text, hodnoty polí, atributy i volání všech inline handlerů (rozdíly jen dva, oba záměrné: `vision-app` — zaškrtávátka exportu u textových ID dřív házela chybu, teď fungují; `todo-app` — kurzíva těsně za uvozovkou). S „otrávenými“ daty (textová pole / čísla a data / ID a klíče) se v nové verzi nespustil žádný skript a žádný handler se nerozbil, ve staré ano (kromě `dip-app`, kterou chránily normalizéry). Test pokrývá hlavní seznamy, detail, export / import a pár modalů — ne každý stav appky.

---

## Drag & drop (přeskládání) — VÝCHOZÍ způsob

Když řeknu „přidej drag and drop" / „ať jdou … přetahovat", použij **tenhle** vzor (ne nativní HTML5 `draggable`/`dragstart` — na dotyku nefunguje, ani knihovny z CDN). Funguje na myši, dotyku i peru.

**Princip (proč je plynulý):** během tažení se **NEpřeskupuje DOM** (žádný reflow při každém pohybu). Místo toho se na cílovém řádku ukáže jen **čára-indikátor** (kam položka spadne) a samotné přeřazení datového pole proběhne **až při puštění** → následuje jediný `render`.

**Mechanika (Pointer Events):**
- Jeden delegovaný `pointerdown` listener na kontejneru (přežije `innerHTML` re-render — kontejner se nemění). Init zavolej jednou, idempotentně (`if (container._dndInit) return;`).
- Myš: drag začne až po překročení prahu pohybu (~5px). Dotyk/pero: buď **long-press hold** (~180 ms — když je tažný celý řádek), nebo **hned** (když se tahá za vyhrazený úchyt-grip).
- Řádky mají `data-id`; přeskládává se **podle id**, ne podle indexu. Před změnou `pushUndo()`, po změně `schedSave()` + `render()`.
- Během tažení: tažený řádek dostane `.dragging` (jen `opacity`), cílový `.drag-over-top`/`.drag-over-bottom` (čára přes `box-shadow`, **žádné CSS animace** kvůli e-inku).
- `srcRow.style.pointerEvents='none'` během tažení → `elementFromPoint` vidí řádek pod prstem. Globální `touchmove` s `preventDefault` (`{passive:false}`) dokud `dndActive`, aby tažení nescrollovalo stránku. Úchyt-grip má `touch-action:none`.
- `pointermove`/`pointerup`/`pointercancel` se věší na `document` (capture) při `pointerdown` a odvěšují v `end()`.

**Úchyt vs. celý řádek:** je-li řádek plný editovatelných polí nebo textu, na který se kliká (textarea/input, text otevírající editor — např. bloky ve vision-app), přidej **vyhrazený grip** (`⠿`, 6-dot SVG) a drag spouštěj jen z něj (`e.target.closest('.grip')`); jinak (řádky bez editace — todo-app) může být tažný celý řádek a `pointerdown` ignoruje start na `button, input, textarea, select, a, [contenteditable]`. V `todo-app` to umí sdílený `initDnd(container, onDrop, { grip: '.selector' })` — s gripem navíc dotyk startuje tah **hned** (long-press netřeba, řádek zůstává scrollovatelný a editovatelný). Volitelně `nearest: true` (ukazatel mimo všechny řádky, ale v šířce seznamu → svisle nejbližší řádek) a `onBegin(srcRow)` / `onEnd()` (např. ztlumit řádky, které jedou s taženým); `onDrop` dostane jako 4. argument `{ src, dst, before }` (samotné řádky). Příklad: řádky popisu položky v `todo-app` (`initNoteDnd`, `initChkDnd`) — řádek táhne s sebou, co pod něj patří (`noteGroupEnd`: hlouběji odsazené řádky, seznam hned pod obyčejným řádkem, celá sekce nadpisu); položka seznamu si při puštění hloubku jen „opraví“, když by jinak převzala cizí pod-položky nebo visela pod ničím (`noteReindent`). Při zavření otevřeného řádku pozor: překreslení na `mousedown` odpojí prvek pod ukazatelem a prohlížeč pak `click` vůbec nepošle (`noteViewMouseDown`).

**Šipky ↑/↓ nech** jako spolehlivou alternativu (Boox e-ink: pomalý refresh, tah je nepřesný).

### Scrollování během tažení — POVINNÉ, jinak dnd na mobilu „někdy nefunguje"

Tah blokuje scroll (`touchmove` + `preventDefault`), takže **pustit jde jen na to, co je zrovna vidět** — na telefonu dva tři řádky. Bez následujících tří věcí je cíl mimo obrazovku nedosažitelný a uživatel to hlásí jako „drag and drop nefunguje":

1. **Auto-scroll u okrajů** (`dndScroller(container, onStep)` v `todo-app`): drží-li se ukazatel do ~50 px od horního/dolního okraje, rolovací oblast se posouvá (~16 px/snímek přes `requestAnimationFrame`). Scroller se hledá **nahoru od kontejneru** — první předek s `overflow-y:auto|scroll`, který skutečně přetéká, jinak stránka (na mobilu se stackovaným layoutem roluje stránka, ne panel).
2. **Přepočet cíle v každém snímku rolování.** Na dotyku **nechodí `pointermove`, když prst stojí** — seznam se pod ním roluje, ale indikátor i drop by zůstaly na místě, kde prst přistál. Proto si drag pamatuje poslední `lastX/lastY` a `onStep` callback z `dndScroller` po každém posunu znovu spočítá cíl (`markTarget()`).
3. **Široké drop zóny + fallback na nejbližší cíl.** Kromě řádku musí brát i prázdnou/sbalenou skupinu (v `todo-app` hlavička měsíce v Later), prostor mezi řádky, podhlavičky a mezeru pod posledním řádkem; když ukazatel není na ničem, ale je ve sloupci seznamu, vezmi **svisle nejbližší** cíl (`nearestYm`). Jinak minutí o pár pixelů = tiše se nestane nic.

**Sbalené skupiny spring-loadem:** co není v DOM, na to se nedá pustit (v Later je sbalený každý rok kromě letošního). Podržení taženého prvku nad hlavičkou skupiny ~550 ms ji rozbalí; po překreslení si **znovu vezmi referenci na tažený řádek** (`list.querySelector('[data-idx=…]')`) a vrať mu `.dragging` + `pointerEvents:'none'`, jinak tah dojede „naslepo".

**Referenční implementace:** `todo-app/index.html` → `initDnd()` + `applyDndReorder()` (tažný celý řádek, long-press na dotyku, volitelný grip), `dndScroller()` (auto-scroll), `initLaterDnd()` (přesun mezi měsíci: zóny + spring-load + nejbližší cíl). `vision-app/index.html` → `initBlockDnd()` + `reorderBlocks()` (tažení za grip, dotyk startuje hned). `vision-app` a `_template` mají `initDnd()` + `dndScroller()` z `todo-app` ve sdíleném bloku textového editoru (řádky textu a checklist v dialogu); pro seznamy v panelech šablony zatím nic — portovat na pokyn.

---

## Víceřádková textová pole — VÝCHOZÍ způsob (auto-grow)

Víceřádkové `textarea` se **primárně dělají jako auto-rostoucí** — pole se roztáhne podle obsahu (do rozumného stropu, pak teprve scroll), **nikdy fixní výška se scrollbarem a `resize:vertical`** (na e-inku/mobilu vypadá ošklivě a špatně se čte).

**Vzor (`autoGrow(ta)` ve vision-app):** `ta.style.height='auto'` → změř `scrollHeight` → nastav výšku; nad strop (`~55 % výšky okna`, víc v rozkliknutém panelu) zapni `overflowY:auto`, jinak `hidden`.

**Pasti — NUTNÉ dodržet:**
1. **`flex:0 0 auto` na textarea**, je-li uvnitř sloupcového flex kontejneru. Globální `textarea{flex:1}` jinak nastaví `flex-basis:0` a **inline výšku z autoGrow ignoruje** → pole zkolabuje na ~2 řádky. (Přesně tahle past byla u `.vis-ta` i `.q-block textarea`.) Dál `resize:none; overflow:hidden`.
2. **`autoGrow(this)` volej z `oninput`** a navíc vždy, když se pole **zviditelní** (přepnutí záložky, expand panelu, po načtení dat) — skryté pole má `offsetParent === null` a autoGrow se na něm vyhodnotí na nulu, takže ho po zobrazení znovu „přerosti".

**Referenční implementace:** `vision-app/index.html` → `autoGrow()` (editor průvodce, `.guide-eitem`); pole textového editoru `autoGrowTextarea()` s `data-nocap` (z `todo-app`, ve `vision-app` i `_template`: pole roste celé, scrolluje dialog — jeden posuvník). Delší texty v panelech se dnes ve `vision-app` a `_template` nepíšou do textarea přímo, ale přes textový editor (další sekce).

---

## Texty — textový editor (markdown) — `vision-app`, `_template`

Delší text (ve `vision-app` blok vize, odpověď ve Strengths, pole projektu, obecné poznámky v záložce General; v šabloně poznámka položky) se v panelu **ukazuje vykreslený** (`mdViewHtml` v `.md .md-view .md-click`) a **klik na něj otevře dialog textového editoru** (`openMdEditor`), v němž je otevřený řádek, na který se kliklo (`mdLineAt`). Klik na odkaz v textu otevře odkaz, editor ne (`mdLinkTapped`). Vzor handleru: `onclick="if(!mdLinkTapped(event))openX(${jsArg(id)},'field',mdLineAt(event))"`.

- **Editor = editor popisu položky z `todo-app`**, přenesený celý (sdílený blok ve `vision-app` a `_template`, s todo ho drž v souladu): text vykreslený, klepnutý řádek se změní na svůj markdown (živá editace po řádcích), ⠿ táhne řádek i s tím, co pod něj patří, ▲▼ ×, ↶ restore, ↩ ↪ (vlastní historie dialogu), sbalitelné nadpisy + obsah ≡, ⟨⟩ celý zdroj, záložka Checklist. Lišta **dole** (sticky), v obou appkách stejné ikony: H1 H2 ☑ • B I ↩ ↪ ≡ ⟨⟩ ? (todo má navíc 📌 / all). Enter pokračuje seznamem (checklist, odrážka, `1.` → `2.`; prázdná položka seznam ukončí) — `listCont()`, totéž v `todo-app`. Nápověda `#mdHelpModal` (`openMdHelp`).
- **spec:** `title` (jen když není pole `name`), `kind` (štítek na konci lišty záložek), `fields: [{ key, kind: 'name' | 'md', label, tab, hint, value, placeholder }]` (nejvýš jedno `name` = jeden řádek nahoře: Enter uloží, nebo při prázdném textu skočí do textu; víc polí `md` = víc záložek pojmenovaných `tab`, jinak `label` — každé má vlastní historii, sbalení a režim, Checklist ukazuje naposled vybrané), `focus: { key, line }` (`line` = řádek, který se otevře; prázdný text otevře první řádek), `viewKey` (pod čím si zařízení pamatuje zobrazení textů: ⟨⟩, skrytí hotových, sbalené nadpisy, záložka — v `APP_NAME-text-view`, nesynchronizuje se; bez `viewKey` nic), `onSave(values)` (volá se jen při změně), volitelně `onDelete()` (ptá se sama, vrací `false`, když nesmazala), `actions`, `history()` (tlačítko ⏱ jen když je nastavený gist).
- **Nic se neukládá do „save“** (i Ctrl+S); „cancel“ / Esc se změnami se zeptá, klik vedle dialogu nedělá nic (text se omylem neztratí). Esc nejdřív zavře obsah ≡ / otevřený řádek / editovanou položku checklistu, až pak ruší dialog. Hodnoty jdou do polí přes `.value`, nikdy přes HTML. Rozpracovaná položka checklistu se před uložením zapíše (`mdEdFlushChk`).
- **Uložení = jedna editace:** `pushUndo()`, razítko `mt` jen při skutečné změně, zápis hned (ve `vision-app` `editVision()`: aktivní vize přes živý buffer + `flushEdit()`, jiná vize přes uložený záznam). Když záznam mezitím zmizel (smazaný na jiném zařízení), text se potichu nezahodí (`lostText` → `customAlert` s textem).
- **Nová položka vzniká v editoru** (`addBlock()` → `openBlockEditor(null, …)`); prázdná se nevytvoří.
- Mobil: `meta viewport … interactive-widget=resizes-content` + `--vvh` (`trackVisualViewport`, drží otevřený řádek nad klávesnicí) → modal se vejde nad klávesnici.
- Jednořádková pole, která se píšou pořád (název vize), a editor průvodce ve `vision-app` zůstávají inline.
- Změna v enginu editoru (`startLineEdit`, `noteGroupEnd`, `renderChkList`, …) patří do **obou** míst: `todo-app` (dialog položky, id `itemEdit…` / `ie…`) i sdílený blok (id `mdEd…`, stejné funkce). Sdílený blok nemá části vázané na todo (úkoly bloku, délky, pin).
- Šablona: příklad `openLibItemEditor()` v APP LOGIC (pole name + note) — při kopírování uprav pole podle dat appky a obnov i živý buffer otevřené položky (komentář `APP LOGIC` v `onSave`).

---

## GitHub Gist sync — hotová infrastruktura

Data jedou v jednom **privátním GitHub gistu** (soubor `APP_NAME-sync.json`, obsah = JSON string). Při kopírování šablony stačí:

- Nahradit `APP_NAME` → klíče i jméno sync souboru jsou správné automaticky
- Upravit `payload` v `doCloudUpload()` (ruční výběr) i `buildAutoPayload()` (autosync) pokud app ukládá víc než `items + archive`
- GitHub token (scope `gist`) a Gist ID zadá uživatel přes ⚙ modal — **nikam hardcoded**. Gist ID může nechat prázdné → sync ho při prvním pushi sám založí (`POST`); neexistující/smazané Gist ID se samo zotaví (404 → nový gist)
- **Gist ID je jen hex** (`gistIdOk`, hotové ve všech appkách i v šabloně): hodnota jde do URL požadavku vedle tokenu, takže `../…`, `?…` apod. by s tokenem mířilo na jiný endpoint GitHubu. Hlídá se na vstupu — ⚙ (uložení se odmítne hláškou), 🔗 odkaz (ignoruje se), v `todo-app` i registr oken z hlavního gistu (`mergeWindowRegistry` cizí hodnotu neuloží ani ji nebere jako smazání) — a znovu v `gistUrl()`, které vyhodí chybu s `e.badId` (autosync ji ukáže ve stavové hlášce). **Každou novou cestu, kudy se Gist ID dostane do URL, veď přes `gistUrl()`; nikdy neskládej `GIST_API + '/' + id` ručně.**
- **Ruční upload se před přepsáním zeptá** (`manualUploadOk` v `doCloudUpload`, hotové ve všech appkách i v šabloně): PATCH přepisuje celý soubor, takže si gist těsně před zápisem přečte a **zeptá se** (`customConfirm`, „upload anyway"), když by nahrazoval něco novějšího — gist zapsaný **novější verzí appky** (`schema > APP_SCHEMA`), **novější data**, než má zařízení (`payloadMaxTs(cloud) > payloadMaxTs(buildAutoPayload())` = nejnovější `mt` / `…Mt` / čas tombstonu kdekoli v payloadu), nebo **nečitelný obsah**. Je to otázka, ne zákaz — nahrát starší data jde i záměrně (vrácení cloudu zpět); export modal při „cancel" zůstane otevřený. Bez dotazu: gist bez našeho souboru, 404 (založí se nový) a cloud, který není novější. Nenahraje se nic při 403/429 (+ `pushCooldownUntil`), jiné HTTP chybě a offline. Autosync se neptá nikdy — novější schema odmítá natvrdo (`cloudSchemaAhead`). Porovnání času je hrubé síto: neodhalí, když má zařízení vlastní novější editaci a cloud přitom jiné, starší změny, které zařízení nevidělo. **Výjimka `dip-app`:** novější verze, jiný klíč a nečitelný obsah zůstávají tvrdé odmítnutí (`cloudWriteBlock`), otázka je tam jen na novější data.
- Auto-sync (`☁`) běží na stejné infrastruktuře — rozšíření kolekcí viz „Auto-sync" níže
- **Bezpečný bootstrap (hotový v šabloně, nerozbít):** zapnutí `☁` i nově zadané Gist ID v ⚙ NIKDY nepushují slepě — smažou session flag `APP_NAME-cloud-checked` a zavolají `checkCloudOnStartup()` (pull → merge → až pak push). Přímý `scheduleAutoPush()` by na novém zařízení přepsal gist prázdným lokálním stavem dřív, než se stihla stáhnout cloud data
- 🔗 „odkaz pro nové zařízení" (tlačítko v ⚙ modalu, hotové v šabloně): `copySyncLink()` vygeneruje URL s Gist ID v hashi (`#gid=…&tok=…&as=1`; token jen po potvrzení, `as` = stav autosyncu), `importSyncLink()` ho při startu uloží do slotů a hash hned smaže z adresy i historie (hash se na server neposílá). Běží PŘED `checkCloudOnStartup`. **Odkaz se vždy zeptá** (`customConfirm`), kdykoli by nastavil nebo změnil Gist ID / token — i na zařízení bez nastaveného syncu: cizí odkaz by jinak tiše přesměroval upload (nešifrovaných) dat do cizího gistu a přimíchal cizí data; stačí i cizí token (PATCH do gistu, kam nesmí → 404 → nový gist v cizím účtu). Bez dotazu projde jen odkaz se stejným ID a tokenem. Proto je `importSyncLink` `async` a `checkCloudOnStartup()` se s odkazem v adrese volá až po odpovědi (`importSyncLink().catch(…).then(…)`); bez odkazu startuje hned jako dřív — **nevracej to na synchronní IIFE bez dotazu**. Při kopírování šablony zkontroluj fallback URL v `copySyncLink` (jméno složky app)
- Šablona nese jednorázovou migraci starých `APP_NAME-jsonbin-*` klíčů → `gist-*` sloty (u nově založené app ji můžeš smazat). **Pozor:** JSONBin klíč ≠ GitHub token a Bin ID ≠ Gist ID — migrace jen přesune hodnotu do nového slotu, uživatel ji musí v ⚙ ručně přepsat.

API tvar (GET `…/gists/{id}` → `files['APP_NAME-sync.json'].content`; PATCH = přepis souboru; POST = nový gist) je hotový v `gistGet` / `gistRecord` / `gistWriteInit`.

**End-to-end šifrování (citlivá data):** „secret" gist **není šifrovaný** — kdo zná jeho ID, přečte ho bez přihlášení, a GitHub drží všechny revize navždy. Appka s citlivými (firemními) daty proto do gistu posílá jen šifrovanou obálku: AES-256-GCM přes Web Crypto, náhodný datový klíč zabalený heslem (PBKDF2) i záchranným klíčem (obnova zapomenutého hesla bez serveru), hlavička ověřená jako GCM additional data, každá změna hesla = nový datový klíč, heslo se neukládá, na zařízení jen ne-exportovatelný klíč v IndexedDB, nešifrovaný obsah gistu se nepřijme. Hotové **jen v `dip-app`** (`sealPayload` / `openContent` / `setPassphrase`, popis v `dip-app/CLAUDE.md`) — do `_template` a dalších appek portovat na pokyn. Šifrovaný obsah je při každém uploadu jiný (nové `iv`), takže push beze změny dat by přidal revizi → nutné přeskočení přes `syncedSig`.

**⚠ Sdílený origin = sdílené riziko.** Všechny appky běží na `lordkrabaty.github.io` → sdílejí localStorage, IndexedDB (i šifrovací klíč `dip-app`) a GitHub tokeny. Cizí skript (CDN knihovna) nebo XSS (data v HTML bez `esc()`, data v inline handleru mimo `jsArg()` — viz „Data v HTML“) v **kterékoli** appce tak ohrozí i firemní data v `dip-app`. Před přidáním cizího JS (`<script src>` z CDN i knihovny zkopírované do repa) nebo podobného zásahu v jakékoli appce **upozorni uživatele** a připomeň, že tím se **znovu otevírá přesun `dip-app` na vlastní origin** (odložený 2026-11-18; spouštěče v `dip-app/CLAUDE.md` → „Vlastní origin pro dip-app“, pravidla → „Bezpečnost šifrování“).

---

## Auto-sync (tichý obousměrný LWW) — jak to chci obecně

**Cíl:** přecházet mezi zařízeními a nemyslet na to. Stáhnout při startu, nahrát po editaci, žádné ruční řešení konfliktů.

**Princip:** každá synchronizovaná položka nese `mt` (čas poslední editace, `Date.now()`). Při slučování **vyhrává novější `mt`** (last-write-wins) — **po celých záznamech, ne po jednotlivých polích**.

### Strategie podle entity

| Entita | Klíč | Slučování |
|---|---|---|
| dny / plány / šablony | datum / `id` | **LWW** (novější `mt`) |
| bloky (typy) | `key` | **LWW** (novější `mt`); vestavěný `TASK` nejde smazat, jiné defaulty nejsou |
| inbox | `id` | **LWW** (novější `mt`) |
| vyhodnocení (`evals` v `todo-app`) | `id` | **LWW** (novější `mt`) — text, hodnocení 1–5 (`ratings: { <klíč ukazatele>: n }`), den ukotvení i rozsah od–do cestují jako jeden záznam; záznam bez textu **i** bez hodnocení se nesynchronizuje (a maže se) — test vždy přes `evalHasContent()`, nikdy jen `text.trim()`. Předchůdce `weekNotes` (poznámka na ISO týden) se už nikde nezobrazuje, ale dál se načítá/ukládá/slučuje beze změny, aby starší build nepřišel o data — obsah se jednorázově zmigroval do `evals` (deterministické `id` = `wn-<week key>`, aby dvě zařízení nevytvořila duplikát) |
| údržba (`upkeep` v `todo-app`, záložka Upkeep) | `id` | **LWW** (novější `mt`) — celá položka jako jeden záznam: interval + poslední výměna (`every`/`last`; místo intervalu můžou být dny v měsíci `dom: [12, 26]` — pak nese i přibližné `every` z `upDomEvery()` pro starší buildy, a `every`, které k `dom` nesedí, znamená, že interval změnil starší build → `dom` se zahodí, proto bez zvýšení `APP_SCHEMA`), sklad + den, kdy platil (`stock`/`stockAt`), spotřeba (`use`, odhad skladu = `stock − rychlost × dny od stockAt`), balení, varování, historie `log` (události ↻ / +N / −1 / přepočet skladu — cestuje s položkou, při souběžné editaci na dvou zařízeních vyhraje celá novější položka). `hist` (data výměn pro starší buildy) se odvozuje z `log` a čte se zpátky (↻ ze staršího buildu tak do `log` dojde taky) — **každá úprava, která z `log` výměnu odebere, musí `hist` přepsat přes `upHistOf(log)`**, jinak ji normalizace vrátí; datum `last` je v `log` vždycky jako výměna. Tlačítka ↻ / +N / −1 razítkují `mt`; vlastní undo karty (`upkeepUndoStack`) při obnově razítkuje změněné položky `mt = now`, jinak by je novější verze z cloudu vrátila. Per okno (`WK`), tombstony `up:` |
| archiv | `id` | union (jen doplnit chybějící) — **výjimka `tea-app`: LWW**, archivovaný čaj tam jde dál editovat (favourite, poznámky, název, datum), takže se edit musí přenést; union by tiše nechal starou kopii a zapsal ji zpátky |
| pracovní dny | week key | union (zatím) |
| ukazatele hodnocení (`evalMetrics` v `todo-app`, v `settings`) | — | **LWW celého seznamu** (jeden `mt` na `{ list, mt }`, bez tombstonů — odebrání = novější seznam). Do payloadu jde až po první úpravě (`mt > 0`); ukazatel drží `key` i přes přejmenování, odebraný jen zmizí z nabídky, hodnoty v `evals` zůstávají |
| pořadí typů bloků (`blockTypeOrder`) | — | **nesynchronizuje se** (kosmetické) |
| zobrazení popisu položky v `todo-app` (⟨⟩ zdroj, skrýt hotové, záložka Text/Checklist, sbalené nadpisy `fold` — klíč = úroveň + text nadpisu + pořadí shodných) | `i:<id>` / `r:<recurId>` | **nesynchronizuje se** (kosmetické, jen `todo-app-v1-item-view` v localStorage) — na položce by přepnutí záložky razítkovalo `mt` celého dne a LWW by mohlo přebít skutečnou editaci z jiného zařízení. Totéž v textovém editoru `vision-app` / `_template` (`APP_NAME-text-view`, klíč `viewKey|pole`) |
| připnutí položky do hlavičky v `todo-app` (`pin: { all, at }` na položce inboxu / Later / dne) | — | **synchronizuje se s položkou** (součást jejího obsahu → inbox LWW po položce, den/měsíc LWW celého záznamu; pin je vědomá a vzácná akce, ne kosmetika). Kopie (duplikát, šablona, plán) pin nedědí. `all` = vidět ve všech oknech: cizí okna se čtou přímo z jejich localStorage a klik otevře detail **v aktuálním okně, bez přepnutí** (`openForeignPin` + `FXCTX`). Záznam (položka inboxu / měsíc / den) se před otevřením dotáhne z gistu cizího okna (`foreignPull` — lokální kopie je jen tak čerstvá jako poslední návštěva okna), uložení ho zapíše do localStorage toho okna a samostatně patchne **jen ten záznam** do jeho gistu (`foreignPush`: GET → LWW po záznamu → PATCH, zbytek gistu beze změny; co neprojde, odejde s vlastním syncem okna při jeho otevření). Tombstony/baseline cizího okna se nedotýká — detail proto záznam nepřidá, nesmaže ani nepřesune: smazat, přesunout, pravidlo opakování a typ bloku jen ve vlastním okně (tlačítko ↗ v detailu) |
| značka „⧉ copy as text“ ve `workout-app` (`copyMarks`, volba „new since copy“ v logu a body) | druh (`log` / `body`) | **LWW po druhu** (`mt` = čas kopírování). Obsah = **ID záznamů**, které poslední kopírování pokrylo, ne čas — „nové“ je, co v seznamu chybí, takže záznam, který se z druhého zařízení dosynchronizuje až po kopírování, je pořád nový. Úprava už zkopírovaného záznamu nový záznam nedělá (přejmenování cviku razítkuje `mt` u mnoha záznamů logu). Při kopírování se k ID tohoto zařízení přidají ID z předchozí značky, která tu ještě nejsou (do měsíce od vzniku), aby LWW nezahodilo, co pokrylo druhé zařízení. Značku posune jen kopírování, které vzalo vše až do teď (ne s hledáním, ▤ ani s rozsahem body končícím v minulosti). Zvolený rozsah (`workout-copy-range`) se **nesynchronizuje** |

Mazání = **tombstones** `{ "<ns>:<id>": deletedAtTs }`. Konflikt edit-vs-delete řeší čas: pozdější akce vyhrává (editace po smazání = vzkříšení).

### Pasti — NUTNÉ dodržet (jinak ztráta dat / nesynchronizuje se)

1. **`mt` razítkuj JEN při skutečné změně obsahu.** Razítkovat naslepo = prázdné přeuložení přebije novější verzi z druhého zařízení. Před razítkem porovnej `JSON.stringify` starého a nového obsahu.
2. **`mt` musí být v podpisu stavu (`sigOf`).** Jinak se editace (stejné `id`/datum/`key`) nedetekuje a merge se nespustí — změna se jen nahraje, ale nestáhne. Platí i pro entity uvnitř `settings` (bloky) — bez nich v podpisu se nesynchronizují.
3. **Živý buffer (`items`) nesmí sdílet referenci s uloženým záznamem.** `applySessionData()` dělá hlubokou kopii; sdílení reference rozbije detekci změny (`mt`).
4. **Editaci aktivního záznamu flushni do úložiště i bez přepnutí.** `schedSave()` volá `autoSavePlanDay()`, aby se změna nasynchronizovala i když uživatel jen zavře appku.
5. **Po mergi obnov živý buffer aktivního záznamu** z čerstvě sloučeného stavu — jinak ho příští flush přepíše starou verzí.
6. **Merge nesmí spustit push/reconcile** — po dobu slučování `applyingRemote = true` (žádná rekurze přes obalené save-funkce).
7. **Async cloud odpověď ulož jen do okna, pro které se stahovala** (jen u app s víc okny dne / per-okno `WK()` namespace). `silentPull()` i `checkCloudOnStartup()` si vezmou `gistId` synchronně, ale `await gistGet()` trvá — když mezitím uživatel překlikne okno, `autoImportSilent()` by sloučil stažená data do globálů (`library`/`weekDays`/…) a `saveLibrary()`/`saveWeek()` je uloží do `WK()` **aktuálního** okna → data jednoho okna přepíšou druhé. Zachyť `const winAtStart = activeWin;` na začátku a před aplikací dej `if (activeWin !== winAtStart) return;`. Registr oken (`mergeWindowRegistry`) je globální → ten slučuj **před** kontrolou. Push (`doAutoPush`/`doCloudUpload`) řešit netřeba — `gistId` i `payload` bere synchronně pohromadě, takže je vždy konzistentní. *(Výjimka: `doAutoPush` dnes umí před pushem await-nout dopull — pak si po awaitu musí `activeWin !== winAtStart` zkontrolovat taky, viz past 8.)*
8. **Read-before-overwrite: nikdy nepushuj na základě starého čtení.** PATCH přepisuje celý soubor gistu (GitHub neslučuje na serveru) → payload postavený nad zastaralým stavem tiše smaže vše, co mezitím nahrála jiná zařízení. Dvě vrstvy: (a) **brána pull-before-push** (`initialPullDone`) se otevře **jen po úspěšném čtení cloudu** — selhaný pull (offline, 403 rate limit, 5xx, nečitelný/truncated obsah, mezitím přepnuté okno) musí bránu nechat ZAVŘENOU a smazat session flag `…cloud-checked::<win>`, aby to příští focus/interval pull zkusil znovu; `404` je výjimka (gist smazaný → není co chránit, push ho založí znovu). (b) **stáří čtení** — `lastPullOkTs` per okno; když je poslední úspěšné čtení starší než `PUSH_PULL_MAX_AGE` (2 min), `doAutoPush` si nejdřív `await silentPull(true)` (dopull + merge) a teprve pak staví payload; když ani ten pull neprojde, push se odloží (`pushDeferred`). Bez (b) appka nechaná přes den v pozadí (nic nepulluje, dokud není vidět) při první editaci přepíše gist ranním snapshotem.
9. **Registr oken je jen v hlavním gistu → ve vedlejším okně ho dopullni zvlášť** (`ensureRegistryFresh`). Zařízení, které nastartuje rovnou ve vedlejším okně, jinak nikdy neuvidí registr; pokud mu chybí Gist ID toho okna, `checkCloudOnStartup` spadne do větve „okno nemá gist" → **založí NOVÝ gist** z lokálních (starých) dat a orazítkuje do registru novější `binIdMt` → ostatní zařízení se přepnou na něj a skutečný gist okna (s daty z druhého PC) osiří = „data zmizela". Než prohlásíš, že okno gist nemá, přečti registr z `todo-app-gist-id` (hlavní gist) a zkus ID dohledat.
10. **Při přepnutí okna nereconcileuj nad rozpracovaným stavem.** `activateWindow()` přebírá tombstones/baseline nového okna hned na začátku, ale kolekce (`library`, `weekDays`, `evals`, …) vyměňuje postupně — mezitím jsou globály MIX obou oken. Jakýkoliv save v té mezeře (typicky migrace v loaderu) by porovnal baseline nového okna s daty starého a **otombstonoval vše, co v tom druhém okně není** (`wd:`/`wp:`/`ev:`/`inb:` klíče mají stejný tvar napříč okny) → push to smaže na všech zařízeních. Drž po dobu výměny příznak (`windowLoading`), který hook `autoSyncOnSave()` vyřadí, a po dokončení loadů zavolej reconcile jednou explicitně.
11. **Čtení gistu nikdy z cache prohlížeče.** GitHub posílá `Cache-Control: max-age=60`, takže `fetch` bez `cache:'no-cache'` vrátí až minutu starou kopii — pull po pushi z druhého zařízení nic nového nevidí a čtení před pushem sloučí starý stav. Každý GET gistu veď přes `gistGet()` (má `cache:'no-cache'`: revalidace přes ETag, nezměněný gist = 304, který se do rate limitu nepočítá).
12. **Po pullu pushuj jen to, co cloud nemá** — `localSig() !== cloudSig(record)` až **po** mergi (`dip-app`: `syncedSig`). Push „pro jistotu“ po každém pullu přepíše gist tím, co se právě přečetlo, a smaže změnu, kterou druhé zařízení nahrálo během těch pár sekund; uvidí ji až po jeho dalším syncu (typicky „general poznámka se na druhém zařízení nezmění“).

### Pořadí položek uvnitř záznamu
Pořadí (sekvence úkolů/bloků ve dni) je **součást obsahu** — přenáší se celé a atomicky, nikdy se neslučuje po položkách ani nepřerovnává. Přeuspořádání = editace → razítkne `mt` → propíše se.

### Migrace
Stará data mají `mt = 0`. LWW při `0 vs 0` **nepřepisuje** (jen doplní chybějící) a baseline se nerazítkuje → žádná ztráta při prvním spuštění. První skutečná editace nastaví `mt` a od té chvíle vyhrává novější verze.

### Dopředná kompatibilita (verze schématu) — POVINNÉ při změně tvaru dat

Cíl: staré zařízení (stará cache appky), zapnuté po dlouhé době, **nesmí ztratit ani přepsat** novější data v cloudu. Dvě vrstvy, hotové v `_template`, `todo-app` i `tea-app` (nová app je tedy zdědí):

1. **Preserve-unknown v normalizérech.** Každý normalizér (`normItem`, `normLaterBucket`, `normRecur`, …) **nejdřív rozprostře původní objekt** (`{ ...it, …známá pole }`), takže pole, která přidala novější verze, **přežijí round-trip** přes starší klient místo aby je strhnul. Tím jsou *aditivní* změny (přidání pole) bezztrátové napříč verzemi. **Nikdy nepiš normalizér jako čistý whitelist** (`return { id:…, text:… }`) — to je přesně past, co zahodí cizí novější pole. *(tea-app slučuje identitou `c=>c` a archiv ukládá celé objekty → preserve-unknown splňuje automaticky.)*

2. **Guard verze schématu.** Konstanta `APP_SCHEMA` (integer, per-app vlastní počítadlo). Payload nese `schema: APP_SCHEMA` (autosync `buildAutoPayload` i ruční export/upload). Při pullu (`checkCloudOnStartup` i `silentPull`) zavolej `checkCloudSchema(record)`: když `record.schema > APP_SCHEMA`, nastaví `cloudSchemaAhead = true` → `doAutoPush()` se **odmítne** (starý build nesmí přepsat novější cloud), tlačítko `☁` zšedne na `⚠`, status hláška + jednorázový `customAlert` vyzve k reloadu. Čtení/merge běží dál (bezpečné díky preserve-unknown), pozastavený je jen upload. `schema` je metadata **mimo `sigOf`** (neovlivňuje merge).

**`APP_SCHEMA` zvyš** vždy, když uděláš změnu tvaru dat, kterou by starší klient neuměl plně reprezentovat (hlavně strukturální/breaking; čistě aditivní pole zvládne preserve-unknown samo). Guard chrání přechody **od verze, kde je nasazený, dál** — prastarou cache bez guardu zpětně neochrání.

**Stav:** základ je v `_template/index.html` (LWW pro `library`, append-only pro `archive`, tombstones, `lwwMerge`, `autoImportSilent`, `sigOf`, `☁` tlačítko, bezpečný bootstrap pull→merge→push, 🔗 sync odkaz pro nové zařízení, **forward-compat guard** `APP_SCHEMA` + `checkCloudSchema` — viz výše). Rozšiřovací body jsou označené `// APP LOGIC` — při přidání kolekce uprav: `currentKeySet()`, `buildAutoPayload()`, `autoImportSilent()`, `sigOf()`, `applyTombstones()` (jen append-only), seznam obalených save-funkcí a u object-map (bloky) přidej vlastní `mergeBlocksLww`. **Plný příklad se všemi typy kolekcí:** `todo-app/index.html` (dny, plány, šablony, inbox = LWW; bloky = LWW object-mapa; archiv = union). Ochrany z pastí 8–10 (brána jen po úspěšném pullu, dopull při zastaralém čtení, registr pro vedlejší okna, `windowLoading`) jsou úplné v `todo-app`. Past 8 bez oken mají `_template`, `workout-app`, `tea-app` a `vision-app` (`lastPullOkTs` + `pushDeferred`: první push po načtení stránky a každý push nad čtením starším než 30 s si cloud nejdřív přečte a sloučí; `PUSH_PULL_MAX_AGE` je 30 s i v `todo-app`), `dip-app` čte a slučuje před **každým** uploadem (`pullAndMerge`). Pasti 11 a 12 dodržují všechny appky; navíc ve všech autosync pulluje při **každém** načtení stránky (session flag `…cloud-checked` hlídá jen nabídku ručního importu), čekající push odejde hned při skrytí stránky a pull běží nejvýš jednou za 10 s (přeskočený pokus okno nespotřebuje, při rate limitu se nečte).

### Regresní test syncu (`tests/sync/`) — po každém zásahu do syncu

`py tests/sync/sync_test.py` (~2 min, všechny appky; `workout tea` = jen některé, `-v` = průběh) — falešný GitHub Gist API (s GitHubovými hlavičkami `ETag` + `Cache-Control: max-age=60`) a dva headless Chromy jako dvě zařízení: založení gistu, připojení, čerstvé čtení (ne z HTTP cache), žádný push po pullu bez lokální změny, pull po F5, čtení před pushem nad zastaralým stavem, push při skrytí stránky, tombstone, 403 na čtení, novější `schema` v cloudu. Popis a rozšíření: `tests/sync/README.md`.

- **Kdy:** sám, bez vyzvání, po každé změně sync kódu (sync IIFE s `GIST_API`, merge / `sigOf` / tombstony / payload, obalené save-funkce, start appky) — před commitem musí být zelený. Výjimka z pravidla „smoke testy jen na pokyn“.
- **Oprava chyby syncu = nová kontrola** v `story()` + důkaz, že bez opravy selže: `--rev <commit před opravou>` nebo `--mutate "OLD=>NEW"` (vyndá opravu z aktuálního kódu). Zelený běh bez kontrolního běhu nic nedokazuje.
- Test jede přes kolekci `library` / `saveLibrary()`; přejmenování nebo nová appka se syncem → uprav `APPS` v `sync_test.py`.
- **Proč na tom záleží:** Chrome drží odpověď GitHubu 60 s v cache i přes F5 a vlastní PATCH ji zneplatní — starý „push po každém pullu“ tak cache chybu maskoval a projevila se až po jeho odstranění (bez `cache:'no-cache'` padne 48 z 84 kontrol).

---

## Version history (Gist revize) — obnova

GitHub gist drží historii revizí (každý push = revize). Tlačítko „⏱ version history" (řádek `gistHistoryRow` v ⚙ modalu) otevře seznam revizí a umožní obnovu.

**UX (plná verze v `todo-app` i `tea-app`; základní prohlížení + filtr + šetrné dotahování i v `_template` a `vision-app`):**
- Seznam revizí ukazuje datum, **název zařízení** (z `payload.device`) a v todo/tea i **souhrn obsahu** (počty kolekcí, `revSummary()`) u každé revize. Metadata se dotahují **šetrně** (viz „Rate limit" níže): **2 workery**, rozestup ~150 ms mezi requesty, **cache per `version`** v `gistRevCache` (reopen/filtr už nefetchuje), a **zastav při 403/429** (`historyRateLimited`).
- **Filtr podle zařízení** (`ghDevFilter` / `ghFilterDev` + `#ghDevFilterRow`) — dropdown se objeví až při ≥2 zařízeních; vybere se zařízení a seznam se profiltruje (typicky „chci vidět verzi z druhého zařízení"). Seznam revizí (`history[]`) se tím nezkracuje — filtr jen skrývá řádky.
- **preview** = otevře revizi v import modalu jako náhled; apply = běžný import (LWW / name-dedup), nedestruktivní.
- **restore** = otevře stejný náhled se zaškrtáváním po kolekcích/položkách, ale ve **force režimu** (`importForceRestore = true`): vybrané položky **přepíšou** lokální záznam se stejným `id` i když jsou starší (skutečný rollback) a razítkují se `mt = Date.now()`, takže se vrácený stav prosadí i na ostatní zařízení přes sync.

**Proč force, ne merge:** prostý LWW merge (`autoImportSilent`) starou verzi nikdy neprosadí — novější lokální `mt` vyhraje a tombstony blokují smazané položky. „Restore" by tak byl bez efektu pro cokoliv lokálně změněného/smazaného (typicky inbox, recurrences). Force overwrite + `mt = now` je jediný způsob, jak rollback skutečně proběhne a rozšíří se.

**Pasti:**
- `importForceRestore` resetuj na `false` v `openImportModal()` (preview ho nesmí zdědit) a nastav `true` až PO jeho zavolání v `gistHistoryRestore()`.
- Po přepisu obnov živý buffer aktivního záznamu (`refreshActiveFromLibrary()` / `applySessionData()`), jinak ho příští flush přepíše starou verzí.
- Tombstony smazaných položek se po restore samy uvolní přes save-hook (`reconcileTombstones` je smaže, protože položky zase existují) → resurrection funguje.

**Mapování force-overwrite je per-app:** `todo-app` přes společný `importRecordWins()`/`importStamp()` (ve force režimu vrací vždy `true` / `now`); `tea-app` přes vlastní `doRestoreImport()` (overwrite by id — jeho běžný import jinak jede přes name-dedup + merge akce, ne LWW); `dip-app` přes běžný `doImport()`, který tam nahrazuje podle `id` a razítkuje `mt = now` vždy — restore režim (`importForceRestore`) mění jen nadpis, nápovědu a hlášku, shodné záznamy se nerazítkují (`sameRec`). `_template` má prohlížení + preview + filtr, ale **force-restore mapování zatím ne** — portovat na pokyn.

### Historie položky a koš smazaných (`todo-app`, `vision-app`, `_template`)

Body níže popisují `todo-app`. `vision-app` a `_template` mají totéž jako **sdílený blok** (stejný kód v obou, liší se jen `LOCAL_DB` a texty) s háčky v APP LOGIC:
- **⏱ historie** = obecné `openItemHistory(spec)`: `keyOf(rec)` → `{ ok, present, rmt, sig, item }` (rmt = `mt` záznamu, který položku drží; sig = `canonJson` obsahu), `nowSig`, `line` / `summary` / `body` / `diff`, `restore(item)` (obyčejná editace, razítkuje), `onClose` (vrátí se tam, odkud se otevřela — editor). Otevírá se tlačítkem ⏱ v textovém editoru. Volitelné **`sigSpan`**: úsek nejvýš tolika revizí se přeskočí nečtený i při jiném `rmt`, když text na obou koncích sedí — `vision-app` (24), protože vize je jeden synchronizovaný záznam a její `mt` se mění skoro s každým uploadem (bez toho se čte skoro každá revize). Cena: verze, která žila kratší dobu a pak se vrátila přesně zpět (A → B → A), se může přehlédnout. V šabloně je položka sama záznamem → `sigSpan` netřeba.
- **🗑 koš:** po `init()` `trashWatch(['saveLibrary', 'saveArchive'])` (obalí save-funkce sledovaných kolekcí) + `trashRebase()`; háčky `trashSnapshot()` (Map klíč → `{ kind, key, pos, parent, keep, item }` — `parent` = část záznamu odchází s ním, `keep:false` = prázdné, neukládat), `trashPutBack(entry)`, `trashPlace` / `trashLine` / `trashSummary` / `trashBody`. Vrácení = obyčejná editace s `mt = now` (projde přes tombstone); obsazené `id` → kopie s novým `id`; archiv v šabloně vrací vždy s novým `id` (append-only union + tombstone by staré `id` zase smazal). `vision-app` hlídá vize, jejich bloky a projekty a uložené verze.
- **Sync IIFE** exportuje `window.revHistoryReady` / `revCommitsPage` / `revLoad` / `syncApplyingRemote`; `autoImportSilent` na začátku volá `flushPendingSave()` (čekající debounced uložení by jinak po mergi vrátilo živý buffer na starý stav) a `trashFlush()`. IndexedDB `<app>-local` (`vision-local`, `APP_NAME-local`).

- **⏱ history v detailu položky** (Inbox, den, Later, záznam v Done; ne cizí okno, šablona ani stand-in) = verze **jedné položky** z revizí gistu aktivního okna — nic se kvůli tomu neukládá ani nesynchronizuje navíc. Revize se půlí (`ihRun`): kde má záznam držící položku na obou koncích úseku **stejné `mt`** (položka inboxu: její vlastní `mt` + jejích úkolů; den / plán / měsíc: `mt` záznamu), úsek se přeskočí nečtený. Proto **každá změna záznamu musí razítkovat `mt`** (to už vyžaduje LWW) — cesta, která by obsah změnila bez razítka, by v historii položky tiše chyběla. Verze = obsah po `normItem` bez `id` / `mt` / `pin` (`ihSig`, klíče seřazené), blok nese i své úkoly. Restore (`ihApplyVersion`) je obyčejná editace přes `ctx` (razítkuje, synchronizuje se); `id`, místo v bloku, `recurId` a pin zůstávají současné.
- **Revize v IndexedDB** (`todo-app-local` → `revs`, gzip, max. `REV_CACHE_MAX`): revize se nemění, takže se z GitHubu čte jednou (`loadRevision` v sync IIFE — používá ji i ⏱ version history). Obsah gistu nad 1 MB (`truncated`) se dočítá přes `raw_url`, useknutý text se nikdy nevrátí ani neuloží (`gistFileText`).
- **🗑 koš** (hlavička; IndexedDB `todo-app-local` → `trash`, jen toto zařízení, per okno, 60 dní / 300 položek): porovnání, ne háčky na každé mazání — po uložení inboxu / dnů / Later (`saveInbox` / `saveWeek` / `saveLater` jsou obalené) se položky, které zmizely **všude** (podle `id`), uloží s místem, odkud zmizely; blok jako jedna položka se svými úkoly. Smazání přijaté syncem se označí „removed by sync“ (`window.syncApplyingRemote`). Plány a šablony se nehlídají (jsou to kopie).
- **Pasti koše:** přesun přes `→ … .del` dává kopii nové `id` → zdroje se přeskočí (`_trashSkip` v `deleteSentSources`); jiný nový přesun s novým `id` musí udělat totéž, jinak skončí v koši jako smazaný. Před výměnou okna `trashFlush()` (poslední smazání patří do koše odcházejícího okna) a po načtení `trashRebase()` — nový kód, který přepíná okno nebo hromadně mění kolekce mimo `activateWindow`, musí baseline taky přenastavit, jinak se vše, co „zmizelo“, uloží do koše. Před slučováním syncu se čekající porovnání provede hned (`trashFlush` v `autoImportSilent`), aby místní smazání nedostalo štítek „by sync“.
- Test: krok „item history / deleted items“ (todo) a „text history / deleted items“ (vision, template) v `tests/sync/sync_test.py`.

---

## Rate limit (GitHub API) — šetrnost a backoff

GitHub limit je **na celý účet/token**, sdílený všemi appkami i zařízeními. Dva druhy: **primární** 5000 req/hod (s tokenem; anonymně jen 60 → pozor, `api.github.com/rate_limit` v prohlížeči bez `Authorization` hlavičky ukazuje ten anonymní 60, ne tvůj), a **sekundární** (nárazová ochrana proti shluku zápisů) — vrací **403/429 i když primární kvóta zbývá**. Sekundární je ten, co se snadno klepne.

**Dvě obrany (hotové, nerozbít):**
1. **Autosync push backoff** (`pushCooldownUntil`): při 403/429 z pushe si appka přečte `Retry-After` / `X-RateLimit-Reset` (jinak 60 s) a **pozastaví push do té doby** — jediný naplánovaný pokus, `scheduleAutoPush()` cooldown respektuje. Úspěšný push cooldown vynuluje. **Bez tohohle appka retryem každé 4 s drží sekundární limit nahozený a sync se nikdy nechytne.**
2. **Šetrné version-history dotahování** (viz výše): 2 workery + rozestup + cache + stop na 403/429. Původních 5 paralelních bez rozestupu = burst až `HISTORY_MAX` GETů → spolehlivě klepne sekundární limit (typicky po otevření historie během čilého editování).

**Past:** nikdy nehamerij GitHub v retry-smyčce. Jakýkoli nový opakovaný fetch (pull, metadata, upload) musí na 403/429 **couvnout** (respektovat reset/Retry-After), ne zkoušet dál. Data se nikdy neztratí — limit se sám uvolní (primární do hodiny, sekundární do pár minut), jakmile appka přestane spamovat.

---

## Responsive layout (hotový v šabloně)

| Breakpoint | Layout |
|---|---|
| > 1020px | 3 sloupce `(210px / 1fr / 440px)` |
| ≤ 1020px | 2 sloupce, `panel-notes` jde pod |
| ≤ 820px | 1 sloupec, vše stacked |
| ≤ 400px | `setup-grid` přejde na 1 sloupec |

Nikdy horizontální scroll. Tlačítko ☰ skryje `library-panel`.

**Past — useknuté panely vpravo na mobilu (`min-width:0`):** panely jsou grid-items a ty mají defaultně `min-width:auto`, takže se **nezmenší pod šířku svého nejširšího nezalomitelného obsahu**. Jediný `white-space:nowrap` nadpis (např. dlouhý `card-title-text`) tak roztáhne panel nad šířku obrazovky a `overflow-x:clip` zbytek **uřízne vpravo** (na mobilu i při minimálním zoomu). **Proto musí mít `.library-panel`, `.main-panel`, `.notes-panel` (a flex-karty co je vyplňují, např. `.lib-card`) `min-width:0`** — pak se panel smrští na šířku sloupce a `card-title-text` se zkrátí tečkami (`text-overflow:ellipsis`). Stejné pravidlo platí pro každý nový flex/grid kontejner s nezalomitelným obsahem: dej dítěti `min-width:0`. (Opraveno v `_template`, `vision-app`.)

---

## Hardware uživatele

- Windows 11 PC (práce + domov)
- Redmi Note 15 5G (Android 14)
- Onyx Boox Note Air2 Plus (e-ink, pomalý refresh)
- Rotoped BH i.Spada 2 Racing **H9356I** (bez FTMS) — konzole od Pafers, hlásí se jako `PAFERS_1B02B2`, **BLE s vlastní službou** `72d70001-…` (ne FTMS, ne sériový SPP — Web Serial ho nenajde) → v `workout-app` přes **Web Bluetooth**; protokol podle QZ `src/devices/pafersbike`

Vše musí být použitelné na všech třech bez nutnosti zoomu nebo horizontálního scrollu.

## Browser pro preview a testy

Při otevírání URL, spouštění preview nebo jakémkoliv příkazu vyžadujícím prohlížeč vždy použij **Chrome**, nikdy Edge ani msedge.

- PowerShell: `Start-Process "chrome" -ArgumentList "<url>"`
- CMD / batch: `start chrome <url>`
- Přímá cesta: `& "C:\Program Files\Google\Chrome\Application\chrome.exe" "<url>"`

## Testování v prohlížeči

- NIKDY nepoužívej `Stop-Process -Force` na `chrome.exe` — zabilo by PWA aplikace
- Pro testy vždy spouštěj Chrome s odděleným profilem: `--user-data-dir="C:\Temp\claude-test-profile"`
- Pro zavření testovacího Chrome použij `taskkill` s konkrétním PID, ne název procesu

## Prostředí a nástroje

- Node.js není nainstalován — nepouštěj syntax check přes `node`
- Prohlížeč pro headless testy: Chrome (`C:\Program Files\Google\Chrome\Application\chrome.exe`)
- Edge není funkční — nikdy nepoužívej msedge
- Smoke testy přes headless Chrome jsou volitelné — spusť je pouze pokud o to výslovně požádám. **Výjimka:** regresní test syncu (`tests/sync/`) po zásahu do sync kódu — viz „Regresní test syncu"
- PowerShell je dostupný, ale preferuj přímé souborové operace kde to jde

### Víceřádkové zprávy commitu — syntaxe podle shellu, ve kterém příkaz běží

Jsou k dispozici **dva různé shelly** a každý má jinou syntaxi pro víceřádkový text:

| Shell | Víceřádková zpráva |
|---|---|
| **Bash tool** (Git Bash, POSIX sh) | heredoc do souboru + `git commit -F soubor` (viz níže) |
| **PowerShell tool** | here-string `git commit -m @'` … `'@` (zavírací `'@` musí být na sloupci 0) |

❌ **Nikdy nemíchej** — PowerShell here-string `@'…'@` poslaný do Bash toolu se **nevyhodnotí jako syntaxe**: sh vezme `@` jako obyčejný znak a `'…'` jako běžný uvozovkový řetězec, takže do zprávy propadne `@` jako **první řádek (subject)** a druhé `@` na konci. Commit projde bez chyby — všimneš si toho až v `git log --oneline`, kde je subject `@`. (Stalo se 2026-09-24, oprava vyžadovala `--amend` + force push.)

**Bezpečný postup v Bash toolu:**
```sh
cat > "$TEMP/cmsg.txt" <<'MSG'
feat(app): subject

Tělo zprávy.

Co-Authored-By: …
MSG
git commit -F "$TEMP/cmsg.txt"
```
Po každém commitu zkontroluj `git log --oneline -1` — subject musí začínat typem změny (`feat`/`fix`/…), ne interpunkcí.


---

## Zákazy

- ❌ Hardcoded barvy (`#fff`, `#000`, `rgba(...)`) — výhradně CSS proměnné
- ❌ `alert()` / `confirm()` — používej `customAlert()` / `customConfirm()`
- ❌ Inline styly mimo nutné výjimky (`display:none`, konkrétní px rozměry)
- ❌ npm nebo build pipeline — pouze CDN nebo čisté JS
- ❌ CSS animace a přechody (e-ink displej)
- ❌ Reimplementace komponent a funkcí které jsou hotové v šabloně
- ❌ Data v HTML bez `esc()`, data v inline handleru jinak než přes `jsArg()` (viz „Data v HTML“)