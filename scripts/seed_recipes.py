import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE_KEY"]

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


def get_embedding(text: str) -> list[float]:
    return [0.0] * 1536


def seed():
    print("Avvio seeding database Humamy con ricetta reale R04 - GRAIN SALAD...")

    # 1. Ricetta principale (da R04-Tabella 1.csv)
    recipe_data = {
        "cooki_recipe_id": "R04",
        "name": "GRAIN SALAD",
        "slug": "r04-grain-salad",
        "description": (
            "Status: ACTIVE. BOM/Batch Size: 176.146 g | Yield finale: 136.464,61 g (77,47%) | "
            "Loss: 39.681,39 g (22,53%). Porzione standard: 140 g riso + 220 g curry = 360 g "
            "(in tabella AVG PORTION WEIGHT = 350 g, PACKS/BATCH = 503 da confermare su lot_measurements.csv)."
        ),
        "default_yield_g": 136464.61,
        "default_portion_g": 360
    }
    recipe_res = supabase.table("recipes").upsert(recipe_data, on_conflict="slug").execute()
    recipe = recipe_res.data[0]
    recipe_id = recipe["id"]
    print(f"Ricetta creata: {recipe['cooki_recipe_id']} - {recipe['name']} ({recipe_id})")

    # Pulizia eventuali dati precedenti della stessa ricetta (rende lo script ripetibile)
    supabase.table("ingredients").delete().eq("recipe_id", recipe_id).execute()
    supabase.table("embeddings").delete().eq("recipe_id", recipe_id).execute()

    # 2. Ingredienti esatti (QTY_INITIAL g e QTY_FINAL g riportata in nota)
    ingredients_data = [
        {"recipe_id": recipe_id, "name": "Water", "quantity_g": 86304.30, "percentage": 49.00, "note": "Peso finale post-cottura: 8.398,01 g (assorbita da riso e lenticchie)"},
        {"recipe_id": recipe_id, "name": "Black Rice", "quantity_g": 26340.63, "percentage": 14.95, "note": "Peso finale cotto: 51.364,23 g"},
        {"recipe_id": recipe_id, "name": "Cauliflower", "quantity_g": 26340.63, "percentage": 14.95, "note": "Peso finale cotto: 25.287,01 g"},
        {"recipe_id": recipe_id, "name": "Pumpkin", "quantity_g": 13170.32, "percentage": 7.48, "note": "Peso finale cotto: 12.511,80 g"},
        {"recipe_id": recipe_id, "name": "Black Lentils", "quantity_g": 11930.76, "percentage": 6.77, "note": "Peso finale cotto: 26.844,20 g"},
        {"recipe_id": recipe_id, "name": "Extra Virgin Olive Oil", "quantity_g": 4338.46, "percentage": 2.46, "note": "Peso finale: 4.338,46 g"},
        {"recipe_id": recipe_id, "name": "Leeks", "quantity_g": 4260.98, "percentage": 2.42, "note": "Peso finale: 4.260,98 g"},
        {"recipe_id": recipe_id, "name": "Coconut Milk Powder", "quantity_g": 2634.06, "percentage": 1.50, "note": "Peso finale: 2.634,06 g"},
        {"recipe_id": recipe_id, "name": "Curry", "quantity_g": 498.15, "percentage": 0.28, "note": "Peso finale: 498,15 g"},
        {"recipe_id": recipe_id, "name": "Iodised Salt", "quantity_g": 327.71, "percentage": 0.19, "note": "Peso finale: 327,71 g"}
    ]
    supabase.table("ingredients").insert(ingredients_data).execute()

    # 3. Gli 8 Process Steps reali
    steps_payload = [
        {
            "recipe_id": recipe_id,
            "position": 1,
            "title": "Ingredients weighing",
            "description_verbose": "Pesatura completa di tutti i 10 ingredienti della distinta base per un totale lordo di 176.146 g.",
            "description_synthetic": "Pesare tutti gli ingredienti (totale 176,15 kg).",
            "target_time_seconds": 60 * 60,
            "timer_required": True,
            "machinery": "Bilancia / Banco prep",
            "yield_g": 176146.0
        },
        {
            "recipe_id": recipe_id,
            "position": 2,
            "title": "Rice preparation",
            "description_verbose": "Risciacquo del riso nero (26.340,63 g), cottura sotto pressione nella brasiera da 150 L per 18 minuti con la quantità d'acqua prevista, scarico e pulizia (20 min). Tempo complessivo stimato blocco: 80 min (38 min netti cottura+pulizia).",
            "description_synthetic": "Risciacquare riso nero, cuocere in pressione 18 min in brasiera 150 L, scaricare e pulire.",
            "target_time_seconds": 38 * 60,
            "timer_required": True,
            "machinery": "150 L braising pan",
            "yield_g": 51364.23
        },
        {
            "recipe_id": recipe_id,
            "position": 3,
            "title": "Lentils preparation",
            "description_verbose": "Risciacquo delle lenticchie nere (11.930,76 g), cottura sotto pressione nella doppia brasiera 50+50 L per 14 minuti con l'acqua prevista, scarico e pulizia (30 min). Tempo complessivo stimato blocco: 90 min (44 min netti cottura+pulizia).",
            "description_synthetic": "Risciacquare lenticchie nere, cuocere in pressione 14 min in doppia brasiera 50+50 L, scaricare e pulire.",
            "target_time_seconds": 44 * 60,
            "timer_required": True,
            "machinery": "Double braising pan 50+50 L",
            "yield_g": 26844.20
        },
        {
            "recipe_id": recipe_id,
            "position": 4,
            "title": "Curry preparation",
            "description_verbose": "Scaldare olio EVO (4.338,46 g) e curry (498,15 g) nella brasiera da 150 L a 140°C per 3 minuti; aggiungere porri (4.260,98 g) e zucca (13.170,32 g) e rosolare per 2 minuti; unire acqua, latte di cocco in polvere (2.634,06 g), cavolfiore (26.340,63 g) e sale iodato (327,71 g), quindi cuocere a 180°C per 4–5 minuti e spegnere la brasiera.",
            "description_synthetic": "Brasiera 150 L: olio e curry 3 min a 140°C; porri e zucca 2 min; aggiungere acqua, cocco in polvere, cavolfiore e sale, cuocere 4–5 min a 180°C e spegnere.",
            "target_time_seconds": 10 * 60,
            "timer_required": True,
            "machinery": "150 L braising pan",
            "yield_g": 58254.18
        },
        {
            "recipe_id": recipe_id,
            "position": 5,
            "title": "Mixing of lentils in curry",
            "description_verbose": "Aggiungere le lenticchie nere cotte (26.844,20 g) nella brasiera da 150 L con il curry e mescolare accuratamente affinché assorbano i liquidi, quindi scaricare e pulire (20 min).",
            "description_synthetic": "Unire le lenticchie al curry in brasiera, mescolare per assorbire i liquidi, scaricare e pulire (20 min).",
            "target_time_seconds": 20 * 60,
            "timer_required": True,
            "machinery": "150 L braising pan",
            "yield_g": 85100.38
        },
        {
            "recipe_id": recipe_id,
            "position": 6,
            "title": "Portioning of rice and curry",
            "description_verbose": "Porzionare ogni vaschetta con 140 g di riso nero e 220 g di curry (360 g totali per porzione; nota: verificare peso medio 350 g vs 360 g). Tempo stimato: 300 min.",
            "description_synthetic": "Porzionare 140 g di riso nero e 220 g di curry per vaschetta (360 g totali).",
            "target_time_seconds": 300 * 60,
            "timer_required": False,
            "machinery": "Linea porzionamento",
            "yield_g": 136464.61
        },
        {
            "recipe_id": recipe_id,
            "position": 7,
            "title": "Blast chilling",
            "description_verbose": "Abbattimento rapido delle porzioni nell'abbattitore (target temperatura Sheet1: -18°C, tempo stimato: 200 min).",
            "description_synthetic": "Abbattere le porzioni in blast chiller (-18°C).",
            "target_time_seconds": 200 * 60,
            "timer_required": True,
            "machinery": "Blast chiller",
            "yield_g": 136464.61
        },
        {
            "recipe_id": recipe_id,
            "position": 8,
            "title": "Packaging",
            "description_verbose": "Preparazione, scarico dall'abbattitore e confezionamento delle singole porzioni tramite confezionatrice Flow-pack (tempo stimato: 100 min).",
            "description_synthetic": "Scaricare dall'abbattitore e confezionare le porzioni singole in Flow-pack.",
            "target_time_seconds": 100 * 60,
            "timer_required": False,
            "machinery": "Flow-pack packer",
            "yield_g": 136464.61
        }
    ]
    steps_res = supabase.table("steps").upsert(steps_payload, on_conflict="recipe_id,position").execute()
    steps = sorted(steps_res.data, key=lambda x: x["position"])

    # 4. Substeps (distinzione human vs machine)
    substeps_payload = [
        {"step_id": steps[1]["id"], "position": 1, "description": "Rinsing & loading rice", "ideal_time_seconds": 600, "weight_g": 26340.63, "resource_mode": "human", "machinery": "150 L braising pan"},
        {"step_id": steps[1]["id"], "position": 2, "description": "Pressure cooking of rice (18 min)", "ideal_time_seconds": 18 * 60, "weight_g": 51364.23, "resource_mode": "machine", "machinery": "150 L braising pan"},
        {"step_id": steps[1]["id"], "position": 3, "description": "Unloading & Cleaning (20 min)", "ideal_time_seconds": 20 * 60, "weight_g": 51364.23, "resource_mode": "human", "machinery": "150 L braising pan"},

        {"step_id": steps[2]["id"], "position": 1, "description": "Rinsing & loading lentils", "ideal_time_seconds": 600, "weight_g": 11930.76, "resource_mode": "human", "machinery": "Double braising pan 50+50 L"},
        {"step_id": steps[2]["id"], "position": 2, "description": "Pressure cooking of lentils (14 min)", "ideal_time_seconds": 14 * 60, "weight_g": 26844.20, "resource_mode": "machine", "machinery": "Double braising pan 50+50 L"},
        {"step_id": steps[2]["id"], "position": 3, "description": "Unloading & Cleaning (30 min)", "ideal_time_seconds": 30 * 60, "weight_g": 26844.20, "resource_mode": "human", "machinery": "Double braising pan 50+50 L"},

        {"step_id": steps[3]["id"], "position": 1, "description": "Heat oil and curry at 140°C (3 min)", "ideal_time_seconds": 3 * 60, "weight_g": 4836.61, "resource_mode": "both", "machinery": "150 L braising pan"},
        {"step_id": steps[3]["id"], "position": 2, "description": "Add leek and pumpkin and sauté (2 min)", "ideal_time_seconds": 2 * 60, "weight_g": 22267.91, "resource_mode": "both", "machinery": "150 L braising pan"},
        {"step_id": steps[3]["id"], "position": 3, "description": "Add water, coconut milk powder, cauliflower, salt and cook at 180°C (5 min)", "ideal_time_seconds": 5 * 60, "weight_g": 58254.18, "resource_mode": "both", "machinery": "150 L braising pan"},

        {"step_id": steps[4]["id"], "position": 1, "description": "Mixing lentils in curry, unloading and cleaning (20 min)", "ideal_time_seconds": 20 * 60, "weight_g": 85100.38, "resource_mode": "human", "machinery": "150 L braising pan"}
    ]
    supabase.table("substeps").upsert(substeps_payload, on_conflict="step_id,position").execute()

    # 5. Versione attiva della ricetta
    version_data = {
        "recipe_id": recipe_id,
        "version_label": "v1.0-R04-active",
        "verbose_content": "\n\n".join([f"Step {s['position']} - {s['title']}: {s['description_verbose']}" for s in steps]),
        "synthetic_content": "\n".join([f"{s['position']}. {s['title']} ({s['target_time_seconds']//60} min): {s['description_synthetic']}" for s in steps]),
        "normalized_json": {
            "recipe_code": "R04",
            "bom_batch_size_g": 176146,
            "yield_g": 136464.61,
            "yield_pct": 77.47,
            "loss_g": 39681.39,
            "loss_pct": 22.53,
            "avg_portion_weight_g_sheet": 350,
            "portion_weight_procedure_g": 360,
            "packs_batch": 503,
            "steps": [{"step_id": s["id"], "position": s["position"], "target_time_seconds": s["target_time_seconds"]} for s in steps]
        },
        "source": "cooki",
        "approval_status": "approved",
        "is_active": True
    }
    ver_res = supabase.table("recipe_versions").insert(version_data).execute()
    version_id = ver_res.data[0]["id"]

    # 6. Generazione Embedding segnaposto
    print("Inserimento chunk knowledge base...")
    embedding_rows = []
    for s in steps:
        for mode, field in [("verbose", "description_verbose"), ("synthetic", "description_synthetic")]:
            chunk_text = (
                f"Ricetta R04 GRAIN SALAD | Step {s['position']}: {s['title']} | "
                f"Macchinario: {s['machinery']} | Tempo target: {s['target_time_seconds']//60} minuti. "
                f"Istruzioni ({mode}): {s[field]}"
            )
            embedding_rows.append({
                "entity_type": "step",
                "entity_id": s["id"],
                "recipe_id": recipe_id,
                "content": chunk_text,
                "metadata": {
                    "recipe_code": "R04",
                    "step_id": s["id"],
                    "position": s["position"],
                    "mode": mode,
                    "machinery": s["machinery"]
                },
                "embedding": get_embedding(chunk_text)
            })

    bom_text = (
        "Ricetta R04 GRAIN SALAD | Distinta base (BOM 176.146 g -> Yield 136.464,61 g, resa 77,47%, calo 22,53%): "
        "Water 86.304,3 g (finale 8.398,01 g), Black Rice 26.340,63 g (cotto 51.364,23 g), "
        "Cauliflower 26.340,63 g (cotto 25.287,01 g), Pumpkin 13.170,32 g (cotta 12.511,8 g), "
        "Black Lentils 11.930,76 g (cotte 26.844,2 g), Extra Virgin Olive Oil 4.338,46 g, "
        "Leeks 4.260,98 g, Coconut Milk Powder 2.634,06 g, Curry 498,15 g, Iodised Salt 327,71 g. "
        "Porzionamento: 140 g riso + 220 g curry = 360 g/porzione (AVG PORTION WEIGHT indicato 350 g, PACKS/BATCH 503 da confermare)."
    )
    embedding_rows.append({
        "entity_type": "ingredients_bom",
        "entity_id": recipe_id,
        "recipe_id": recipe_id,
        "content": bom_text,
        "metadata": {"recipe_code": "R04", "mode": "both"},
        "embedding": get_embedding(bom_text)
    })
    supabase.table("embeddings").insert(embedding_rows).execute()

    # 7. Esecuzione demo attiva
    exec_data = {
        "recipe_id": recipe_id,
        "recipe_version_id": version_id,
        "lotto": "LOT-R04-2026-01",
        "batch_size_total": 176146,
        "machinery_used": "150 L braising pan, Double braising pan 50+50 L, Blast chiller, Flow-pack packer",
        "status": "active",
        "current_step_id": steps[3]["id"],
        "agent_state": "idle"
    }
    exec_res = supabase.table("executions").insert(exec_data).execute()
    execution_id = exec_res.data[0]["id"]

    step_execs = []
    for idx, s in enumerate(steps):
        if idx == 0:
            step_execs.append({"execution_id": execution_id, "step_id": s["id"], "assigned_chef": "Chef 1", "status": "completed", "actual_duration_seconds": 3540, "notes": "Pesatura 176,15 kg completata"})
        elif idx == 1:
            step_execs.append({"execution_id": execution_id, "step_id": s["id"], "assigned_chef": "Chef 1", "status": "completed", "actual_duration_seconds": 2280, "notes": "Riso nero cotto in pressione 18 min"})
        elif idx == 2:
            step_execs.append({"execution_id": execution_id, "step_id": s["id"], "assigned_chef": "Chef 2", "status": "completed", "actual_duration_seconds": 2640, "notes": "Lenticchie nere cotte in parallelo in doppia brasiera 50+50 L"})
        elif idx == 3:
            step_execs.append({"execution_id": execution_id, "step_id": s["id"], "assigned_chef": "Chef 1", "status": "current", "started_at": datetime.now(timezone.utc).isoformat()})
        else:
            step_execs.append({"execution_id": execution_id, "step_id": s["id"], "assigned_chef": "Chef 2" if idx % 2 == 0 else "Chef 1", "status": "pending"})

    supabase.table("step_executions").insert(step_execs).execute()

    supabase.table("chat_messages").insert({
        "execution_id": execution_id,
        "role": "assistant",
        "content": "Lotto LOT-R04-2026-01 (R04 - GRAIN SALAD) avviato. Pesatura, riso nero e lenticchie completati dai due chef; Step 4 (Curry preparation in brasiera 150 L) pronto."
    }).execute()

    print("\n--- SEED R04 COMPLETATO ---")
    print(f"DEFAULT_RECIPE_ID={recipe_id}")
    print(f"DEFAULT_EXECUTION_ID={execution_id}")


if __name__ == "__main__":
    seed()