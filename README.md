# FastAPI Human Evaluation App

Simple web app for human comparison of two model responses.

## Features

- Loads samples from `testing_data.json`
- Displays a table with query, Column A response, and Column B response
- Randomly assigns model 1 / model 2 responses to A/B per item on each load
- Allows evaluator to choose `A`, `B`, `tie`, or `skip`
- Saves submissions to `evaluations.db` (SQLite)

## Run

1. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Start server:

   ```bash
   uvicorn app.main:app --reload
   ```

3. Open:

   http://127.0.0.1:8000
