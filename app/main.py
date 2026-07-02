from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.requests import Request

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = PROJECT_ROOT / "testing_data.json"
EVALUATIONS_FILE = PROJECT_ROOT / "evaluations.jsonl"

app = FastAPI(title="Human Eval App")
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


class EvaluationItem(BaseModel):
    item_id: int
    winner: Literal["A", "B", "tie", "skip"]


class EvaluationSubmission(BaseModel):
    evaluator_name: str | None = Field(default=None, max_length=200)
    results: list[EvaluationItem]


def _load_samples() -> list[dict[str, Any]]:
    if not DATA_FILE.exists():
        raise HTTPException(status_code=404, detail="testing_data.json was not found")

    try:
        raw = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="testing_data.json is not valid JSON") from exc

    if not isinstance(raw, list):
        raise HTTPException(status_code=400, detail="testing_data.json must contain a JSON array")

    return raw


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/api/items")
def get_items() -> dict[str, Any]:
    samples = _load_samples()
    randomized_rows: list[dict[str, Any]] = []

    for idx, sample in enumerate(samples):
        model_1_name = sample.get("model_1_name", "model_1")
        model_2_name = sample.get("model_2_name", "model_2")
        model_1_response = sample.get("model_1_response", sample.get("respons_from_model_1", ""))
        model_2_response = sample.get("model_2_response", sample.get("respons_from_model_2", ""))

        if random.choice([True, False]):
            col_a_model_name = model_1_name
            col_a_response = model_1_response
            col_b_model_name = model_2_name
            col_b_response = model_2_response
        else:
            col_a_model_name = model_2_name
            col_a_response = model_2_response
            col_b_model_name = model_1_name
            col_b_response = model_1_response

        randomized_rows.append(
            {
                "item_id": idx,
                "query": sample.get("query", ""),
                "col_a": {
                    "model_name": col_a_model_name,
                    "response": col_a_response,
                },
                "col_b": {
                    "model_name": col_b_model_name,
                    "response": col_b_response,
                },
            }
        )

    return {"items": randomized_rows}


@app.post("/api/evaluations")
def save_evaluations(payload: EvaluationSubmission) -> dict[str, Any]:
    timestamp = datetime.now(timezone.utc).isoformat()
    row = {
        "timestamp_utc": timestamp,
        "evaluator_name": payload.evaluator_name,
        "results": [item.model_dump() for item in payload.results],
    }

    with EVALUATIONS_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {"status": "ok", "saved_count": len(payload.results)}
