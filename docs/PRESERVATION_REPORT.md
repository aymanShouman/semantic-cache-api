# Original Research Artifact Preservation Report

All original research files from `CloudProject.zip` were kept in a separate directory (`C:\Users\sayma\.gemini\antigravity\scratch\CloudProject`) and were **never modified, overwritten, or deleted**.

Production code lives strictly in `C:\Users\sayma\.gemini\antigravity\scratch\semantic-cache-api`.

## Original File Inventory & SHA256 Verification

| File | Size (Bytes) | SHA256 | Status |
|---|---|---|---|
| `CloudProject/Untitled76.ipynb` | `57296` | `83D43FFC88CA041A33F549D816200ABF355E4740DDFB7941DA44ED8F8C3719D9` | Preserved intact |
| `CloudProject/Dataset/questions.csv` | `60747409` | `6C821A0B8F6EEC15EBA08FFE24969C35DC414AD21372C845069D0E0D5CCD0F26` | Preserved intact (read-only) |

## Dataset Schema Inspection (`questions.csv`)

- **Columns:** `id`, `qid1`, `qid2`, `question1`, `question2`, `is_duplicate`
- **Total rows:** `404,351`
- **Missing values:** `question2` has `2` empty/null rows
- **Label distribution (`is_duplicate`):**
  - `0` (not duplicate): `255,045` (`63.07%`)
  - `1` (duplicate): `149,306` (`36.93%`)
- **Exact duplicate `(question1, question2)` pairs (case-insensitive):** `343`

## Original Experimental Methodology (from `Untitled76.ipynb`)

- Colab notebook running FastAPI + `uvicorn` + `pyngrok` + `nest_asyncio`.
- In-memory Python list `SemanticCache` using `all-MiniLM-L6-v2` and `sklearn.metrics.pairwise.cosine_similarity` (threshold `0.80`).
- Groq LLM (`qwen/qwen3.8-27b`).
- Tested 10 questions from HuggingFace `AlekseyKorshuk/quora-question-pairs` (`train[:10]`) with a sleep loop between calls (printed 120s, actually slept 60s).
- Warm-cache bias occurred in the logged notebook run (Q1, Q3, Q4, Q5, Q6, Q7, Q9 returned `1.0000` similarity from an earlier run).
- Q2 (`invest in share market?`) falsely matched Q1 (`invest in share market in india?`) at `0.9123` similarity.
