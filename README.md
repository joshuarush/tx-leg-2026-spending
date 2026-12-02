# Texas House & Senate 2026: candidate spending

Campaign spending and results for every candidate on the November 3, 2026 general-election ballot for Texas House and Senate: 320 candidates in 166 races (150 House, 16 Senate). 147 races had both a Democrat and a Republican.

Results come from the Texas Secretary of State. Money comes from the candidate's campaign finance reports to the Texas Ethics Commission (TEC), using the cover-sheet totals.

## Files

| File | One row per | Use it for |
|---|---|---|
| `data/candidates.csv` | candidate | the main table: votes, party, and money for each candidate |
| `data/races.csv` | district | Democrat vs. Republican side by side, with two-party vote share |
| `data/reports_long.csv` | campaign report | every 2025–26 report each candidate filed, if you want other time windows |
| `data/build_meta.json` | build | SOS results version and how current the TEC data is |

## Which money column to use

- **`e8_expenditures`**: the 8-day-before-general report. This is TEC's "8 days before general election totals." It covers about Sept 25 – Oct 24, 2026.
- **`general_phase_expenditures`**: the 30-day report plus the 8-day report, about July 1 – Oct 24, 2026. This is the best single measure of general-election spending.
- **`cycle_expenditures`**: every report with a period from Jan 1, 2025 through Oct 24, 2026, including the primary. Candidates with primary fights will look much bigger here.

Matching `*_contributions` columns exist for each window. `e8_cash_on_hand` and `e8_loan_balance` are each candidate's balances as of the 8-day report.

None of these include spending after Oct 24. The post-election report (January 2027 semiannual) isn't due yet.

## Things to know

- **Blank does not mean $0.** 32 candidates never filed an 8-day report. Most are long shots who filed nothing or are using modified reporting. They show as blank, not zero.
- **Expenditures include all political spending**, not only spending on the candidate's own race. Contributions to other candidates, transfers and office expenses all count. Big incumbents like the Speaker give a lot away, so their totals overstate what they spent on their own race.
- **Reports are picked by period end date, not by TEC's report-type code.** TEC's first report-type code is sometimes `A15DAYAFT` or `500EXCEED` on what is really the 8-day report. Filtering on `E08DAYBEF` alone misses 6 of the 288 8-day reports here.
- **Amendments:** when a candidate refiled a period, only the latest filing counts.
- **Party** comes from the SOS ballot (`party`). `tec_party_tag` is Armadollar's own party tag, included for comparison. It agrees with the ballot for 303 of the 304 candidates it covers. The one exception is a write-in that the tag lists as independent.
- **Matching:** each ballot name is matched to a TEC filer account on surname, first name or initial, and the seat they designated with TEC. Seven candidates were matched by hand (`match_method = manual`); their reasons are in `scripts/build.py`. The HD74 Republican, Robert Garza, files under an old judicial-candidate account. Check that one before you lean on it.

## Rebuild

```bash
uv run scripts/build.py                # uses the saved SOS file
uv run scripts/build.py --refresh-sos  # downloads SOS results again
```

TEC data comes from Armadollar's daily parquet build (`tec-data.joshuaru.sh`), which is generated from TEC's full export: https://prd.tecprd.ethicsefile.com/public/cf/public/TEC_CF_CSV.zip

## Columns: `candidates.csv`

| Column | Meaning |
|---|---|
| `chamber`, `district` | HOUSE/SENATE and district number |
| `ballot_name`, `party` | name and party exactly as on the SOS ballot |
| `votes`, `race_total_votes`, `vote_share`, `won` | SOS results |
| `n_candidates`, `major_party_contested` | race size; true when both a D and an R were on the ballot |
| `incumbent` | TEC lists this person as currently holding this seat |
| `tec_filer_id`, `tec_filer_name`, `match_method` | the TEC account the money comes from |
| `tec_party_tag`, `tag_source`, `tag_needs_review`, `party_tag_agrees_with_ballot` | Armadollar/afeGPT party tag and how it compares to the ballot |
| `e8_*` | 8-day-before-general report (report ID, TEC report-type code, period, totals, cash on hand, loans) |
| `e30_*` | 30-day-before-general report |
| `jul_*` | July 2026 semiannual report (Jan/Feb through June 30) |
| `general_phase_*` | 30-day + 8-day |
| `cycle_*`, `n_cycle_reports` | all reports, Jan 2025 through Oct 24, 2026 |
