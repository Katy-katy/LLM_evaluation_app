# FastAPI Human Evaluation App

Simple web app for blind human comparison of two model responses, with SQLite persistence and model-level statistics.

### Evaluation Page

![Evaluation Page](assets/eval_page.png)

### Statistics Page

![Statistics Page](assets/stat_page.png)

## Current Features

- Blind A/B evaluation (model names are hidden in the UI to reduce bias)
- Randomized A/B assignment per item on each dataset load
- Two evaluator layouts:
   - Layout A: full table, submit all decisions together
   - Layout B: one item at a time, submit and move to next item
- Decisions supported: `A`, `B`, `tie`, `skip`
- Multi-dataset flow:
   - Datasets are loaded from [testing_data](testing_data)
   - App auto-detects next set and prompts to continue
   - If no next set exists, evaluator sees: `we are done`
- SQLite storage in [evaluations.db](evaluations.db)
- Statistics page with:
   - model-level win aggregation (not column-level)
   - per-item breakdown
   - recent submissions list
   - all-items totals row in the per-item table

## Project Structure

- App backend: [app/main.py](app/main.py)
- Evaluation page: [app/templates/index.html](app/templates/index.html)
- Stats page: [app/templates/stats.html](app/templates/stats.html)
- Dataset files: [testing_data](testing_data)
- SQLite DB file: [evaluations.db](evaluations.db)

## Dataset Format

Each dataset file in [testing_data](testing_data) should match this schema:

```json
[
   {
      "query": "...",
      "model_1_name": "model_1",
      "model_1_response": "...",
      "model_2_name": "model_2",
      "model_2_response": "..."
   }
]
```

Dataset naming convention used for progression:

- `testing_data.json`
- `testing_data2.json`
- `testing_data3.json`
- ...

## Run Locally

1. Install dependencies

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

2. Start server

```bash
.venv/bin/uvicorn app.main:app --reload
```

3. Open pages

- Evaluation UI: `http://127.0.0.1:8000`
- Stats UI: `http://127.0.0.1:8000/stats`

## API Endpoints

- `GET /api/items`
   - Optional query param: `dataset` (file name, e.g. `testing_data2.json`)
   - Returns randomized items + dataset progression metadata:
      - `dataset`
      - `next_dataset`
      - `available_datasets`

- `POST /api/evaluations`
   - Saves evaluation submission into SQLite
   - For `A`/`B` decisions, backend requires hidden mapping fields:
      - `model_a_name`
      - `model_b_name`
   - If missing, request is rejected with `400`

- `GET /api/stats`
   - Returns summary, per-item model wins, model names, and recent submissions

## Notes On Statistics

- Stats are aggregated by model wins, not by how often column A/B was chosen.
- Older submissions created before model mapping was saved cannot be attributed to a model and are counted as `unmapped`.
