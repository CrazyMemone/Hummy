# Humamy Sous-Chef AI

Assistente AI multimodale per cucina professionale con dashboard realtime.

## Struttura
- `scripts/seed_recipes.py`: popolamento DB Supabase con ricetta R04 - Grain Salad.
- `backend/`: API FastAPI e agente AI.
- `frontend/`: dashboard React + Vite con Supabase Realtime.
- `docs/`: diagrammi UML e documentazione tecnica.

## Avvio rapido
1. `cp .env.example .env` e compila le chiavi ricevute nel gruppo.
2. `python3 -m venv venv && source venv/bin/activate`
3. `pip install -r requirements.txt`
