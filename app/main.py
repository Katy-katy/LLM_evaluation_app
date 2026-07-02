from __future__ import annotations

import json
import random
import re
import sqlite3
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
DB_FILE = PROJECT_ROOT / "evaluations.db"

app = FastAPI(title="Human Eval App")
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))


@app.on_event("startup")
def startup() -> None:
    _init_db()


class EvaluationItem(BaseModel):
    item_id: int
    winner: Literal["A", "B", "tie", "skip"]
    model_a_name: str | None = None
    model_b_name: str | None = None


class EvaluationSubmission(BaseModel):
    evaluator_name: str | None = Field(default=None, max_length=200)
    results: list[EvaluationItem]


def _get_db_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    with _get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS evaluations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp_utc TEXT NOT NULL,
                evaluator_name TEXT,
                results_json TEXT NOT NULL
            )
            """
        )
        conn.commit()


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


def _list_dataset_files() -> list[Path]:
    files = [p for p in PROJECT_ROOT.glob("testing_data*.json") if p.is_file()]

    def sort_key(path: Path) -> tuple[int, int, str]:
        name = path.name
        if name == "testing_data.json":
            return (0, 0, name)

        match = re.fullmatch(r"testing_data(\d+)\.json", name)
        if match:
            return (1, int(match.group(1)), name)

        return (2, 0, name)

    return sorted(files, key=sort_key)


def _resolve_dataset_file(dataset_name: str | None) -> Path:
    dataset_files = _list_dataset_files()
    if not dataset_files:
        raise HTTPException(status_code=404, detail="No testing_data*.json files found")

    if not dataset_name:
        return dataset_files[0]

    candidate = PROJECT_ROOT / dataset_name
    if candidate in dataset_files:
        return candidate

    raise HTTPException(status_code=404, detail=f"Dataset not found: {dataset_name}")


def _load_samples_from_file(file_path: Path) -> list[dict[str, Any]]:
    if not file_path.exists():
        raise HTTPException(status_code=404, detail=f"Dataset file was not found: {file_path.name}")

    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"{file_path.name} is not valid JSON") from exc

    if not isinstance(raw, list):
        raise HTTPException(status_code=400, detail=f"{file_path.name} must contain a JSON array")

    return raw


def _compute_stats() -> dict[str, Any]:
    samples = _load_samples()
    known_models: list[str] = []
    for sample in samples:
        model_1_name = sample.get("model_1_name")
        model_2_name = sample.get("model_2_name")
        if isinstance(model_1_name, str) and model_1_name and model_1_name not in known_models:
            known_models.append(model_1_name)
        if isinstance(model_2_name, str) and model_2_name and model_2_name not in known_models:
            known_models.append(model_2_name)

    rows: list[sqlite3.Row]
    with _get_db_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, timestamp_utc, evaluator_name, results_json
            FROM evaluations
            ORDER BY id DESC
            """
        ).fetchall()

    summary = {
        "submissions": len(rows),
        "total_decisions": 0,
        "tie_count": 0,
        "skip_count": 0,
        "unmapped_model_decisions": 0,
        "model_win_counts": {model: 0 for model in known_models},
    }
    per_item: dict[int, dict[str, Any]] = {}
    recent_submissions: list[dict[str, Any]] = []

    for row in rows:
        try:
            results = json.loads(row["results_json"])
        except json.JSONDecodeError:
            continue

        if not isinstance(results, list):
            continue

        submission_decisions = 0
        for result in results:
            if not isinstance(result, dict):
                continue

            item_id = result.get("item_id")
            winner = result.get("winner")
            if not isinstance(item_id, int):
                continue
            if winner not in {"A", "B", "tie", "skip"}:
                continue

            submission_decisions += 1
            summary["total_decisions"] += 1

            if item_id not in per_item:
                per_item[item_id] = {
                    "model_win_counts": {model: 0 for model in known_models},
                    "tie": 0,
                    "skip": 0,
                    "unmapped": 0,
                }

            if winner == "tie":
                summary["tie_count"] += 1
                per_item[item_id]["tie"] += 1
                continue

            if winner == "skip":
                summary["skip_count"] += 1
                per_item[item_id]["skip"] += 1
                continue

            model_a_name = result.get("model_a_name")
            model_b_name = result.get("model_b_name")
            winner_model = model_a_name if winner == "A" else model_b_name

            if not isinstance(winner_model, str) or not winner_model:
                summary["unmapped_model_decisions"] += 1
                per_item[item_id]["unmapped"] += 1
                continue

            if winner_model not in summary["model_win_counts"]:
                summary["model_win_counts"][winner_model] = 0
            if winner_model not in per_item[item_id]["model_win_counts"]:
                per_item[item_id]["model_win_counts"][winner_model] = 0

            summary["model_win_counts"][winner_model] += 1
            per_item[item_id]["model_win_counts"][winner_model] += 1

        recent_submissions.append(
            {
                "id": row["id"],
                "timestamp_utc": row["timestamp_utc"],
                "evaluator_name": row["evaluator_name"] or "anonymous",
                "decisions": submission_decisions,
            }
        )

    per_item_rows = [
        {
            "item_id": item_id,
            "model_win_counts": counts["model_win_counts"],
            "tie": counts["tie"],
            "skip": counts["skip"],
            "unmapped": counts["unmapped"],
            "total": sum(counts["model_win_counts"].values())
            + counts["tie"]
            + counts["skip"]
            + counts["unmapped"],
        }
        for item_id, counts in sorted(per_item.items(), key=lambda x: x[0])
    ]

    model_names = list(summary["model_win_counts"].keys())

    return {
        "summary": summary,
        "model_names": model_names,
        "per_item": per_item_rows,
        "recent_submissions": recent_submissions[:20],
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "index.html", {})


@app.get("/stats", response_class=HTMLResponse)
def stats_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request, "stats.html", {})


@app.get("/api/items")
def get_items(dataset: str | None = None) -> dict[str, Any]:
    dataset_files = _list_dataset_files()
    dataset_file = _resolve_dataset_file(dataset)
    samples = _load_samples_from_file(dataset_file)

    next_dataset: str | None = None
    current_index = dataset_files.index(dataset_file)
    if current_index < len(dataset_files) - 1:
        next_dataset = dataset_files[current_index + 1].name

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

    return {
        "items": randomized_rows,
        "dataset": dataset_file.name,
        "next_dataset": next_dataset,
        "available_datasets": [p.name for p in dataset_files],
    }


@app.post("/api/evaluations")
def save_evaluations(payload: EvaluationSubmission) -> dict[str, Any]:
    for item in payload.results:
        if item.winner == "A" and not item.model_a_name:
            raise HTTPException(
                status_code=400,
                detail="Missing model mapping for column A. Please refresh the evaluation page and submit again.",
            )
        if item.winner == "B" and not item.model_b_name:
            raise HTTPException(
                status_code=400,
                detail="Missing model mapping for column B. Please refresh the evaluation page and submit again.",
            )

    timestamp = datetime.now(timezone.utc).isoformat()
    results_json = json.dumps([item.model_dump() for item in payload.results], ensure_ascii=False)

    with _get_db_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO evaluations (timestamp_utc, evaluator_name, results_json)
            VALUES (?, ?, ?)
            """,
            (timestamp, payload.evaluator_name, results_json),
        )
        conn.commit()
        evaluation_id = cursor.lastrowid

    return {
        "status": "ok",
        "saved_count": len(payload.results),
        "evaluation_id": evaluation_id,
    }


@app.get("/api/stats")
def get_stats() -> dict[str, Any]:
    return _compute_stats()
