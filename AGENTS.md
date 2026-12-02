# tx-leg-2026-spending

Candidate-level spending + results for the Nov 2026 Texas House/Senate general.

- Build: `uv run scripts/build.py` (add `--refresh-sos` to re-pull SOS results). Outputs land in `data/`.
- Inputs: SOS civix ENR election 53815 (saved in `data/raw/`), Armadollar parquet at `tec-data.joshuaru.sh`, party tags in `data/raw/` (subset to matched filers).
- Reports are chosen by period-end window, not `report_type` (Armadollar keeps only reportTypeCd1).
- Hand matches live in `MANUAL` in `scripts/build.py`.
