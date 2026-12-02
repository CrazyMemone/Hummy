# Hummy · Sous-chef AI

Demo funzionante di un agente AI **voice-first** per cucine professionali: **RAG sulle ricette**, **tool calling** su timer e step, **Deepgram streaming**, **push-to-talk** e **timeline di produzione realtime**.

L'interfaccia è divisa come richiesto dal tech stack: a sinistra la chat con l'agente, a destra la timeline degli step della ricetta con lo step corrente evidenziato. Tema scuro e chiaro sono entrambi disponibili.

![Dashboard Hummy](docs/dashboard.png)

> Tema chiaro: `docs/dashboard-light.png`

---

## Cosa dimostra

- **Domande operative** su tempi, quantità, procedure, ingredienti, macchinari e lotti, con risposta fondata sulla knowledge base (R04 — Grain Salad).
- **Azioni reali sul database**: avvio/stop/pausa/ripresa/reset timer, correzione del timer, completamento o salto step, ritorno allo step precedente, riavvio completo dell’esecuzione, note operative, salvataggio nuova versione, calcolo medie, scaling quantità, sync Google Sheets.
- **Timeline live**: lo step corrente si espande, il timer scorre ogni secondo, gli stati passano da `pending` a `current`/`paused` a `completed`/`skipped`.
- **Voce**: pulsante/tasto push-to-talk **toggle** (`F8` di default) con **Deepgram streaming** (PCM 16 kHz) e invio automatico alla seconda pressione; Web Speech API e input testuale come fallback.
- **Realtime**: WebSocket FastAPI con eventi agent/timeline; polling di sicurezza ogni 8 secondi.
- **Fallback deterministico**: se il modello non risponde, le azioni demo principali funzionano comunque.
- **RAG su Supabase**: embedding reali in `public.embeddings` (pgvector), retrieval ibrido con fallback cosine/lexical.
- **Tema chiaro/scuro** su tutta l’interfaccia, con preferenza persistita.
- **Controlli manuali** su ogni step: pausa, ripresa, reset, ±1 minuto, skip, undo dello step precedente.

---

## Performance e reattività

- **Fast path deterministico** per comandi espliciti (“avvia”, “ferma”, “pausa”, “aggiungi 2 minuti”, “salta”, “sincronizza”): esegue il tool e risponde con la conferma già pronta, senza una seconda chiamata LLM. Il modello resta nel loop per domande, ambiguità e conferme.
- **Info mode**: per domande pure, il backend fa un pre-retrieval, riduce il set di tool e chiede una risposta in una sola chiamata.
- **Cache RAG** (120 s) su query/embedding: le domande ripetute durante il pitch non ripagano embedding e ricerca.
- **Bundle parallelo**: ricetta, step, substep, timer, messaggi e piano vengono caricati con query concorrenti; le risposte read-only non ricostruiscono il bundle.
- **Focus-first UI**: i controlli primari del lavoro corrente stanno nella card in alto; la timeline sotto è visualizzazione. Rimossi i pulsanti duplicati su substep e card step.
- **Timer layout a griglia**: il cronometro non può più sovrapporsi ai pulsanti pausa/avvia, anche a larghezze ridotte.
- **STT più affidabile**: buffer dei primi campioni durante l’handshake Deepgram, chunk audio ~60 ms, flush della coda prima del `finalize` e `utterance_end_ms` per chiudere le frasi senza tagliare le ultime sillabe.

Latenze tipiche osservate in demo: **~2–3 s** per un comando operativo esplicito, **~4–6 s** per una domanda informativa (più rapida dalla seconda volta grazie alla cache).

---

## Stack

| Layer | Tecnologia |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, Zustand, next-themes, lucide-react |
| Backend | FastAPI, Python 3.12, httpx, Pydantic |
| Database | Supabase Postgres, schema `public`, estensione `pgvector` |
| Agente | Loop custom di tool calling (OpenAI-compatible), DeepSeek V4.1 Flash via **OpenCode Go** |
| Embedding | `text-embedding-3-small` via OpenCode Go (1536 dim) |
| RAG | pgvector + fallback cosine in Python + fallback lessicale |
| Realtime | WebSocket nativo FastAPI (opzione A del tech stack) |
| Voce | **Deepgram Nova-2 streaming** via proxy WebSocket FastAPI, PTT toggle (`F8`); Web Speech API come fallback |
| Audio browser | MediaDevices + AudioWorklet (PCM Int16 16 kHz) + AudioContext |
| Tema | next-themes (dark/light) con design token CSS |
| Esterni | Google Sheets API (con modalità simulata per la demo) |

Diagramma completo e dettaglio per layer: **[docs/STACK_FEATURES.md](docs/STACK_FEATURES.md)**.  
Copione per il pitch: **[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)**.

---

## Architettura

```mermaid
flowchart LR
    PEDALE[PTT toggle · F8 / pulsante] --> UI[Next.js · React]
    MIC[Microfono] --> UI
    UI -->|"PCM 16 kHz · WS /ws/stt"| STTP[FastAPI STT proxy]
    STTP <-->|streaming| DG[Deepgram Nova-2]
    STTP -->|trascrizione final| UI
    UI -->|"auto POST /api/commands"| API[FastAPI]
    UI -.->|fallback| WSAPI[Web Speech API]
    API --> ORCH[Agent loop]
    ORCH <-->|chat + tool calls| LLM[OpenCode Go · DeepSeek V4.1 Flash]
    ORCH <-->|embedding| EMB[text-embedding-3-small]
    ORCH <-->|SQL / pgvector| DB[(Supabase Postgres)]
    ORCH -->|sync| GS[Google Sheets]
    ORCH -->|eventi| WS[WebSocket]
    WS --> UI
```

---

## Struttura repository

```text
Hummy/
├── frontend/                  Next.js 16 + shadcn/ui + Zustand + next-themes
│   ├── app/                   layout, pagina, design token dark/light
│   ├── components/            dashboard, chat, timeline, PTT, UI shadcn, theme
│   ├── hooks/                 PTT, Deepgram, Web Speech, WebSocket, audio meter, TTS
│   ├── lib/                   API client, tipi, formattazione
│   ├── public/pcm-worklet.js  cattura PCM 16 kHz
│   └── store/                 Zustand store + capabilities STT
├── backend/                   FastAPI + agente
│   ├── app/
│   │   ├── agent/             prompts, tools, orchestrator, fallback
│   │   ├── api/               REST + WebSocket + Deepgram STT proxy
│   │   ├── services/          bundle, timers, timer_state, RAG, embeddings, STT, Sheets
│   │   ├── config.py          settings da .env
│   │   ├── db.py              client Supabase REST
│   │   └── main.py
│   └── requirements.txt
├── supabase/migrations/       schema public + pgvector + match_embeddings
├── scripts/
│   ├── seed_recipes.py        seed R04 (idempotente)
│   ├── rebuild_knowledge_base.py  embedding reali OpenCode Go
│   ├── reset_demo.py          ripristino demo via API
│   ├── dev.ps1                avvio Windows (dev/prod)
│   ├── dev.sh                 avvio macOS/Linux (dev/prod)
│   ├── stop.ps1               stop cross-platform (Windows/macOS/Linux)
│   └── stop.sh                stop macOS/Linux senza PowerShell
├── docs/
│   ├── STACK_FEATURES.md      specifica funzionale per layer
│   ├── DEMO_SCRIPT.md         copione pitch
│   └── dashboard.png
├── .env.example
└── README.md
```

---

## Quickstart

### 1. Prerequisiti

- Node.js 20+ e npm
- Python 3.11/3.12
- Un progetto Supabase con schema `public` e pgvector
- Una API key **OpenCode Go** ([console](https://opencode.ai/console)) con accesso a DeepSeek V4.1 Flash e embedding
- Su macOS: PowerShell 7 (`pwsh`) è opzionale per `stop.ps1`; in alternativa si usa `stop.sh`

### 2. Configurazione

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cp .env.example .env
```

Compila almeno:

```env
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_SERVICE_ROLE_KEY=...
OPENCODE_API_KEY=...
OPENCODE_BASE_URL=https://opencode.ai/inference/go
OPENCODE_MODEL=deepseek-v4.1-flash
OPENCODE_EMBEDDING_MODEL=text-embedding-3-small
OPENCODE_REASONING_EFFORT=low
# true solo dopo aver applicato la migration con match_embeddings
RAG_USE_PGVECTOR_RPC=false
DEFAULT_RECIPE_ID=
DEFAULT_EXECUTION_ID=
DEMO_LOTTO=LOT-R04-2026-01

# Voce (opzionale ma consigliata per il pitch)
STT_PROVIDER=auto          # auto | deepgram | webspeech
DEEPGRAM_API_KEY=...
DEEPGRAM_MODEL=nova-2
DEEPGRAM_LANGUAGE=it
DEEPGRAM_SAMPLE_RATE=16000
```

> La **service role key** resta solo nel backend. Il browser non parla mai direttamente con Postgres.

### 3. Database

Se il progetto Supabase è nuovo, esegui `supabase/migrations/001_public_schema.sql` nello SQL Editor.  
Se stai usando il progetto già popolato (R04 — Grain Salad), puoi saltare questo passaggio.

**Sempre** (anche sul progetto già popolato), esegui una volta `supabase/migrations/002_substep_times_and_planner.sql`:
aggiunge tempi uomo/macchina e medie ai substep, le dipendenze tra step e i substep mancanti della R04.
È solo additiva e si può rieseguire senza danni.

Per rigenerare i dati demo:

**Windows:**

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts/seed_recipes.py
python scripts/rebuild_knowledge_base.py
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python scripts/seed_recipes.py
python scripts/rebuild_knowledge_base.py
```

`seed_recipes.py` crea ricetta, ingredienti, 8 step, substep, versione attiva, esecuzione `LOT-R04-2026-01` e chat di benvenuto.  
`rebuild_knowledge_base.py` genera i 20 chunk RAG con embedding reali.

### 4. Backend

**Windows:**

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

**macOS / Linux:**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

Verifica: <http://127.0.0.1:8000/api/health> · API docs: <http://127.0.0.1:8000/docs>

### 5. Frontend

```bash
cd frontend
npm install
npm run dev
```

Apri <http://localhost:3000>.

> Usa `localhost`, non `127.0.0.1`, se il browser blocca le risorse dev di Next.js. In produzione il problema non esiste.

### 6. Avvio e stop della demo

Gli script avviano backend e frontend in background, salvano i PID in `.logs/` e permettono uno stop pulito.

#### Windows

Avvio in produzione (consigliato per il pitch):

```powershell
cd C:\Users\Utente\Hummy
.\scripts\dev.ps1 -Prod
```

Avvio in sviluppo con hot reload:

```powershell
.\scripts\dev.ps1
```

Stop:

```powershell
.\scripts\stop.ps1
```

Se una porta resta occupata:

```powershell
.\scripts\stop.ps1 -Force
```

`stop.ps1` legge `.logs\backend.pid` / `.logs\frontend.pid` e, come fallback, termina i processi in ascolto sulle porte **3000** e **8000**.

#### macOS

Setup una tantum del backend:

```bash
cd /path/to/Hummy/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Avvio in produzione (consigliato per il pitch):

```bash
cd /path/to/Hummy
bash scripts/dev.sh --prod
```

Avvio in sviluppo:

```bash
bash scripts/dev.sh
```

Stop senza PowerShell:

```bash
bash scripts/stop.sh
```

Oppure, se il team ha installato PowerShell 7 (`brew install --cask powershell`):

```bash
pwsh ./scripts/stop.ps1
```

`dev.sh` usa `.venv/bin/python`, salva i PID in `.logs/` e apre il browser.  
`stop.ps1` è cross-platform: su macOS/Linux usa `lsof` + `kill`, su Windows usa `Get-NetTCPConnection` + `Stop-Process`.

#### Avvio manuale (senza script)

Usa due terminali.

**Windows:**

```powershell
# Terminale 1
cd backend
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

# Terminale 2
cd frontend
npm run dev
```

**macOS / Linux:**

```bash
# Terminale 1
cd backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload --port 8000

# Terminale 2
cd frontend
npm run dev
```

In questo caso ferma i due processi con `Ctrl+C`.

#### Modalità produzione manuale

```bash
cd frontend
npm run build
npm run start
```

La build di produzione rimuove l'indicatore dev di Next.js e rende la UI più pulita per il proiettore.

---

## Tempi per substep e piano sous-chef

**Tempi** (tutti in secondi, aggiornati come medie):

| Tempo | Dove | Significato |
|---|---|---|
| tempo totale substep | `substeps.ideal_time_seconds` | fine − avvio del substep |
| tempo uomo substep | `substeps.human_time_seconds` | lavoro dell'operatore |
| tempo macchina substep | `substeps.machine_time_seconds` | lavoro del macchinario |
| medie substep | `substeps.avg_total/human/machine_seconds`, `sample_count` | aggiornate a ogni substep fermato |
| tempo totale step | calcolato | **somma** dei tempi totali dei substep |

**Timer per substep.** Ogni step si esegue avviando i suoi substep nell'ordine della ricetta
(pulsante ▶ sul substep, "Avvia substep N", oppure a voce: *"avvia il timer delle lenticchie"*,
*"ferma il substep 2"*). Fermando un substep si salva la durata reale e si aggiorna la sua media;
uomo e macchina sono ripartiti in proporzione ai tempi base. Fermando l'ultimo substep lo step si
completa con durata = somma dei substep. Pausa, ripresa, reset e ±1 min agiscono sul substep attivo.
Step diversi possono essere in corso **in parallelo**.

**Piano sous-chef** (`backend/app/services/planner.py`). A ogni aggiornamento il backend
ripianifica tutti i substep rimanenti con un *list scheduling* sul cammino critico, rispettando:

- l'ordine dei substep dentro ogni step;
- le dipendenze tra step (`steps.depends_on`, es. lo step 5 parte dopo 3 e 4);
- i cuochi disponibili (`KITCHEN_OPERATORS`, default 2), occupati solo per il **tempo uomo**;
- un macchinario per step alla volta (la brasiera resta occupata fino a scarico e pulizia).

Così, mentre una macchina lavora da sola (es. cottura in pressione), il piano assegna al cuoco
libero il prossimo lavoro sbloccato. Nella timeline il pannello **Piano sous-chef** mostra cosa
avviare adesso, cosa fare nel frattempo, il risparmio rispetto all'esecuzione in sequenza e un
Gantt per cuoco/macchinario. L'agente usa il tool `get_optimized_plan` ("cosa faccio ora?",
"cosa posso fare mentre cuoce?") e propone il passo successivo dopo ogni avvio/stop.
Endpoint: `GET /api/executions/{id}/plan`.

Per vedere bene l'ottimizzazione usa **"Ricomincia da capo"**: dallo step 1 il piano parallelizza
riso e lenticchie (−54 min con 2 cuochi sulla R04).

---

## Reset demo

Pulsante ↺ nell'header, oppure:

```powershell
# Windows, con il virtualenv dei prerequisiti attivo
python scripts/reset_demo.py
```

```bash
# macOS / Linux, con il virtualenv dei prerequisiti attivo
python3 scripts/reset_demo.py
```

Riporta l'esecuzione allo **step 4** con step 1–3 completati, timer spenti, chat pulita, medie azzerate, target standard ripristinati, lotto `LOT-R04-2026-01` e versioni `proposed` rimosse.

Per ripartire dallo step 1 usa “Ricomincia da capo” nel dialog di reset (o `POST /api/demo/restart`).

---

## Flussi demo principali

| Flusso | Comando | Cosa succede |
|---|---|---|
| Info ricetta | “Quanto dura la cottura del riso?” | RAG + risposta con target e macchinario |
| Avvio timer | “Avvia il timer per lo step 4, Curry preparation” | `start_step_timer`, step 4 `IN CORSO`, timer live, WebSocket |
| Pausa | “Metti in pausa il timer” | `pause_step_timer`, timer congelato, step ancora in corso |
| Correzione | “Aggiungi due minuti al timer” | `adjust_step_timer`, tempo aggiornato in tempo reale |
| Ripresa | “Riprendi il timer” | `resume_step_timer`, il conteggio riparte |
| Reset timer | “Azzera il timer” | `reset_step_timer`, timer a zero senza completare lo step |
| Stop timer | “Ferma il timer del curry” | durata reale salvata, step completato, step 5 pronto |
| Skip | “Salta questo step” | `skip_step`, step `SKIPPED`, avanzamento |
| Indietro | “Torna allo step precedente” | `revert_to_previous_step`, riapertura dello step |
| Riavvio | “Ricomincia da capo” | `restart_execution`, tutti gli step pronti dallo step 1 |
| Nota | “Annota che il riso era troppo cotto” | `add_step_note`, nota timestampata |
| Nuova versione | “Salva i tempi di questa esecuzione come nuova versione” | `recipe_versions` con stato `proposed` |
| Medie | “Aggiorna la ricetta con la media dei tempi” | `recipe_step_averages` + badge media in timeline |
| Target | “Imposta il target dello step 5 a 25 minuti” | `set_step_target_time` |
| Scaling | “Scala la ricetta per 20 porzioni” | `scale_recipe_quantities`, quantità ricalcolate |
| Sync Sheets | “Sincronizza questa esecuzione su Google Sheets” | scrittura reale o sync simulata + evento realtime |

Dopo ogni prova puoi ripristinare lo stato con il pulsante ↺ nell'header oppure:

```bash
python scripts/reset_demo.py
```

Il reset riporta l'esecuzione allo **step 4**, con step 1–3 completati, timer spenti, chat pulita, medie azzerate e versioni `proposed` rimosse.

---

## Push-to-talk toggle (`F8`)

La demo supporta tre livelli, in ordine di priorità:

1. **Tastiera** → premi `F8` (default laptop-friendly) per iniziare, premi di nuovo per terminare e inviare.
2. **Pulsante software** nella barra in basso: stesso comportamento toggle.
3. **Input testuale** sempre disponibile nella stessa barra.

La modalità predefinita è **toggle**: la trascrizione continua finché non premi di nuovo il pulsante/tasto. Per un pedale configurato come “hold”, imposta `NEXT_PUBLIC_PTT_MODE=hold` e il tasto del pedale in `NEXT_PUBLIC_PTT_KEY` (es. `F13`).

### Deepgram streaming (canale principale)

Con `DEEPGRAM_API_KEY` configurata e `STT_PROVIDER=auto`, il voice input usa Deepgram:

1. Il browser apre `WS /ws/stt` e inizia a catturare PCM Int16 **16 kHz mono** con AudioWorklet; i primi campioni vengono bufferizzati mentre Deepgram completa l’handshake.
2. FastAPI inoltra l'audio a Deepgram `nova-2` (`language=it`, `interim_results=true`, `utterance_end_ms=1200`).
3. La trascrizione parziale appare in tempo reale nella barra PTT.
4. Premendo di nuovo il pulsante/tasto, il browser attende una breve coda audio, poi invia `finalize`. Questo evita di tagliare l’ultima parola.
5. Quando arriva la trascrizione finale, il comando viene **inviato automaticamente** a `POST /api/commands`.
6. L'agente risponde e la timeline si aggiorna.

L’audio viene inviato in blocchi da ~60 ms per ridurre l’overhead WebSocket e mantenere continuità nel resampling. La chiave Deepgram resta solo nel backend: il browser non la vede mai.

### Fallback

- **Web Speech API** (`STT_PROVIDER=webspeech` o chiave assente): trascrizione nativa Chrome/Edge, stesso comportamento di invio automatico.
- **Testo**: sempre disponibile.
- **Deepgram REST** (`POST /api/stt`): utile per test o audio registrato.

La barra PTT mostra il provider attivo (`DEEPGRAM · IT` o `Web Speech`).

---

## Google Sheets (opzionale)

Senza configurazione la sync viene **simulata** e la chat lo dichiara esplicitamente.  
Per la scrittura reale:

1. Crea un service account Google con accesso alla Sheets API.
2. Salva il JSON in `secrets/google-service-account.json`.
3. Condividi il foglio con l'email del service account.
4. Imposta `GOOGLE_SPREADSHEET_ID` e `GOOGLE_SHEET_RANGE`.

Il backend appende una riga con data, ricetta, versione, lotto, batch, macchinari, stato, avanzamento, tempi per step e note.

---

## API principali

| Metodo | Endpoint | Descrizione |
|---|---|---|
| GET | `/api/health` | Stato configurazione |
| GET | `/api/bootstrap` | Bundle completo + esecuzioni recenti |
| GET | `/api/executions/{id}` | Bundle esecuzione (step, timer, messaggi) |
| POST | `/api/commands` | Comando testuale/voce all'agente |
| GET | `/api/executions/{id}/plan` | Piano ottimizzato sous-chef |
| POST | `/api/timers/start` | Avvio del prossimo substep (o `substep_id`) |
| POST | `/api/timers/stop` | Stop timer + completamento step |
| POST | `/api/timers/pause` | Pausa timer senza completare |
| POST | `/api/timers/resume` | Ripresa timer |
| POST | `/api/timers/reset` | Azzera timer senza completare |
| POST | `/api/timers/adjust` | Correzione tempo (± secondi o tempo esatto) |
| POST | `/api/steps/revert` | Torna allo step precedente |
| POST | `/api/steps/skip` | Salta uno step |
| POST | `/api/steps/note` | Aggiungi nota operativa |
| POST | `/api/steps/target` | Aggiorna target di uno step |
| POST | `/api/sheets/sync` | Sync Google Sheets |
| POST | `/api/demo/reset` | Ripristino stato pitch (step 4) |
| POST | `/api/demo/restart` | Riavvio completo da step 1 |
| GET | `/api/stt/config` | Provider STT attivo |
| POST | `/api/stt` | Deepgram REST per audio registrato |
| WS | `/ws/executions/{id}` | Eventi agent/timeline |
| WS | `/ws/stt` | Proxy Deepgram streaming |

Eventi WebSocket: `agent_status`, `chat_message`, `tool_started`, `tool_finished`, `step_updated`, `timer_started`, `timer_paused`, `timer_resumed`, `timer_reset`, `timer_adjusted`, `timer_stopped`, `execution_reverted`, `execution_restarted`, `execution_completed`, `step_note_added`, `step_target_updated`, `sheet_sync_completed`, `recipe_version_saved`, `averages_updated`.

---

## Note tecniche

- **OpenCode Go**: client OpenAI-compatible su `https://opencode.ai/inference/go`. Il backend invia `x-opencode-session` stabile per conversazione (prompt caching) e uno user agent dedicato.
- **pgvector**: gli embedding sono in `public.embeddings.embedding vector(1536)`. La funzione SQL `match_embeddings` è nella migration. Finché la migration non è applicata, il backend usa **cosine in Python** sugli stessi vettori, poi fallback lessicale.
- **Vincoli schema esistente**: la tabella `recipe_versions` del progetto R04 accetta `source='cooki'` e `approval_status IN ('approved','rejected','proposed')`. Il backend rispetta i vincoli e salva l'origine reale in `normalized_json.requested_source`. La migration nuova non impone questi vincoli.
- **Timer event-sourced**: pausa, ripresa, reset e correzioni sono registrati in `timer_events` e ricostruiti da `services/timer_state.py`. I timer non si fermano automaticamente allo scadere; l’operatore deve fermarli.
- **Vincolo `timer_events`**: lo schema R04 esistente accetta solo `started/paused/resumed/stopped`. Reset e correzioni usano questi eventi con payload marker (`reset`, `adjust_delta_seconds`) per restare compatibili senza DDL.
- **Reset demo**: ripristina anche i target standard della versione approvata e il lotto `LOT-R04-2026-01`, così le prove di `set_step_target_time` o `restart` non sporcano il pitch successivo.
- **Tema**: `next-themes` con classe `.dark`; i token sono definiti in `app/globals.css`. La preferenza è salvata in localStorage.
- **Sicurezza**: RLS abilitata nella migration; il backend usa la service role solo server-side. La chiave Deepgram resta nel backend.
- **Demo resilience**: se OpenCode Go non risponde, scatta il router deterministico; se Deepgram non risponde, si può usare Web Speech o il testo.

---

## Troubleshooting

| Problema | Soluzione |
|---|---|
| `Backend non raggiungibile` | Avvia FastAPI su `127.0.0.1:8000`, controlla `.env` |
| `Supabase 401/403` | Verifica `SUPABASE_SERVICE_ROLE_KEY` |
| `OpenCode Go 401` | Verifica `OPENCODE_API_KEY` e piano Go attivo |
| `Model is unavailable` | Controlla di avere accesso a `deepseek-v4.1-flash` nel workspace Go |
| Nessun dato | Esegui `scripts/seed_recipes.py` |
| RAG poco preciso | Esegui `scripts/rebuild_knowledge_base.py` e applica la migration |
| Voce non parte | Usa Chrome/Edge, autorizza il microfono, apri `localhost` o HTTPS (il microfono non funziona su IP HTTP) |
| Il livello microfono resta a zero | Controlla il dispositivo di input del sistema, il mute fisico e i permessi del sito |
| Badge “Web Speech” invece di Deepgram | Verifica `DEEPGRAM_API_KEY` e `STT_PROVIDER=auto/deepgram`; controlla `/api/stt/config` |
| Deepgram 401/403 | Chiave errata, scaduta o progetto senza accesso a Nova-2 |
| Trascrizione vuota | Premi `F8`/pulsante, parla, premi di nuovo per inviare; controlla il livello microfono e i permessi |
| Tasto PTT non riconosciuto | Cambia `NEXT_PUBLIC_PTT_KEY` (default `F8`) e riavvia il frontend |
| Pedale non riconosciuto | Configura il pedale su `F8` in modalità toggle, oppure `F13` + `NEXT_PUBLIC_PTT_MODE=hold` |
| Sync Sheets simulata | Configura service account e spreadsheet ID |

---

## Tema chiaro/scuro

Il toggle ☀/☾ nell’header cambia l’intero tema (pannelli, chat, timeline, PTT, dialog, toast). La scelta è persistita. Gli screenshot di riferimento sono:

- `docs/dashboard.png` — tema scuro
- `docs/dashboard-light.png` — tema chiaro

---

## Licenza / uso

Progetto demo per pitch. I dati R04 sono usati come knowledge base di esempio. Prima di un deploy pubblico: applicare la migration, ruotare le chiavi, abilitare auth e RLS per ruolo, aggiungere rate limiting e logging strutturato.
