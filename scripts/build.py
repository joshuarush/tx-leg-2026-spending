# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1"]
# ///
"""Build candidate-level spending tables for the Nov 3, 2026 Texas House/Senate general.

Inputs
  data/raw/sos_2026_general_53815.json   SOS results (civix ENR API, election 53815)
  data/raw/party_tags_*.json             Armadollar seed + afeGPT proposed party tags
  Armadollar parquet (TEC cover sheets + filers), fetched from tec-data.joshuaru.sh

Outputs (data/)
  candidates.csv     one row per general-election candidate: votes + TEC money
  races.csv          one row per district: DEM vs REP side by side
  reports_long.csv   every 2025-26 campaign report for the matched filers

Usage: uv run scripts/build.py [--refresh-sos]
"""
import base64, csv, json, re, sys, urllib.request
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"
UA = "OpenAI File Downloader, XaiImageApiFetch/1.0"
SOS_URL = "https://goelect.txelections.civixapps.com/api-ivis-system/api/s3/enr/election/53815"
TEC_BASE = "https://tec-data.joshuaru.sh"
SOS_FILE = RAW / "sos_2026_general_53815.json"

# Ballot names that the automatic matcher can't resolve (ballot name differs from TEC name).
# Each checked by hand: same person, TEC filer files 2026 reports for this seat.
MANUAL = {
    ("HOUSE", 22, "CHRISTIAN MANUEL"): "00086251",            # Christian Manuel Hayes (incumbent)
    ("HOUSE", 70, "GEORGE FLINT"): "00069698",                # Flint, George B.
    ("HOUSE", 97, "BETH LLEWELLYN MCLAUGHLIN"): "00081679",   # Llewellyn McLaughlin, Beth
    ("HOUSE", 56, "ASHLEY BEAN THORNTON"): "00089799",        # Bean Thornton, Sharron Ashley
    ("HOUSE", 140, "LAURA GARCIA DELEON"): "00090455",        # Garcia De Leon, Laura
    ("HOUSE", 99, "MICHELLE WINDER"): "00090071",             # Winder, Lola Michelle
    # Old judicial (JCOH) account, but files 2026 general 30/8-day reports and no 63rd
    # district judge race was on the Nov 2026 ballot. Rowland Garza (00084400, designated
    # HD74) filed nothing in 2026.
    ("HOUSE", 74, "ROBERT GARZA"): "00026785",
}
PARTY = {"D": "DEMOCRAT", "R": "REPUBLICAN", "L": "LIBERTARIAN", "G": "GREEN",
         "W": "WRITE-IN", "I": "INDEPENDENT"}


def ballot_rows():
    if "--refresh-sos" in sys.argv or not SOS_FILE.exists():
        req = urllib.request.Request(SOS_URL, headers={"User-Agent": UA})
        SOS_FILE.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    d = json.loads(SOS_FILE.read_text())
    offices = json.loads(base64.b64decode(d["OfficeSummary"]))["OS"]
    rows = []
    for o in offices:
        m = re.fullmatch(r"(STATE REPRESENTATIVE|STATE SENATOR),? DISTRICT (\d+)", o["ON"].strip())
        if not m:
            continue
        chamber = "HOUSE" if "REP" in m.group(1) else "SENATE"
        total = sum(c["T"] for c in o["C"])
        for c in o["C"]:
            rows.append(dict(
                chamber=chamber, district=int(m.group(2)), ballot_name=c["N"],
                first=c.get("FN") or "", last=c.get("LN") or "",
                party=PARTY.get(c["P"], c["P"]), votes=c["T"], race_total_votes=total,
                vote_share=round(c["T"] / total, 4) if total else None,
                won=c.get("O") == 1 and c["T"] == max(x["T"] for x in o["C"]),
                n_candidates=len(o["C"]),
            ))
    return rows, d.get("Version", "")


def main():
    rows, sos_version = ballot_rows()
    tmp = OUT / "_ballot.csv"
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

    c = duckdb.connect(config={"custom_user_agent": UA})
    c.execute("INSTALL httpfs; LOAD httpfs")
    c.execute(f"CREATE TABLE filers AS SELECT * FROM read_parquet('{TEC_BASE}/filers.parquet')")
    c.execute(f"CREATE TABLE reports AS SELECT * FROM read_parquet('{TEC_BASE}/reports.parquet')")
    data_through = c.execute("SELECT max(received_date) FROM reports").fetchone()[0]
    c.execute(f"CREATE TABLE ballot AS SELECT * FROM read_csv_auto('{tmp}')")
    tmp.unlink()

    # Party tags: afeGPT proposed (SOS-ballot / cited-web verified) over the Armadollar seed.
    c.execute(f"""CREATE TABLE tags AS
      WITH p AS (SELECT t.filer_id, t.party, t.basis, t.needs_review
                 FROM (SELECT unnest(tags) t FROM read_json('{RAW}/party_tags_afegpt_proposed.json'))
                 WHERE t.party NOT IN ('UNKNOWN','')),
           s AS (SELECT t.filer_id, t.party
                 FROM (SELECT unnest(tags) t FROM read_json('{RAW}/party_tags_armadollar_seed.json')))
      SELECT COALESCE(p.filer_id, s.filer_id) filer_id, COALESCE(p.party, s.party) party,
             CASE WHEN p.filer_id IS NOT NULL THEN 'afegpt:' || p.basis ELSE 'armadollar_seed' END tag_source,
             COALESCE(p.needs_review, false) tag_needs_review
      FROM p FULL JOIN s USING (filer_id)""")

    # ---- match ballot candidates to TEC filers ----
    c.execute("""CREATE TABLE active AS SELECT DISTINCT filer_id FROM reports
                 WHERE period_end >= '20260101' AND form_type IN ('COH','CORCOH')""")
    c.execute("""CREATE TABLE fx AS
      SELECT f.*, regexp_replace(upper(strip_accents(f.name_last)), '[^A-Z]', '', 'g') ln,
             upper(strip_accents(f.name_first)) fn, a.filer_id IS NOT NULL is_active
      FROM filers f LEFT JOIN active a ON a.filer_id = f.id
      WHERE f.type IN ('COH','CORCOH','SPK','SCC','LEG','JCOH') AND length(f.name_last) > 1""")
    c.execute("""CREATE TABLE cand_m AS
      WITH b AS (SELECT *, regexp_replace(upper(strip_accents(last)), '[^A-Z]', '', 'g') bln,
                        CASE chamber WHEN 'HOUSE' THEN 'STATEREP' ELSE 'STATESEN' END off FROM ballot)
      SELECT b.*, f.id filer_id,
        (CASE WHEN f.office_sought = b.off AND TRY_CAST(regexp_extract(f.district_sought,'\\d+') AS INT) = b.district THEN 4 ELSE 0 END)
      + (CASE WHEN f.office_held = b.off AND TRY_CAST(f.district_held AS INT) = b.district THEN 3 ELSE 0 END)
      + (CASE WHEN f.is_active THEN 1 ELSE 0 END)
      + (CASE WHEN f.fn LIKE upper(strip_accents(split_part(b.first, ' ', 1))) || '%'
                OR f.fn LIKE '% ' || upper(strip_accents(split_part(b.first, ' ', 1))) || '%' THEN 6
              WHEN f.fn[1] = upper(strip_accents(b.first))[1] THEN 1 ELSE 0 END)
      + (CASE WHEN f.ln = b.bln THEN 1 ELSE 0 END) score
      FROM b LEFT JOIN fx f ON (f.ln = b.bln OR f.ln LIKE '%' || b.bln || '%' OR b.bln LIKE '%' || f.ln || '%')""")
    c.execute("""CREATE TABLE best AS SELECT * EXCLUDE (rn) FROM (
      SELECT *, row_number() OVER (PARTITION BY chamber, district, ballot_name ORDER BY score DESC NULLS LAST) rn
      FROM cand_m) WHERE rn = 1""")
    # Auto-accept: exact surname + first initial (score >= 2 with both), or a seat/designation hit.
    c.execute("""CREATE TABLE matched AS SELECT chamber, district, ballot_name,
        CASE WHEN score >= 4 OR (score >= 2 AND fi_ok AND ln_ok) THEN filer_id END filer_id,
        CASE WHEN score >= 4 OR (score >= 2 AND fi_ok AND ln_ok) THEN 'auto' END match_method
      FROM (SELECT b.*, f.fn[1] = upper(strip_accents(b.first))[1] fi_ok,
                   f.ln = regexp_replace(upper(strip_accents(b.last)), '[^A-Z]', '', 'g') ln_ok
            FROM best b LEFT JOIN fx f ON f.id = b.filer_id)""")
    for (ch, dist, name), fid in MANUAL.items():
        c.execute("UPDATE matched SET filer_id = ?, match_method = 'manual' WHERE chamber = ? AND district = ? AND ballot_name = ?",
                  [fid, ch, dist, name])

    # ---- reports: dedupe amendments (keep latest filing per filer/period) ----
    c.execute("""CREATE TABLE rpt AS SELECT * EXCLUDE (rn) FROM (
      SELECT r.*, row_number() OVER (PARTITION BY r.filer_id, r.period_start, r.period_end
                                     ORDER BY r.filed_date DESC NULLS LAST, r.report_id DESC) rn
      FROM reports r WHERE r.filer_id IN (SELECT filer_id FROM matched WHERE filer_id IS NOT NULL)
        AND r.form_type IN ('COH','CORCOH') AND r.period_end BETWEEN '20250101' AND '20261231') WHERE rn = 1""")

    # Reports are identified by period end date, not report_type: TEC's first type code
    # (reportTypeCd1, the only one Armadollar keeps) is sometimes A15DAYAFT or 500EXCEED on
    # what is really the 8-day or 30-day report.
    def one(lo, hi, alias):
        return f"""LEFT JOIN (SELECT * EXCLUDE (rn) FROM (SELECT *, row_number() OVER (PARTITION BY filer_id ORDER BY filed_date DESC, report_id DESC) rn
                     FROM rpt WHERE period_end BETWEEN '{lo}' AND '{hi}') WHERE rn = 1) {alias}
                   ON {alias}.filer_id = m.filer_id"""

    c.execute(f"""CREATE TABLE candidates AS
      SELECT b.chamber, b.district, b.ballot_name, b.party, b.votes, b.race_total_votes, b.vote_share, b.won,
             b.n_candidates, b.n_candidates >= 2 AND sum(CASE WHEN b.party IN ('DEMOCRAT','REPUBLICAN') THEN 1 ELSE 0 END)
                 OVER (PARTITION BY b.chamber, b.district) = 2 AS major_party_contested,
             f.office_held = (CASE b.chamber WHEN 'HOUSE' THEN 'STATEREP' ELSE 'STATESEN' END)
               AND TRY_CAST(f.district_held AS INT) = b.district AS incumbent,
             m.filer_id tec_filer_id, f.name tec_filer_name, m.match_method,
             t.party tec_party_tag, t.tag_source, t.tag_needs_review,
             CASE WHEN t.party IS NULL THEN NULL ELSE t.party = b.party END party_tag_agrees_with_ballot,
             e8.report_id e8_report_id, e8.report_type e8_report_type_code, e8.period_start e8_period_start, e8.period_end e8_period_end,
             e8.total_expenditures e8_expenditures, e8.total_contributions e8_contributions,
             e8.cash_on_hand e8_cash_on_hand, e8.loan_balance e8_loan_balance,
             e30.total_expenditures e30_expenditures, e30.total_contributions e30_contributions,
             e30.cash_on_hand e30_cash_on_hand,
             jul.total_expenditures jul_semiannual_expenditures, jul.total_contributions jul_semiannual_contributions,
             jul.cash_on_hand jul_cash_on_hand,
             CASE WHEN e8.filer_id IS NOT NULL OR e30.filer_id IS NOT NULL
                  THEN round(COALESCE(e30.total_expenditures,0) + COALESCE(e8.total_expenditures,0), 2) END general_phase_expenditures,
             CASE WHEN e8.filer_id IS NOT NULL OR e30.filer_id IS NOT NULL
                  THEN round(COALESCE(e30.total_contributions,0) + COALESCE(e8.total_contributions,0), 2) END general_phase_contributions,
             cy.cycle_expenditures, cy.cycle_contributions, cy.n_cycle_reports
      FROM ballot b
      JOIN matched m USING (chamber, district, ballot_name)
      LEFT JOIN filers f ON f.id = m.filer_id
      LEFT JOIN tags t ON t.filer_id = m.filer_id
      {one('20261015', '20261031', 'e8')}
      {one('20260915', '20261014', 'e30')}
      {one('20260625', '20260705', 'jul')}
      LEFT JOIN (SELECT filer_id, round(sum(total_expenditures), 2) cycle_expenditures, round(sum(total_contributions), 2) cycle_contributions,
                        count(*) n_cycle_reports FROM rpt WHERE period_end BETWEEN '20250101' AND '20261031' GROUP BY 1) cy
        ON cy.filer_id = m.filer_id
      ORDER BY b.chamber DESC, b.district, b.votes DESC""")

    c.execute("""CREATE TABLE races AS
      SELECT chamber, district, any_value(n_candidates) n_candidates, bool_or(major_party_contested) major_party_contested,
        max(CASE WHEN won THEN party END) winner_party,
        max(CASE WHEN party='DEMOCRAT' THEN ballot_name END) dem_name,
        max(CASE WHEN party='REPUBLICAN' THEN ballot_name END) rep_name,
        bool_or(party='DEMOCRAT' AND incumbent) dem_incumbent, bool_or(party='REPUBLICAN' AND incumbent) rep_incumbent,
        max(CASE WHEN party='DEMOCRAT' THEN votes END) dem_votes, max(CASE WHEN party='REPUBLICAN' THEN votes END) rep_votes,
        any_value(race_total_votes) total_votes,
        round(max(CASE WHEN party='DEMOCRAT' THEN votes END) / NULLIF(max(CASE WHEN party='DEMOCRAT' THEN votes END) + max(CASE WHEN party='REPUBLICAN' THEN votes END), 0), 4) dem_two_party_share,
        max(CASE WHEN party='DEMOCRAT' THEN e8_expenditures END) dem_e8_expenditures,
        max(CASE WHEN party='REPUBLICAN' THEN e8_expenditures END) rep_e8_expenditures,
        max(CASE WHEN party='DEMOCRAT' THEN general_phase_expenditures END) dem_general_phase_expenditures,
        max(CASE WHEN party='REPUBLICAN' THEN general_phase_expenditures END) rep_general_phase_expenditures,
        max(CASE WHEN party='DEMOCRAT' THEN cycle_expenditures END) dem_cycle_expenditures,
        max(CASE WHEN party='REPUBLICAN' THEN cycle_expenditures END) rep_cycle_expenditures,
        max(CASE WHEN party='DEMOCRAT' THEN e8_cash_on_hand END) dem_e8_cash_on_hand,
        max(CASE WHEN party='REPUBLICAN' THEN e8_cash_on_hand END) rep_e8_cash_on_hand
      FROM candidates GROUP BY 1, 2 ORDER BY chamber DESC, district""")

    c.execute("""CREATE TABLE reports_long AS
      SELECT m.chamber, m.district, m.ballot_name, r.filer_id, r.filer_name, r.report_id, r.form_type, r.report_type,
             r.period_start, r.period_end, r.filed_date, r.total_contributions, r.total_expenditures,
             r.cash_on_hand, r.loan_balance
      FROM rpt r JOIN matched m ON m.filer_id = r.filer_id
      ORDER BY m.chamber DESC, m.district, m.ballot_name, r.period_end""")

    for t in ("candidates", "races", "reports_long"):
        c.execute(f"COPY {t} TO '{OUT / (t + '.csv')}' (HEADER)")

    meta = dict(sos_version=sos_version, tec_data_through=data_through,
                candidates=c.execute("SELECT count(*) FROM candidates").fetchone()[0],
                matched=c.execute("SELECT count(tec_filer_id) FROM candidates").fetchone()[0],
                with_8day=c.execute("SELECT count(e8_period_end) FROM candidates").fetchone()[0],
                races=c.execute("SELECT count(*) FROM races").fetchone()[0])
    (OUT / "build_meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(meta, indent=2))
    for r in c.execute("SELECT chamber, district, ballot_name, party, votes FROM candidates WHERE tec_filer_id IS NULL").fetchall():
        print("UNMATCHED", r)
    for r in c.execute("SELECT chamber, district, ballot_name, party, tec_filer_name FROM candidates WHERE tec_filer_id IS NOT NULL AND e8_period_end IS NULL AND party IN ('DEMOCRAT','REPUBLICAN') AND n_candidates>1").fetchall():
        print("NO 8-DAY", r)


if __name__ == "__main__":
    main()
