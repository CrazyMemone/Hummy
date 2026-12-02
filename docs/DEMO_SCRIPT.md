# Hummy — Copione demo per il pitch

Durata target: **4–6 minuti**.  
Obiettivo: mostrare che l'agente non è un chatbot, ma un **sistema operativo di cucina** che legge, decide, agisce e aggiorna la timeline.

---

## 0. Pre-flight (5 minuti prima)

Avvio rapido:

```powershell
# Windows
.\scripts\dev.ps1 -Prod
# stop
.\scripts\stop.ps1
```

```bash
# macOS
bash scripts/dev.sh --prod
# stop
bash scripts/stop.sh
```

- [ ] Backend attivo: `http://127.0.0.1:8000/api/health` → `status: ok`
- [ ] Frontend attivo in produzione: `npm run build && npm run start` → `http://localhost:3000`
- [ ] `Live` verde nell'header (WebSocket connesso)
- [ ] Badge PTT `DEEPGRAM · IT` visibile (se appare `Web Speech`, controlla la chiave)
- [ ] Tasto PTT `F8` testato in Chrome/Edge (oppure pedale configurato su `F8`/`F13` con modalità hold)
- [ ] Microfono autorizzato e livello visibile nella barra PTT
- [ ] Focus card in alto leggibile: è lì che stanno i controlli primari; la timeline sotto è visualizzazione
- [ ] Stato pulito: pulsante ↺ nell'header oppure `python scripts/reset_demo.py`
- [ ] Zoom browser al 100%, finestra 1600×1000 o fullscreen
- [ ] Tema scuro o chiaro scelto in base al proiettore (toggle ☀/☾)
- [ ] Volume di sistema attivo se vuoi usare il TTS
- [ ] Connessione internet stabile (Deepgram + OpenCode Go + Supabase)

Stato atteso dopo il reset:

- Ricetta **R04 — GRAIN SALAD**, lotto `LOT-R04-2026-01`
- Step 1–3 completati
- Step 4 **Curry preparation** corrente e pronto
- Timer spenti
- Chat con un solo messaggio di benvenuto
- Timeline con 3/8 step completati (38%)

---

## 1. Apertura (30 secondi)

> “Nelle cucine di produzione il problema non è avere le ricette: è avere il dato giusto **nel momento in cui serve**, senza interrompere il lavoro con le mani occupate. Hummy è un sous-chef AI che parla con l'operatore, recupera la conoscenza della ricetta e agisce direttamente sulla produzione.”

Indica lo schermo:

> “A sinistra l'agente, a destra la timeline reale del lotto. Ogni azione dell'agente aggiorna la timeline in tempo reale.”

---

## 2. Domanda informativa + RAG (45 secondi)

**Azione:** premi `F8` (o il pulsante PTT), chiedi:

> “Quanto dura la cottura del riso e che macchinario serve?”

Poi premi di nuovo `F8` per terminare e inviare.

**In alternativa:** clicca il suggerimento “Quanto dura la cottura del riso?”.

**Cosa succede:**

1. Lo stato passa a **In ascolto** → **Trascrizione** → **Sto pensando**.
2. La trascrizione parziale arriva da Deepgram in tempo reale. I primi campioni sono già bufferizzati durante l’handshake e l’ultima coda viene inviata prima del `finalize`, quindi non si perdono inizio/fine frase.
3. Alla seconda pressione il comando viene inviato **automaticamente**.
4. Compare il tool `RAG ricetta`.
5. La risposta cita 18 minuti in pressione, step target 38 minuti, brasiera da 150 L.

**Frase da dire:**

> “Non sta inventando: sta leggendo la knowledge base della ricetta R04, indicizzata con embedding in Supabase. La voce passa da Deepgram streaming e il comando parte da solo quando premo di nuovo il tasto.”

---

## 3. Azione: avvio timer (60 secondi)

**Azione:** pedale o click su “Avvia il timer del curry”.

> “Avvia il timer per lo step 4, Curry preparation.”

**Cosa succede:**

1. Tool `Avvio timer`.
2. La **focus card** in alto passa a `In corso` con bordo ambra e glow.
3. Il timer parte a `00:00:00` e scorre ogni secondo; il substep attivo è mostrato con timer e pulsanti pausa/Fatto.
4. La timeline sotto mostra l'avanzamento complessivo dello step e dei substep, senza duplicare i controlli.
5. La chat conferma l'azione.

**Frase da dire:**

> “Qui non c'è solo una risposta: c'è una scrittura sul database. `step_executions` e `timer_events` sono aggiornati, e il WebSocket ha spinto l'evento a tutti i client connessi. Se un supervisore apre la dashboard su un altro dispositivo, vede lo stesso timer.”

> Nota performance: i comandi espliciti passano dal fast path deterministico e rispondono in ~2–3 secondi; le domande informative usano il modello con pre-retrieval e cache. Non serve aspettare 8 secondi.

---

## 3b. Controllo operativo in tempo reale (opzionale, 45 secondi)

Con il timer attivo, mostra i controlli QoL:

> “Metti in pausa il timer.”

Poi:

> “Aggiungi due minuti.”

Poi:

> “Riprendi il timer.”

Infine:

> “Azzera il timer.”

**Cosa succede:** pausa, correzione e reset **non completano** lo step. Il timer resta in corso/in pausa e la timeline riflette il nuovo tempo. È il controllo che un supervisore ha in cucina quando un passaggio richiede più tempo del previsto.

---

## 4. Stop timer + avanzamento (45 secondi)

**Azione:** click su **“Ferma e completa”** oppure:

> “Ferma il timer del curry.”

**Cosa succede:**

1. La durata reale viene salvata.
2. Lo step 4 diventa **COMPLETATO** con delta vs target.
3. Lo step 5 **Mixing of lentils in curry** diventa corrente e pronto.
4. La chat spiega il prossimo step.

**Frase da dire:**

> “Il tempo reale alimenta lo storico. È questo che permette a Hummy di imparare: non un modello che “sa cucinare”, ma un sistema che misura la produzione reale.”

---

## 4b. Recupero e riavvio (opzionale, 30 secondi)

> “Torna allo step precedente.”

> “Ricomincia da capo.”

**Cosa succede:** il primo comando riapre lo step precedente e resetta il timer; il secondo riporta l’intera esecuzione allo step 1, lasciando chat e ricetta. Utile per gestire un errore operativo o ripartire durante il pitch.

---

## 5. La ricetta che impara (60 secondi)

**Azione:** chiedi:

> “Aggiorna la ricetta con la media dei tempi degli step completati.”

**Cosa succede:**

1. Tool `Medie tempi`.
2. `recipe_step_averages` viene popolata.
3. In timeline compaiono i badge “media” sugli step.
4. La chat distingue i target dalle medie reali.

**Frase da dire:**

> “La ricetta smette di essere un documento statico. Diventa un modello operativo che si aggiorna con i tempi reali di ogni lotto.”

---

## 6. Versione e sync (45 secondi)

**Azione:** chiedi:

> “Salva i tempi di questa esecuzione come nuova versione.”

Poi:

> “Sincronizza questa esecuzione su Google Sheets.”

**Cosa succede:**

1. Nuova `recipe_version` in stato `proposed`.
2. Sync: reale se il service account è configurato, altrimenti **simulata** con messaggio esplicito.
3. Evento realtime e log in `sheets_sync_runs`.

**Frase da dire:**

> “La versione non viene approvata automaticamente: nasce come proposta. È il supervisore a decidere. Lo stesso vale per la sync: la demo dichiara chiaramente quando sta simulando e quando scrive davvero sul foglio.”

> ⚠️ Se la sync è simulata, **non dire** “abbiamo scritto su Google Sheets”. Dì: “il flusso di sincronizzazione è pronto; in demo viene simulato, con la stessa struttura di dati che andrebbe sul foglio”.

---

## 7. Chiusura (45 secondi)

Torna sulla dashboard completa e riassumi i tre livelli:

1. **Conoscenza** — RAG su ricette, step, substep, BOM, macchinari.
2. **Azione** — tool calling su timer, step, versioni, medie, sync.
3. **Contesto** — timeline realtime, stato agente, voce, fallback.

**Frase di chiusura:**

> “Hummy non sostituisce il cuoco. Gli toglie di mezzo le interruzioni: la ricetta, il timer, il dato e l'aggiornamento sono a portata di voce, mentre le mani restano libere.”

---

## 8. Se qualcosa va storto

| Problema | Cosa fare | Cosa dire |
|---|---|---|
| Il modello è lento | Aspetta 2–3s, lo stato “Sto pensando” è visibile | “Sta recuperando il contesto della ricetta.” |
| OpenCode Go non risponde | La risposta arriva dal fallback deterministico | “Abbiamo un fallback locale: le azioni demo restano disponibili anche senza modello.” |
| Microfono non parte | Usa l'input testuale o i suggerimenti | “La voce è il canale principale, il testo è il fallback.” |
| Badge “Web Speech” invece di Deepgram | Controlla `DEEPGRAM_API_KEY`, `STT_PROVIDER=auto` e `/api/stt/config`; riavvia il backend | “Il canale Deepgram è configurabile; il fallback browser resta disponibile.” |
| Deepgram 401/403 | Chiave errata o scaduta | “Il provider voce richiede una chiave valida; il resto della demo funziona.” |
| Trascrizione vuota | Parla dopo il primo press, premi di nuovo per inviare | “La trascrizione resta attiva finché non chiudo il comando.” |
| Pedale non riconosciuto | Usa il pulsante software | “Il pedale è un’opzione, non un requisito.” |
| WebSocket cade | L'header mostra “Offline”, il polling aggiorna | “Il sistema continua a funzionare con polling.” |
| Sync Sheets non configurata | Mostra il messaggio “modalità demo” | “Il flusso è pronto; in demo è simulato.” |
| Step sbagliato | Usa “Ferma il timer” o il pulsante manuale | “L’operatore mantiene sempre il controllo.” |
| Demo disordinata | Pulsante ↺ nell'header | “Ripristino lo stato iniziale in un secondo.” |

---

## 9. Domande probabili degli investitori

**“Usate OpenAI?”**  
> “No. Il modello è DeepSeek V4.1 Flash via OpenCode Go, con embedding sempre via OpenCode. Il layer è OpenAI-compatible, quindi possiamo cambiare provider senza riscrivere l'agente.”

**“Dove stanno i dati?”**  
> “Su Supabase Postgres, schema public, con pgvector per il RAG. Il browser non accede al database: solo il backend con service role.”

**“Cosa succede se il modello sbaglia?”**  
> “I tool sono espliciti e validati. Se lo step è ambiguo, l'agente chiede conferma. Se il modello è giù, il router deterministico copre i flussi demo. E l'operatore ha sempre i pulsanti manuali.”

**“È già multi-ricetta?”**  
> “Il modello dati è multi-ricetta. La demo è focalizzata su R04 per raccontare un flusso completo. L'estensione è selezione ricetta + knowledge base per ricetta.”

**“Quanto costa per comando?”**  
> “Frazioni di centesimo con DeepSeek Flash. Il piano Go include una allowance mensile. In produzione possiamo passare a Console pay-as-you-go o a un modello self-hosted per i clienti privacy-sensitive.”

**“Come scalate la voce?”**  
> “La demo usa già Deepgram Nova-2 streaming: il browser invia PCM 16 kHz a un proxy WebSocket FastAPI, che tiene la chiave lato server e restituisce partial/final. Il PTT è toggle: la trascrizione continua finché non premi di nuovo, poi il comando parte automaticamente. Per clienti privacy-sensitive possiamo passare ad Azure Speech o a un modello locale, mantenendo lo stesso contratto `POST /api/commands`.”

---

## 10. Reset per il prossimo pitch

Click su ↺ nell'header → “Ripristina”.

Oppure:

```bash
python scripts/reset_demo.py
```

Il reset:

- riporta l'esecuzione allo step 4;
- step 1–3 completati;
- timer spenti;
- chat pulita;
- medie azzerate;
- target standard ripristinati dalla versione approvata;
- lotto riportato a `LOT-R04-2026-01`;
- versioni `proposed` rimosse;
- versione approvata `v1.0-R04-active` riattivata.

“Ricomincia da capo” è diverso: azzera tutti gli step, porta l’esecuzione allo step 1 e mantiene la chat.
