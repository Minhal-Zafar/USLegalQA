# Revision runbook: what is left after the thesis evaluation

Follows the professor's suggested order. Items A1–A13 (direct fixes) are already in the repository; this file covers what needs people, permission or a GPU.

| # | Task | Who | Prepared here | Status |
|---|---|---|---|---|
| B1 | Permission to use the Claude-generated data | Author → Anthropic | Email draft (kept locally, not in git) | Send |
| B2 | Blind relabelling of the 178 rejected quotations | Two independent raters | `annotation/relabel/` | Recruit raters |
| B3 | Expert validation of 400 answers | Two legally trained annotators | `annotation/expert/` | Recruit annotators |
| B4 | Retrain F1 on the corrected split | Kaggle GPU | Upload files + `f1test (1).ipynb` | Run R1 |
| B5 | Leakage, closed-book F1, identical prompts, real retriever | Kaggle GPU | `leakage_split.py`, `retrieve.py`, both notebooks | Run R2–R5 |
| B6 | Larger and legal-domain baselines | Kaggle GPU | `b1b2testing (1).ipynb` | Run R6 |
| — | Old vs new prompt on the same opinions, before filtering | Anthropic API | `verify_diagnostic.py` | After B1 |

## B1: data permission

Send the email draft and keep the reply. Until it arrives, do not publish further copies of the generated pairs (the LICENSE already leaves them unlicensed). If permission is refused, regenerate with an open-weight model whose licence allows training on its outputs (check the licence of the exact model size), then rerun `generate` → `audit_corpus` → `trim_missed_writings` → `flag_numbers` → `split`.

## B2: blind relabelling

1. Give rater A only `annotation/relabel/rater_A.csv` and `CODEBOOK.md`, and rater B only `rater_B.csv` and `CODEBOOK.md`. Never share `private/`: it holds the original labels and the AI-suggested classes.
2. The raters should not be the author and should not use AI tools. Each fills in the `class` column.
3. `python -m uslegalqa.annotation agree relabel` reports Cohen's kappa for A–B, A–author and B–author, and lists the cases to adjudicate.
4. Report the kappas and the adjudicated class counts in the paper, alongside the original counts.

## B3: expert validation

1. Give each annotator their own CSV and `annotation/expert/GUIDELINES.md`. Budget about 13–15 hours each.
2. `python -m uslegalqa.annotation agree expert` reports weighted kappa per scale and how many items both annotators rated 2.
3. After adjudication, report the share correct, supported and complete with Clopper–Pearson intervals. `private/sample_key.csv` links items to number flags and splits, for breakdowns.

## Kaggle runs (B4–B6)

**Upload.** Create a new version of the Kaggle dataset with everything in `data/kaggle_upload/`:

| File | Rows | Built by |
|---|---|---|
| `train_with_passages.jsonl` | 12,022 | `prepare_kaggle --test data/dataset/splits/train.jsonl --name train_with_passages.jsonl` |
| `test_with_passages.jsonl` | 1,419 | `prepare_kaggle` |
| `test_with_retrieved.jsonl` | 1,419 | `retrieve` (BM25; top window 92.7% right opinion, 44.8% contains the gold span) |
| `train_leaky_with_passages.jsonl` | 12,022 (683 from test opinions) | `leakage_split build`, then `prepare_kaggle` |
| `test_probe_with_passages.jsonl` | 736 | same |

**Runs.** Set the configuration cell, run all cells, and download the `.jsonl` files into `data/predictions/`.

| Run | Notebook | Configuration | Output |
|---|---|---|---|
| R1 retrain (B4) + retriever | f1test | `SEED` = 42, then 1, then 2; defaults otherwise | `f1_seed{S}.jsonl`, `f1_seed{S}_retrieved.jsonl` |
| R2 closed-book F1 | f1test | `OPEN_BOOK=False`, `SEED=42`, `TEST_FILES={"": "test_with_passages.jsonl"}` | `f1_seed42_closedbook.jsonl` |
| R3 leakage | f1test | `TRAIN_FILE="train_leaky_with_passages.jsonl"`, `TEST_FILES={"_probe": "test_probe_with_passages.jsonl"}`, `RUN_TAG="_leaky"`, `ALLOW_OPINION_OVERLAP=True`, `SEED=42` | `f1_seed42_leaky_probe.jsonl` |
| R4 B2 on retrieved passages | b1b2testing | `SYSTEMS=["b2"]`, `TEST_FILE="test_with_retrieved.jsonl"`, `RUN_TAG="_retrieved"` | `b2_retrieved.jsonl` |
| R5 identical prompts | b1b2testing | `SYSTEMS=["b1","b2"]`, `PROMPT_STYLE="f1"`, `RUN_TAG="_f1prompt"` | `b1_f1prompt.jsonl`, `b2_f1prompt.jsonl` |
| R7 fine-tune 8B | f1test | `MODEL_ID="meta-llama/Llama-3.1-8B-Instruct"`, `RUN_TAG="_llama8b"`, `TRAIN_BATCH=1`, `GRAD_ACCUM=16`, `EVAL_BATCH=2`, `SEED=42`. Try `TRAIN_LIMIT=200` first; a full run may approach Kaggle's 12-hour session limit, so start it early in a session. | `f1_seed42_llama8b.jsonl`, `f1_seed42_llama8b_retrieved.jsonl` |
| R6 larger/legal (B6) | b1b2testing | `SYSTEMS=["b1","b2"]`; `MODEL_ID` = `meta-llama/Llama-3.1-8B-Instruct` / `Qwen/Qwen2.5-14B-Instruct` / `Equall/Saul-7B-Instruct-v1`; `RUN_TAG` = `_llama8b` / `_qwen14b` / `_saul7b` | `b1_llama8b.jsonl`, … |

**Scoring.** Each command writes its own results file, so nothing overwrites `evaluation.json` by accident.

```bash
export PYTHONPATH=src; P=data/predictions
# Main table (after R1, R2, R5, R6)
python -m uslegalqa.evaluate --preds $P/b0.jsonl --preds $P/b0span.jsonl --preds $P/b1.jsonl --preds $P/b2.jsonl \
  --preds $P/f1_seed42.jsonl --preds $P/f1_seed1.jsonl --preds $P/f1_seed2.jsonl \
  --preds $P/f1_seed42_closedbook.jsonl --preds $P/b1_f1prompt.jsonl --preds $P/b2_f1prompt.jsonl \
  --preds $P/b1_llama8b.jsonl --preds $P/b2_llama8b.jsonl --reference b2 --breakdowns
python -m uslegalqa.eval_sbert --preds $P/b2.jsonl --preds ...same list...
python -m uslegalqa.length_control
# Retriever (R1 + R4)
python -m uslegalqa.evaluate --preds $P/b2_retrieved.jsonl --preds $P/f1_seed42_retrieved.jsonl \
  --reference b2_retrieved --out data/results/evaluation_retrieved.json
# Leakage (R3): the clean model on the same probe questions
python -m uslegalqa.leakage_split subset $P/f1_seed42.jsonl $P/f1_seed42_probe.jsonl
python -m uslegalqa.evaluate --preds $P/f1_seed42_probe.jsonl --preds $P/f1_seed42_leaky_probe.jsonl \
  --reference f1_seed42 --out data/results/evaluation_leakage.json
```

The leakage difference (leaky minus clean on 736 probe questions, opinion-level paired bootstrap) is how far a question-level split inflates scores.

**Then** update the F1 numbers that are written into the prose of `docs/m598_edits.py` (0.4747, 0.0008, 2.4–8.1×), rebuild the thesis (`python docs/redline.py ...`) and remove the "being retrained" caveats.
