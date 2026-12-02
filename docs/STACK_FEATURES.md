# Hummy — Specifica funzionale per layer

Questo documento traduce il tech stack di riferimento in **funzionalità concrete** del progetto `Hummy/`, con lo stato di implementazione della demo e le scelte fatte per renderla affidabile davanti agli investitori.

Legenda: **✅ demo** = implementato e testato nella demo; **🟡 opzionale** = pronto ma richiede configurazione esterna; **🔜 produzione** = previsto per la versione successiva.

---

## 1. Obiettivo e perimetro

La demo deve mostrare, in pochi minuti, che Hummy:

1. capisce una domanda operativa su una ricetta reale (R04 — Grain Salad);
2. recupera il dato giusto dalla knowledge base e dal database strutturato;
3. esegue azioni sul database tramite tool calling (timer, step, versioni, medie, sync);
4. aggiorna la timeline in tempo reale;
5. funziona anche a voce, con un pedale push-to-talk;
6. non si blocca se il modello o la rete falliscono.

La demo **non** è un prodotto multi-tenant completo: non c'è login, non ci sono ruoli, non c'è billing. Questi punti sono nella roadmap produzione.

---

## 2. Architettura

```mermaid
flowchart TB
    subgraph Browser
        UI[Next.js dashboard]
        CHAT[ChatPanel]
        TL[TimelinePanel]
        PTT[PTT + AudioWorklet PCM]
        WS[WebSocket client]
        Z[Zustand store]
    end

    subgraph Backend
        API[FastAPI REST]
        WSS[FastAPI WebSocket]
        STTP[STT proxy /ws/stt]
        ORCH[Agent orchestrator]
        TOOLS[Tool registry]
        OPS[Execution services]
        RAG[RAG service]
    end

    subgraph AI
        LLM[OpenCode Go · DeepSeek V4.1 Flash]
        EMB[text-embedding-3-small]
    end

    subgraph Data
        DB[(Supabase public schema)]
        VEC[(pgvector embeddings)]
    end

    subgraph External
        GS[Google Sheets]
        DG[Deepgram Nova-2 streaming]
    end

    PTT --> UI
    UI --> CHAT
    UI --> TL
    UI --> Z
    Z -->|PCM 16 kHz| STTP
    STTP <-->|streaming| DG
    STTP -->|final transcript| Z
    Z -->|auto command| API
    Z --> WS
    WS <--> WSS
    API --> ORCH
    WSS --> Z
    ORCH <--> LLM
    ORCH --> TOOLS
    TOOLS --> OPS
    OPS --> DB
    ORCH --> RAG
    RAG <--> EMB
    RAG <--> VEC
    OPS --> GS
    PTT -. audio registrato .-> DG
```

### Principio guida

> **Intent recognition + tool espliciti + fallback deterministico**, non un agente completamente autonomo.

Questo è il compromesso che rende la demo affidabile: il modello decide *quando* usare un tool, ma ogni tool ha validazione, effetti limitati e messaggi di errore chiari.

---

## 3. Frontend — Next.js + shadcn/ui

### 3.1 Tecnologie

| Scelta | Motivo |
|---|---|
| Next.js 16 (App Router) | Deploy rapido, ottima DX, React Server Components non necessari ma utili per il layout |
| React 19 + TypeScript | UI componentizzata e tipi condivisi con il backend |
| Tailwind CSS 4 | Design system veloce, token CSS |
| shadcn/ui + Radix | Componenti accessibili (dialog, collapsible, progress, tooltip) senza lock-in |
| Zustand | Stato globale leggero per bundle, messaggi, stato agente, timer |
| next-themes | Tema chiaro/scuro persistito con classe `.dark` |
| lucide-react | Iconografia coerente |
| sonner | Toast per sync, errori, reset |
| **Deepgram Nova-2 streaming** | Canale voce principale: PCM 16 kHz via WebSocket proxy |
| Web Speech API | Fallback STT zero-key in Chrome/Edge |
| Web Audio API + AudioWorklet | Cattura PCM, resampling, livello microfono |

### 3.2 Layout

```text
┌────────────────────────────────────────────────────────────────────┐
│ Header: brand · ricetta · lotto · batch · live · sync · PTT key    │
├───────────────────────────────┬────────────────────────────────────┤
│ CHAT AGENTE                   │ TIMELINE RICETTA                   │
│ - messaggi utente/assistente  │ - progress + ETA                   │
│ - tool trace                  │ - step completati compatti         │
│ - stato agente                │ - step corrente espanso + timer    │
│ - quick start                 │ - substep, target, media, azioni   │
├───────────────────────────────┴────────────────────────────────────┤
│ PTT toggle F8 · trascrizione · input testuale · invio             │
└────────────────────────────────────────────────────────────────────┘
```

Desktop: due colonne con altezza piena e scroll indipendenti.  
Mobile: colonne impilate, area principale scrollabile, PTT sempre visibile in basso.

Il layout resta fedele al tech stack originale. Le aggiunte sono funzionali, non strutturali:

- toggle tema chiaro/scuro nell’header;
- pulsante undo (step precedente) nella timeline;
- controlli timer compatti (pausa/ripresa, reset, ±1 minuto);
- pulsante “Salta” per gli step non completati;
- badge provider STT (`DEEPGRAM · IT` / `Web Speech`) nella barra PTT;
- dialog di reset con due modalità: “Ripristina demo” e “Ricomincia da capo”.

### 3.3 Componenti principali

| Componente | Responsabilità |
|---|---|
| `HeaderBar` | Ricetta, lotto, batch, stato WebSocket, sync, TTS, reset demo |
| `ChatPanel` | Lista messaggi, quick start, suggerimenti, stato agente |
| `MessageBubble` | Bolla utente/assistente, tool trace, modello e latenza |
| `AgentStatus` | Stato `idle/listening/thinking/executing/...`, equalizer, dettaglio tool |
| `TimelinePanel` | Progress, tempo trascorso, ETA, lista step, auto-scroll contenuto |
| `TimelineStep` | Card step, stato, timer live/pausa, progress, substep, azioni manuali (pausa, resume, reset, ±1m, skip) |
| `PttBar` | Pedale/pulsante, Deepgram/Web Speech, trascrizione, input testuale, invio automatico |
| `ThemeToggle` | Switch dark/light persistito |
| `Dashboard` | Bootstrap, capabilities STT, WebSocket, polling, loading/error state |

### 3.4 Stati agente

```ts
type AgentState =
  | "idle"          // Pronto
  | "listening"     // In ascolto (PTT premuto)
  | "transcribing"  // Trascrizione in corso
  | "thinking"      // LLM / retrieval
  | "executing"     // Tool in esecuzione
  | "responding"    // Persistenza risposta
  | "error";        // Errore con messaggio semplice
```

Lo stato è mostrato in chat e nella barra PTT. Durante `executing` viene mostrato il nome del tool (“Eseguo Avvio timer…”).

### 3.5 Stati step

```ts
type StepStatus = "pending" | "current" | "completed" | "skipped" | "error";
```

Regole UI:

- **current + timer running**: la card focus in alto mostra timer `HH:MM:SS`, pausa e “Fatto”; la card step sotto mostra solo l'avanzamento complessivo. Reset e ±1 minuto sono controlli secondari nella card step.
- **current + paused**: focus con badge `IN PAUSA`, timer congelato, “Riprendi” e “Fatto”.
- **current + ready**: focus con badge `Adesso`, target e pulsante “Avvia”.
- **completed**: card compatta, check verde, durata reale e delta vs target.
- **pending**: opacità ridotta, target e macchinario. L’avvio manuale è nella card step solo se non è già nel focus.
- **skipped/error**: badge dedicato e colore semantico.

Lo step corrente si espande automaticamente. Lo scroll è **solo interno alla timeline**, per non spostare la pagina su mobile.

### 3.5.1 Controlli: una sola superficie per il lavoro corrente

- La **focus card** in alto è il punto di controllo primario: avvia, pausa/riprendi, completa.
- La **timeline sotto** è visualizzazione; non duplica i pulsanti di avvio/stop.
- Correzioni del timer (reset, ±1 minuto) sono secondarie e compaiono solo per il lavoro corrente.
- I substep non hanno più pulsanti locali duplicati: si avviano dal focus.
- Il timer ha un layout a griglia con colonna auto-sized: non può sovrapporsi ai pulsanti.
- Restano disponibili via voce/tool: skip, undo, note, scaling, riavvio esecuzione.

### 3.6 Push-to-talk e voce

Tre modalità:

1. **Tastiera** → `F8` di default (laptop-friendly, configurabile con `NEXT_PUBLIC_PTT_KEY`).
2. **Pulsante software** → stesso comportamento toggle.
3. **Input testuale** sempre presente.

La modalità predefinita è **toggle**:

```text
1ª pressione (F8 / click)
  → AgentState = listening
  → getUserMedia + AudioContext 16 kHz
  → AudioWorklet PCM Int16 → WS /ws/stt
  → Deepgram partials → UI (la trascrizione resta visibile)

2ª pressione
  → flush coda audio + breve tail (~200 ms)
  → stop audio + invia {"type":"finalize"}
  → Deepgram final transcript
  → onFinal(transcript) → POST /api/commands (automatico)
```

Per un pedale hardware si può usare `NEXT_PUBLIC_PTT_MODE=hold`, che ripristina il comportamento “tieni premuto”:

```text
keydown / pointerdown → start
keyup / pointerup     → stop + finalize + invio
```

Flusso Web Speech (fallback):

```text
1ª pressione → SpeechRecognition.start() (it-IT, partial results)
2ª pressione → SpeechRecognition.stop() → final → POST /api/commands
```

Dettagli:

- Il backend fa da proxy verso `wss://api.deepgram.com/v1/listen`; la chiave non arriva mai al browser.
- Audio: `linear16`, `sample_rate=16000`, `channels=1`, `smart_format=true`, `interim_results=true`, `endpointing=300`, `utterance_end_ms=1200`.
- **Primi campioni bufferizzati** durante l’handshake Deepgram: l’audio parte prima che la connessione sia “ready”, quindi non si perdono le prime parole.
- **Batching ~60 ms**: l’AudioWorklet produce frame piccoli, il client li accumula prima di inviarli; meno overhead WebSocket e resampling più continuo.
- **Tail flush**: alla seconda pressione il client attende ~200 ms di coda, poi ferma l’audio e invia `finalize`; evita di troncare l’ultima sillaba.
- In modalità toggle la trascrizione **non viene azzerata** da movimenti del mouse o dal rilascio del tasto; continua fino alla seconda pressione.
- La barra PTT mostra un timer di registrazione, il livello microfono e un avviso se non arriva audio.
- Se l’audio non produce testo, il sistema torna `idle` senza inviare nulla.
- Web Speech API resta disponibile con `STT_PROVIDER=webspeech` o se Deepgram non è configurato.
- Il misuratore audio usa i campioni PCM di Deepgram (o `AnalyserNode` per Web Speech); se il permesso manca, la UI mostra un errore inline e un toast.
- **TTS opzionale** (icona volume nell’header): legge le risposte dell’assistente in italiano per un demo hands-free.

### 3.7 Realtime e resilienza

- WebSocket `ws://.../ws/executions/{id}` con riconnessione esponenziale (0.7s → 8s) e ping ogni 20s.
- Eventi server → client: stato agente, messaggi, tool, step, timer (start/pause/resume/reset/adjust/stop), sync, versioni, medie, revert/restart, reset.
- Dopo eventi che modificano lo stato, il client fa un **refresh leggero** del bundle (debounce 220ms) per garantire coerenza.
- Polling di sicurezza ogni 8s e al ritorno in foreground.
- Se il backend non è raggiungibile: schermata di errore con comandi per avviarlo e pulsante “Riprova”.

### 3.8 Store Zustand

Stato principale:

```ts
{
  bundle, capabilities, messages, loading, error,
  sending, resetting, restarting, syncing, actionBusy,
  agentState, agentDetail, toolActivity,
  wsConnected, clockOffset, lastTranscript, voiceOutput
}
```

`capabilities.stt` decide il provider voce (`deepgram`/`webspeech`) senza hardcode nel browser.  
`clockOffset` allinea i timer al server: il timer mostrato è identico su più client anche se l’orologio del browser è sfalsato. Il tempo live parte da `timer.elapsed_seconds` + delta dal `server_time` del bundle, così pausa/ripresa/correzioni restano coerenti.

---

## 4. Backend — FastAPI

### 4.1 Responsabilità

1. Esporre API REST e WebSocket.
2. Costruire il bundle di esecuzione per la UI.
3. Mantenere il contesto della ricetta e dell'esecuzione.
4. Invocare l'agente e i tool.
5. Scrivere su Supabase e emettere eventi.
6. Gestire RAG, embedding, sync e STT opzionale.
7. Fallback e messaggi di errore chiari.

### 4.2 Moduli

```text
backend/app/
├── main.py                  FastAPI, CORS, lifespan, exception handler
├── config.py                Settings da .env
├── db.py                    client Supabase REST (httpx)
├── realtime.py              ConnectionManager WebSocket
├── runtime.py               AppContext (settings, db, hub, llm)
├── utils.py                 tempo, durata, ISO
├── schemas.py               request/response Pydantic
├── agent/
│   ├── prompts.py           system prompt + contesto dinamico + alias italiani
│   ├── tools.py             schema tool + registry + esecuzione
│   ├── orchestrator.py      loop tool calling, persistenza, eventi
│   └── fallback.py          router deterministico
├── services/
│   ├── bundle.py            payload completo per la UI
│   ├── execution_ops.py     timer, step, versioni, medie, sync, reset
│   ├── timer_state.py       event sourcing pausa/resume/reset/adjust
│   ├── llm.py               OpenCode Go chat completions
│   ├── embeddings.py        OpenCode Go embeddings
│   ├── rag.py               pgvector / cosine / lexical
│   ├── stt.py               config STT + Deepgram REST
│   └── sheets.py            Google Sheets o simulazione
└── api/
    ├── health.py, recipes.py, executions.py
    ├── timers.py, steps.py, sheets.py, demo.py, stt.py
    └── ws.py                timeline WS + Deepgram STT proxy
```

### 4.3 Endpoint REST

| Metodo | Path | Funzione |
|---|---|---|
| GET | `/api/health` | Stato config Supabase/OpenCode/Sheets/STT |
| GET | `/api/bootstrap` | Bundle iniziale + esecuzioni recenti |
| GET | `/api/recipes` | Lista ricette con step count |
| GET | `/api/recipes/{id}` | Ricetta, step, substep, ingredienti, versioni, medie |
| GET | `/api/executions` | Esecuzioni recenti |
| GET | `/api/executions/{id}` | Bundle completo |
| POST | `/api/commands` | Comando all'agente (testo/voce) |
| POST | `/api/timers/start` | Avvio timer manuale |
| POST | `/api/timers/stop` | Stop timer + completamento step |
| POST | `/api/timers/pause` | Pausa timer senza completare |
| POST | `/api/timers/resume` | Ripresa timer |
| POST | `/api/timers/reset` | Reset timer senza completare |
| POST | `/api/timers/adjust` | Correzione tempo (± secondi o set esatto) |
| POST | `/api/steps/revert` | Torna allo step precedente |
| POST | `/api/steps/skip` | Salta step |
| POST | `/api/steps/note` | Nota operativa |
| POST | `/api/steps/target` | Aggiorna target step |
| POST | `/api/sheets/sync` | Sync Google Sheets |
| POST | `/api/demo/reset` | Ripristino stato pitch |
| POST | `/api/demo/restart` | Riavvio completo dallo step 1 |
| GET | `/api/stt/config` | Provider STT e lingua |
| POST | `/api/stt` | Deepgram REST su audio registrato |
| WS | `/ws/stt` | Proxy Deepgram streaming |

### 4.4 WebSocket

Endpoint: `WS /ws/executions/{execution_id}`

Eventi principali:

```json
{ "type": "agent_status", "status": "thinking" }
{ "type": "tool_started", "name": "start_step_timer", "args": {...} }
{ "type": "tool_finished", "name": "start_step_timer", "ok": true, "summary": "...", "duration_ms": 980 }
{ "type": "step_updated", "step_id": "...", "status": "current" }
{ "type": "timer_started", "step_id": "...", "started_at": "...", "target_time_seconds": 600 }
{ "type": "timer_paused", "step_id": "...", "elapsed_seconds": 245 }
{ "type": "timer_resumed", "step_id": "...", "elapsed_seconds": 245 }
{ "type": "timer_reset", "step_id": "...", "previous_elapsed_seconds": 245 }
{ "type": "timer_adjusted", "step_id": "...", "delta_seconds": 60, "elapsed_seconds": 305 }
{ "type": "timer_stopped", "step_id": "...", "duration_seconds": 634 }
{ "type": "chat_message", "message": { "id": "...", "role": "assistant", "content": "..." } }
{ "type": "execution_reverted", "from_step": {...}, "to_step": {...} }
{ "type": "execution_restarted", "lotto": "..." }
{ "type": "sheet_sync_completed", "status": "ok", "detail": "..." }
{ "type": "execution_completed", "execution_id": "..." }
```

Il client può inviare `ping` e riceve `pong` per keepalive.

### 4.5 Gestione errori

| Caso | Risposta |
|---|---|
| Ricetta/esecuzione assente | `404 NotFoundError` con messaggio italiano |
| Step ambiguo | `409 OperationError` con elenco step |
| Timer non attivo | `409` “Il timer di … non è attivo” |
| Supabase | `502` con dettaglio troncato, log server |
| LLM giù | fallback deterministico, risposta 200 con `engine: "fallback"` |
| Tool in errore | risultato `{ ok: false, error }` al modello, che spiega in chat |
| WebSocket cade | riconnessione client + polling |

---

## 5. Agente — loop e tool calling

### 5.1 Loop

```mermaid
sequenceDiagram
    participant U as Operatore
    participant F as Frontend
    participant B as Backend
    participant A as Agent loop
    participant L as DeepSeek V4.1
    participant D as Supabase
    participant W as WebSocket

    U->>F: voce o testo
    F->>B: POST /api/commands
    B->>W: agent_status thinking
    B->>A: contesto ricetta + storia
    A->>L: chat + tool schemas
    L-->>A: tool_calls
    A->>W: tool_started
    A->>D: esegue operazione
    D-->>A: risultato
    A->>W: tool_finished
    A->>L: tool result
    L-->>A: risposta finale
    A->>D: salva messaggio
    A->>W: chat_message + step/timer events
    A-->>F: risposta + bundle aggiornato
    F->>F: aggiorna chat e timeline
```

Limite: **6 iterazioni** di tool (`AGENT_MAX_TOOL_ITERATIONS`).

### 5.2 Contesto iniettato

A ogni comando il backend costruisce un system prompt con:

- data/ora UTC;
- ricetta, codice, lotto, batch, resa, porzione, macchinari;
- stato avanzamento e step corrente;
- elenco degli 8 step con stato, target, durata reale, timer attivo e **alias italiani**;
- timer attivi con tempo trascorso;
- regole di comportamento e tool disponibili.

Gli alias sono fondamentali per la voce: l'utente dice “riso”, “lenticchie”, “curry”, “abbattimento”, mentre i titoli della knowledge base sono in inglese.

### 5.3 Tool

| Tool | Input principali | Effetto |
|---|---|---|
| `search_recipe_knowledge` | `query`, `recipe_id?`, `step_id?`, `mode` | Retrieval RAG sui chunk |
| `get_recipe_info` | `recipe_id?`, include steps/ingredients | Dati strutturati |
| `get_execution_state` | `execution_id?` | Step corrente, prossimo, timer, stats |
| `start_step_timer` | `step_id?`, `step_position?`, `step_title?` | `step_executions` + `timer_events` + WebSocket |
| `stop_step_timer` | step + `notes?` | Durata reale, completamento, avanzamento |
| `pause_step_timer` | step | Timer in pausa, step ancora in corso |
| `resume_step_timer` | step | Ripresa dal tempo congelato |
| `reset_step_timer` | step | Timer a zero senza completare |
| `adjust_step_timer` | step + `delta_seconds` / `set_elapsed_seconds` | Correzione tempo in tempo reale |
| `complete_step` | step + `actual_duration_seconds?` | Completamento senza timer |
| `skip_step` | step + `reason?` | Step `skipped`, avanzamento |
| `revert_to_previous_step` | step anchor? | Riapre lo step precedente, resetta il corrente |
| `restart_execution` | `new_lotto?` | Tutti gli step pronti dallo step 1 |
| `add_step_note` | step + `note` | Nota timestampata |
| `set_step_target_time` | step + secondi/minuti | Aggiorna target ricetta |
| `scale_recipe_quantities` | porzioni / yield / fattore | Quantità ricalcolate (read-only) |
| `set_current_step` | step | Sposta il focus della timeline |
| `save_recipe_version` | `version_label?`, `source?` | Nuova `recipe_version` con tempi reali |
| `update_recipe_average_times` | `recipe_id?`, `apply_to_targets` | Calcola medie e aggiorna `recipe_step_averages` |
| `sync_execution_to_google_sheets` | `execution_id?` | Scrittura reale o simulata + log |

### 5.4 Timer event-sourced

I timer non sono un singolo timestamp: sono una sequenza di eventi in `timer_events`.

| Evento DB | Significato |
|---|---|
| `started` | Avvio (o riavvio) |
| `paused` | Pausa, con elapsed congelato |
| `resumed` | Ripresa |
| `stopped` | Chiusura e durata reale |

Reset e correzioni usano gli stessi tipi evento con payload marker:

- `reset: true` → azzera il conteggio mantenendo running/paused;
- `adjust_delta_seconds` → somma/sottrae secondi in modo auditabile.

Lo schema R04 esistente accetta solo `started/paused/resumed/stopped`; questa scelta mantiene la compatibilità senza DDL. La funzione `compute_timer_state()` ricostruisce `running`, `paused`, `elapsed_seconds` e `base_elapsed_seconds` per la UI.

### 5.5 Disambiguazione

Se l'utente dice “avvia il timer per il curry”, il resolver:

1. normalizza il testo;
2. confronta titolo esatto, alias esatto, titolo contenuto, alias contenuto;
3. assegna un bonus allo step corrente;
4. se resta ambiguo, restituisce un errore con l'elenco degli step e il modello chiede conferma.

Esempio reale:

```text
Utente: "Avvia il timer per il curry"
Tool:   errore "Più step corrispondono a 'curry': 4. Curry preparation, 5. Mixing..., 6. Portioning..."
Agente: "Ci sono tre step con curry. Confermi lo step 4?"
```

Dopo l'introduzione degli alias, “curry” risolve correttamente allo **step 4**; la disambiguazione resta attiva per richieste davvero ambigue.

### 5.6 Fallback deterministico

Se OpenCode Go non è configurato, va in timeout o restituisce errore:

- il backend usa `agent/fallback.py`;
- riconosce le azioni demo principali con regex italiane, numeri a parole ("step 4", "passo quattro", "due minuti");
- risponde con i dati reali del database;
- imposta `engine: "fallback"` e `meta.fallback_reason`;
- la UI mostra un toast “Risposta in modalità fallback”.

Questo garantisce che un problema di rete durante il pitch non blocchi la demo.

### 5.7 Modello e costi

- Modello: `deepseek-v4.1-flash` via OpenCode Go.
- Endpoint: `POST https://opencode.ai/inference/go/v1/chat/completions`.
- Header: `Authorization`, `x-opencode-session: hummy-demo-{execution_id}`, user agent dedicato.
- Embedding: `text-embedding-3-small` su `/openai/v1/embeddings`.
- `reasoning_effort=low` per ridurre i token di ragionamento senza perdere tool calling.
- Latenza tipica dopo le ottimizzazioni: **~2–3 s** per un comando operativo esplicito (fast path), **~4–6 s** per una domanda informativa (più rapida dalla seconda volta grazie alla cache RAG).
- Il costo per comando è nell'ordine di frazioni di centesimo; il piano Go include allowance mensile.

> Nota: il gateway Go è pensato per traffico di coding agent. Per un prodotto reale in produzione valutare OpenCode Console pay-as-you-go, Azure OpenAI o un modello self-hosted, come previsto dal tech stack “enterprise/privacy”.

### 5.8 Performance e reattività

| Ottimizzazione | Effetto |
|---|---|
| Fast path deterministico per imperativi espliciti | Esegue il tool senza la seconda chiamata LLM (~2–3 s totali) |
| Info mode + pre-retrieval | Una sola chiamata LLM per domande informative |
| Tool set ridotto in info mode | Meno token di prompt e latenza |
| Cache RAG 120 s (query + embedding) | Le domande ripetute non ripagano embedding/ricerca |
| `reasoning_effort=low` | Meno token di ragionamento |
| `build_execution_bundle` con query parallele | Bundle ~0.5 s invece di ~1.7 s |
| Nessun rebuild bundle per risposte read-only | Un round trip in meno |
| `set_agent_state` persistito solo su inizio/fine | Meno UPDATE durante il loop |
| Focus-first UI + una sola superficie di controlli | Meno pulsanti duplicati e meno re-render percepiti |

Il fast path non sostituisce l'agente: domande, ambiguità, conferme e richieste multi-step passano ancora dal modello. È un “intent recognition + tool espliciti” per i comandi che in cucina devono essere immediati.

---

## 6. Database — Supabase schema `public`

### 6.1 Tabelle

| Tabella | Scopo |
|---|---|
| `recipes` | Anagrafica ricetta, codice Cooki, resa, porzione |
| `recipe_versions` | Versione verbose + synthetic + JSON normalizzato + stato |
| `steps` | 8 step R04 con target, macchinario, descrizioni |
| `substeps` | Dettaglio human/machine, tempi ideali, pesi |
| `ingredients` | BOM con quantità e percentuali |
| `executions` | Lotto, batch, macchinari, stato, step corrente, agent state |
| `step_executions` | Stato per step, chef, start/end, durata reale, note |
| `timer_events` | Eventi `started/stopped` con payload |
| `chat_messages` | Cronologia conversazione per esecuzione |
| `sheets_sync_runs` | Log sincronizzazioni |
| `embeddings` | Chunk RAG + vettore 1536 |
| `recipe_step_averages` | Medie reali per step |

### 6.2 pgvector

```sql
create extension if not exists vector;

create table public.embeddings (
  id uuid primary key default gen_random_uuid(),
  entity_type text not null,
  entity_id uuid,
  recipe_id uuid references public.recipes(id) on delete cascade,
  content text not null,
  metadata jsonb not null default '{}'::jsonb,
  embedding vector(1536)
);

create index embeddings_vector_idx
  on public.embeddings using hnsw (embedding vector_cosine_ops);
```

Funzione di retrieval:

```sql
create or replace function public.match_embeddings(
  query_embedding vector(1536),
  match_recipe_id uuid default null,
  match_entity_type text default null,
  match_count integer default 5
)
returns table (...)
language sql stable
as $$
  select ..., 1 - (e.embedding <=> query_embedding) as similarity
  from public.embeddings e
  where (match_recipe_id is null or e.recipe_id = match_recipe_id)
    and (match_entity_type is null or e.entity_type = match_entity_type)
  order by e.embedding <=> query_embedding
  limit greatest(match_count, 1);
$$;
```

### 6.3 RLS

La migration abilita RLS su tutte le tabelle. Il backend usa la **service role** e bypassa RLS; il browser non ha accesso diretto. Per un client Supabase autenticato si aggiungono policy `select` per ruolo.

### 6.4 Seed e reset

- `scripts/seed_recipes.py`: ricetta R04, 10 ingredienti, 8 step, substep, versione attiva, esecuzione demo, step 1–3 completati, step 4 corrente.
- `scripts/rebuild_knowledge_base.py`: 20 chunk RAG con embedding reali.
- `scripts/reset_demo.py`: ripristina lo stato pitch via API.
- `POST /api/demo/reset`: stessa logica, usata dal pulsante ↺; ripristina anche target standard e lotto `LOT-R04-2026-01`.
- `POST /api/demo/restart`: riavvio completo dallo step 1, mantiene chat e ricetta.

### 6.5 Timer event model

`timer_events` è la fonte di verità dei timer:

| Campo | Uso |
|---|---|
| `event_type` | `started`, `paused`, `resumed`, `stopped` |
| `occurred_at` | ordinamento e calcolo intervalli |
| `payload.elapsed_seconds` | snapshot alla pausa |
| `payload.duration_seconds` | durata allo stop |
| `payload.reset` | marker di reset compatibile |
| `payload.adjust_delta_seconds` | correzione positiva/negativa |

`compute_timer_state()` ricostruisce lo stato per il bundle e per i tool. Questo permette pausa, ripresa e correzioni senza aggiungere colonne a `step_executions`.

### 6.6 Vincoli noti del progetto esistente

Il DB R04 già creato ha check constraint che accettano:

- `recipe_versions.source = 'cooki'`;
- `recipe_versions.approval_status IN ('approved', 'rejected', 'proposed')`;
- `sheets_sync_runs.status IN ('ok', 'error')`.

Il backend rispetta questi vincoli:

- salva `source='cooki'` e conserva l'origine reale in `normalized_json.requested_source`;
- usa `approval_status='proposed'` per le versioni generate dalla demo;
- usa `status='ok'` anche per la sync simulata, con il dettaglio “modalità demo” nel messaggio.

La migration nuova non impone questi vincoli: sono un retaggio del primo schema.

---

## 7. RAG

### 7.1 Cosa viene indicizzato

Per R04 vengono generati 20 chunk:

| Tipo | Quantità | Contenuto |
|---|---|---|
| `recipe_overview` | 1 | Codice, resa, porzione, BOM sintetica |
| `step` | 16 | 8 step × 2 modalità (verbose/synthetic), con alias, macchinario, target |
| `ingredients_bom` | 1 | Distinta base completa, porzionamento, packs |
| `equipment` | 1 | Macchinari e step associati |
| `recipe_version` | 1 | Procedura sintetica della versione attiva |

Ogni chunk ha `metadata` con `recipe_code`, `step_id`, `position`, `mode`, `machinery`.

### 7.2 Embedding

- Modello: `text-embedding-3-small` (1536 dimensioni).
- Endpoint: `https://opencode.ai/inference/go/openai/v1/embeddings`.
- Batch da 16 input.
- Il vettore viene salvato in `public.embeddings.embedding`.

### 7.3 Retrieval

Percorso a tre livelli:

1. **pgvector RPC** `match_embeddings` se la migration è applicata;
2. **cosine in Python** sugli stessi vettori se la RPC non è disponibile (caso attuale del DB R04 pre-migration);
3. **lexical scoring** se anche gli embedding non sono disponibili.

Filtri: `recipe_id`, `step_id`, `mode` (`verbose|synthetic|both`).  
Risultato: top 5 chunk con score, tipo entità, posizione, contenuto.

### 7.4 Grounding

Il system prompt impone:

- usare `search_recipe_knowledge` per procedure/tempi/ingredienti/macchinari;
- non inventare dati;
- dichiarare quando un dato non esiste;
- usare `get_recipe_info` per quantità precise e `get_execution_state` per lo stato live.

### 7.5 Limiti demo

- Il corpus è una sola ricetta (R04). Il modello di dati è già multi-ricetta.
- La knowledge base non contiene FAQ o note operative extra: si aggiungono come nuovi chunk con `entity_type='note'`.
- La similarità è calcolata su 20 chunk: la cosine in Python è istantanea. Con migliaia di chunk va usata la RPC pgvector + indice HNSW.

---

## 8. Integrazioni

### 8.1 OpenCode Go

| Uso | Endpoint | Modello |
|---|---|---|
| Chat + tool calling | `/v1/chat/completions` | `deepseek-v4.1-flash` |
| Embedding | `/openai/v1/embeddings` | `text-embedding-3-small` |

Configurazione:

```env
OPENCODE_API_KEY=...
OPENCODE_BASE_URL=https://opencode.ai/inference/go
OPENCODE_MODEL=deepseek-v4.1-flash
OPENCODE_EMBEDDING_MODEL=text-embedding-3-small
```

### 8.2 Supabase

- **PostgREST** per CRUD e RPC (`httpx` + service role).
- **Realtime** non necessario per la demo: la UI usa il WebSocket FastAPI, che è l'opzione A del tech stack. La migration abilita comunque la publication per un uso futuro.
- **Auth**: non usata nella demo. Per produzione: Supabase Auth + RLS per ruolo.

### 8.3 Google Sheets

- Service account + `google-api-python-client`.
- Se configurato: append su `ExecutionLog!A:Z`.
- Se non configurato: sync simulata, messaggio esplicito in chat, log in `sheets_sync_runs` con stato `ok`.
- La sync è asincrona rispetto alla risposta? Nella demo è await, ma il tool risponde in ~1s perché la simulazione è locale. Con Google reale si può spostare in background.

### 8.4 Speech-to-text

- **Primario**: Deepgram `nova-2` streaming via `WS /ws/stt`.
  - Browser → backend: PCM Int16 16 kHz mono (AudioWorklet, fallback ScriptProcessor).
  - Backend → Deepgram: `linear16`, `interim_results`, `smart_format`, `language=it`, `endpointing=300`.
  - Deepgram → backend → browser: partial/final transcripts.
  - Alla seconda pressione (toggle): `finalize` → final transcript → `POST /api/commands` automatico.
- **Fallback**: Web Speech API del browser (`STT_PROVIDER=webspeech` o chiave assente).
- **Debug/audio registrato**: `POST /api/stt` con Deepgram REST.
- **Configurazione**: `/api/stt/config` e `capabilities.stt` nel bootstrap.
- **Sicurezza**: la chiave Deepgram resta nel backend; il browser non la riceve.

Deepgram è stato validato con un WAV italiano generato localmente: trascrizione `Avvia il timer per lo Step 4: Preparazione del curry`, poi comando eseguito dall’agente.

---

## 9. Flussi demo

| # | Comando | Tool | Risultato atteso |
|---|---|---|---|
| 1 | “Quanto dura la cottura del riso?” | RAG | “18 minuti in pressione, step target 38 minuti, brasiera 150 L” |
| 2 | “Avvia il timer per lo step 4, Curry preparation” | `start_step_timer` | Step 4 `IN CORSO`, timer live, chat di conferma |
| 3 | “Metti in pausa il timer” | `pause_step_timer` | Timer congelato, step ancora in corso |
| 4 | “Aggiungi due minuti al timer” | `adjust_step_timer` | Timer corretto, badge e countdown aggiornati |
| 5 | “Riprendi il timer” | `resume_step_timer` | Timer riparte dal tempo corretto |
| 6 | “Azzera il timer” | `reset_step_timer` | Timer a zero, step non completato |
| 7 | “Ferma il timer del curry” | `stop_step_timer` | Durata reale, step 4 completato, step 5 pronto |
| 8 | “Salta questo step” | `skip_step` | Step `SKIPPED`, avanzamento |
| 9 | “Torna allo step precedente” | `revert_to_previous_step` | Step precedente riaperto, timer azzerato |
| 10 | “Ricomincia da capo” | `restart_execution` | Tutti gli step pronti dallo step 1 |
| 11 | “Annota che il riso era troppo cotto” | `add_step_note` | Nota timestampata |
| 12 | “Scala la ricetta per 20 porzioni” | `scale_recipe_quantities` | Quantità ricalcolate, nessuna scrittura |
| 13 | “Imposta il target dello step 5 a 25 minuti” | `set_step_target_time` | Target aggiornato |
| 14 | “Salva i tempi di questa esecuzione come nuova versione” | `save_recipe_version` | Versione `proposed`, timeline invariata |
| 15 | “Aggiorna la ricetta con la media dei tempi” | `update_recipe_average_times` | Medie per step, badge “media” in timeline |
| 16 | “Sincronizza questa esecuzione su Google Sheets” | `sync_execution_to_google_sheets` | Sync reale o simulata + evento |

Flussi di robustezza:

- timer già attivo → il tool risponde “già attivo da …”;
- stop senza timer → errore chiaro, il modello spiega;
- step inesistente → elenco step disponibili;
- LLM giù → fallback deterministico;
- WebSocket giù → polling.

---

## 10. Sicurezza e privacy

| Aspetto | Demo | Produzione |
|---|---|---|
| Chiavi | `.env` locale, `.gitignore` | Secret manager |
| DB | service role solo backend | service role + RLS + auth |
| Browser | nessuna credenziale DB | Supabase Auth / JWT |
| LLM | OpenCode Go | policy provider, ZDR, regioni |
| Voce | Deepgram streaming via backend proxy (chiave server-side); Web Speech fallback | Deepgram/Azure con DPA e regioni concordate |
| Log | log strutturati base | tracing + redazione PII |
| Dati | R04 demo | anonimizzazione, retention |

---

## 11. Metriche di successo della demo

Dal documento originale, con stato attuale:

| Metrica | Stato |
|---|---|
| Il pulsante/tasto attiva la registrazione | ✅ toggle `F8` + Deepgram/Web Speech |
| Trascrizione in tempo reale | ✅ Deepgram partial + final |
| Il comando vocale viene inviato automaticamente | ✅ alla seconda pressione |
| L'agente risponde a una domanda sulla ricetta | ✅ RAG + DeepSeek |
| L'agente avvia un timer | ✅ tool + DB + WS |
| L'agente ferma un timer | ✅ durata reale + avanzamento |
| La timeline aggiorna lo step corrente | ✅ |
| Il DB viene aggiornato | ✅ Supabase |
| Google Sheets viene sincronizzato | 🟡 reale se configurato, altrimenti simulato |
| La ricetta può essere aggiornata con le medie | ✅ |
| Pausa/resume/reset/correzione timer | ✅ tool + UI |
| Revert, skip, restart esecuzione | ✅ tool + UI |
| Latenza voice→text < 2s | ✅ Deepgram streaming (rete permettendo) |
| Comando operativo esplicito reattivo | ✅ fast path ~2–3 s |
| Domanda informativa contenuta | ✅ ~4–6 s, cache RAG dalla seconda |
| Step/substep corrente prioritario | ✅ focus card + timer + auto-expand |
| Timer non sovrapposto ai controlli | ✅ layout a griglia |
| Tema chiaro/scuro | ✅ next-themes |
| Errori gestiti con messaggi semplici | ✅ fallback + toast |

---

## 12. Roadmap verso produzione

1. **Auth e ruoli**: Supabase Auth, policy RLS per `chef`, `supervisor`, `admin`.
2. **Multi-ricetta**: selector ricetta/esecuzione in header, knowledge base per ricetta.
3. **Timer server-side**: job scheduler per notifiche di scadenza e auto-advance opzionale.
4. **Deepgram in produzione**: gestione retry/reconnect, keyterm prompting, lingua per tenant, metriche di latenza/costo; il flusso streaming PCM è già implementato.
5. **Google Sheets reale**: service account, background task, retry, conflict handling.
6. **Multi-lotto**: dashboard lotti, confronto tempi, ciclo di vita (preparazione → abbattimento → spedizione).
7. **Osservabilità**: Langfuse/LangSmith, tracing tool, metriche latenza/costo, alert.
8. **Offline-first**: cache locale dell'esecuzione, coda comandi, sync su riconnessione.
9. **Test**: unit test tool, integration test Supabase, E2E Playwright sui 7 flussi.
10. **Deploy**: Docker Compose + Render/Railway/Fly.io, oppure Vercel (frontend) + Fly.io (backend).

### 12.1 Script di avvio e stop

La demo include script operativi multipiattaforma:

- `scripts/dev.ps1` — avvio Windows (dev o `-Prod`), scrive i PID in `.logs/`.
- `scripts/dev.sh` — avvio macOS/Linux (dev o `--prod`), scrive i PID in `.logs/`.
- `scripts/stop.ps1` — stop cross-platform PowerShell 7+: `Get-NetTCPConnection` su Windows, `lsof` + `kill` su macOS/Linux.
- `scripts/stop.sh` — stop macOS/Linux senza PowerShell 7.

Le porte di default sono **3000** (frontend) e **8000** (backend); `stop.ps1 -Force` / `stop.sh` gestiscono anche i processi residui.

---

## 13. Matrice configurazione

| Variabile | Richiesta | Default | Note |
|---|---|---|---|
| `SUPABASE_URL` | ✅ | — | |
| `SUPABASE_SERVICE_ROLE_KEY` | ✅ | — | solo backend |
| `OPENCODE_API_KEY` | ✅ | — | Go |
| `OPENCODE_BASE_URL` | — | `https://opencode.ai/inference/go` | |
| `OPENCODE_MODEL` | — | `deepseek-v4.1-flash` | |
| `OPENCODE_EMBEDDING_MODEL` | - | `text-embedding-3-small` | |
| `OPENCODE_REASONING_EFFORT` | - | `low` | `low` riduce la latenza |
| `RAG_USE_PGVECTOR_RPC` | - | `false` | `true` dopo la migration `match_embeddings` |
| `DEFAULT_RECIPE_ID` | - | auto | |
| `DEFAULT_EXECUTION_ID` | — | auto | |
| `DEMO_LOTTO` | — | `LOT-R04-2026-01` | ripristinato dal reset |
| `STT_PROVIDER` | — | `auto` | `auto` / `deepgram` / `webspeech` |
| `DEEPGRAM_API_KEY` | — | — | abilita Deepgram streaming |
| `DEEPGRAM_MODEL` | — | `nova-2` | |
| `DEEPGRAM_LANGUAGE` | — | `it` | |
| `DEEPGRAM_SAMPLE_RATE` | — | `16000` | PCM Int16 mono |
| `GOOGLE_SPREADSHEET_ID` | — | — | opzionale |
| `GOOGLE_SERVICE_ACCOUNT_FILE` | — | — | opzionale |
| `CORS_ORIGINS` | — | localhost:3000 | |
| `AGENT_MAX_TOOL_ITERATIONS` | — | 6 | |
| `AGENT_TEMPERATURE` | — | 0.15 | |
| `NEXT_PUBLIC_API_URL` | — | `http://127.0.0.1:8000` | frontend |
| `NEXT_PUBLIC_WS_URL` | — | derivato | frontend |
| `NEXT_PUBLIC_PTT_KEY` | — | `F8` | tasto toggle |
| `NEXT_PUBLIC_PTT_MODE` | — | `toggle` | `toggle` o `hold` |
