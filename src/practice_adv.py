"""Advanced SQL practice on the same frozen snapshot (used by 03_sql_advanced.ipynb).

Picks up after 00_sql_practice.ipynb (levels 1-6, questions 1-20): levels 7-12, questions 21-38.
Same checker and rules as src/practice.py: a result is correct when it holds the same rows as the
reference (column order and names are ignored; row order counts only when the reference has a
top-level ORDER BY). Your SQL goes through the same read-only guardrails as the LLM's.

    check(21, "SELECT ...")   # run your SQL for question 21 and compare with the reference
    hint(21)                  # a nudge, without the answer
    solution(21)              # the reference SQL
    run("SELECT ...")         # explore freely; returns a DataFrame
    schema("papers")          # a table's columns with their comments
    progress()                # which questions are solved

The answers live here, so do not use these questions for set A.
"""
import pandas as pd

import evaluate
from practice import _connection, _execute, run, schema   # reuse the engine, explore and schema helpers

START = 21   # soal pertama di sini; 00_sql_practice.ipynb berhenti di soal 20

EXERCISES = [
    # --- level 7: window functions in depth (ranking, running totals, shares, moving averages) ---
    {"level": 7, "question": "For each venue type, show its 3 most cited papers: venue type, title and citation count. "
                             "Break ties by title. Order by venue type A-Z, then citation count high to low.",
     "hint": "ROW_NUMBER() OVER (PARTITION BY v.type ORDER BY p.cited_by_count DESC, p.title) memberi peringkat di dalam "
             "tiap jenis venue. Bungkus sebagai subquery, lalu ambil baris dengan peringkat <= 3.",
     "sql": "SELECT venue_type, title, cited_by_count FROM ("
            "SELECT v.type AS venue_type, p.title, p.cited_by_count, "
            "ROW_NUMBER() OVER (PARTITION BY v.type ORDER BY p.cited_by_count DESC, p.title) AS rk "
            "FROM papers p JOIN venues v ON v.venue_id = p.venue_id) "
            "WHERE rk <= 3 ORDER BY venue_type, cited_by_count DESC, title"},
    {"level": 7, "question": "For each publication year, show the year, the number of papers that year, and the running "
                             "(cumulative) number of papers up to and including that year. Oldest year first.",
     "hint": "Kelompokkan per tahun dulu (COUNT(*)), lalu jumlahkan berjalan dengan window di atas hasil agregat: "
             "SUM(COUNT(*)) OVER (ORDER BY publication_year).",
     "sql": "SELECT publication_year, COUNT(*) AS papers_that_year, "
            "SUM(COUNT(*)) OVER (ORDER BY publication_year) AS cumulative_papers "
            "FROM papers GROUP BY publication_year ORDER BY publication_year"},
    {"level": 7, "question": "For each paper type, show the type, its number of papers, and its share of all papers as a "
                             "percentage rounded to 1 decimal. Largest count first, then type A-Z.",
     "hint": "SUM(COUNT(*)) OVER () tanpa PARTITION adalah total semua paper. Share = 100.0 * COUNT(*) / total; "
             "kalikan 100.0 agar pembagian bilangan bulat tidak jadi 0.",
     "sql": "SELECT type, COUNT(*) AS n, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS pct_of_all "
            "FROM papers GROUP BY type ORDER BY n DESC, type"},
    {"level": 7, "question": "Per year, show the year, the average citation count of that year's papers (1 decimal), and "
                             "the 3-year moving average of that yearly average over the current and two previous years "
                             "(1 decimal). Oldest year first.",
     "hint": "Hitung rata-rata per tahun di sebuah CTE, lalu rata-ratakan dengan bingkai baris: "
             "AVG(avg_cites) OVER (ORDER BY yr ROWS BETWEEN 2 PRECEDING AND CURRENT ROW).",
     "sql": "WITH yearly AS (SELECT publication_year AS yr, AVG(cited_by_count) AS avg_cites "
            "FROM papers GROUP BY publication_year) "
            "SELECT yr, ROUND(avg_cites, 1) AS avg_citations, "
            "ROUND(AVG(avg_cites) OVER (ORDER BY yr ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 1) AS moving_avg_3yr "
            "FROM yearly ORDER BY yr"},

    # --- level 8: conditional aggregation and pivots (CASE inside aggregates) ---
    {"level": 8, "question": "For each year from 2022 to 2026, show the year, the number of open-access papers and the "
                             "number of non-open-access papers in separate columns. Oldest year first.",
     "hint": "Ubah baris jadi kolom dengan SUM(CASE WHEN ... THEN 1 ELSE 0 END): satu CASE untuk is_open_access = 1, "
             "satu lagi untuk = 0.",
     "sql": "SELECT publication_year, "
            "SUM(CASE WHEN is_open_access = 1 THEN 1 ELSE 0 END) AS open_access, "
            "SUM(CASE WHEN is_open_access = 0 THEN 1 ELSE 0 END) AS not_open_access "
            "FROM papers WHERE publication_year BETWEEN 2022 AND 2026 "
            "GROUP BY publication_year ORDER BY publication_year"},
    {"level": 8, "question": "For the 5 countries whose institutions appear on the most distinct papers in 2024-2026, show "
                             "the country code and the number of distinct papers in 2024, 2025 and 2026 in separate "
                             "columns. Most papers over the three years first, then country code.",
     "hint": "Gabungkan COUNT(DISTINCT ...) dengan CASE: COUNT(DISTINCT CASE WHEN publication_year = 2024 THEN paper_id END) "
             "hanya menghitung paper 2024. Urutkan dengan COUNT(DISTINCT paper_id) keseluruhan.",
     "sql": "SELECT i.country_code, "
            "COUNT(DISTINCT CASE WHEN p.publication_year = 2024 THEN p.paper_id END) AS y2024, "
            "COUNT(DISTINCT CASE WHEN p.publication_year = 2025 THEN p.paper_id END) AS y2025, "
            "COUNT(DISTINCT CASE WHEN p.publication_year = 2026 THEN p.paper_id END) AS y2026 "
            "FROM affiliations a JOIN institutions i ON i.institution_id = a.institution_id "
            "JOIN papers p ON p.paper_id = a.paper_id "
            "WHERE p.publication_year BETWEEN 2024 AND 2026 AND i.country_code IS NOT NULL "
            "GROUP BY i.country_code ORDER BY COUNT(DISTINCT p.paper_id) DESC, i.country_code LIMIT 5"},
    {"level": 8, "question": "For each venue type, show the type, the number of papers, how many are open access, and the "
                             "open-access rate as a percentage (1 decimal). Most papers first, then type A-Z. Leave out "
                             "papers with no known venue.",
     "hint": "SUM(p.is_open_access) sudah menghitung yang open access (nilainya 1/0). Rate = "
             "100.0 * SUM(p.is_open_access) / COUNT(*).",
     "sql": "SELECT v.type, COUNT(*) AS n, SUM(p.is_open_access) AS open_access, "
            "ROUND(100.0 * SUM(p.is_open_access) / COUNT(*), 1) AS open_access_pct "
            "FROM papers p JOIN venues v ON v.venue_id = p.venue_id "
            "GROUP BY v.type ORDER BY n DESC, v.type"},

    # --- level 9: correlated subqueries, EXISTS and anti-joins ---
    {"level": 9, "question": "How many papers are never cited by any other paper in the database?",
     "hint": "Anti-join dengan NOT EXISTS: paper yang tidak pernah muncul sebagai cited_id. "
             "WHERE NOT EXISTS (SELECT 1 FROM citations c WHERE c.cited_id = p.paper_id).",
     "sql": "SELECT COUNT(*) FROM papers p "
            "WHERE NOT EXISTS (SELECT 1 FROM citations c WHERE c.cited_id = p.paper_id)"},
    {"level": 9, "question": "How many papers have no recorded affiliation at all (no author linked to any institution)?",
     "hint": "Paper yang tidak punya satu pun baris di affiliations: "
             "WHERE NOT EXISTS (SELECT 1 FROM affiliations a WHERE a.paper_id = p.paper_id).",
     "sql": "SELECT COUNT(*) FROM papers p "
            "WHERE NOT EXISTS (SELECT 1 FROM affiliations a WHERE a.paper_id = p.paper_id)"},
    {"level": 9, "question": "For the 5 papers with the highest global citation count, show the title, the global citation "
                             "count, and how many papers inside this database cite it. Most cited (global) first, ties by "
                             "title.",
     "hint": "Subquery berkorelasi di SELECT: (SELECT COUNT(*) FROM citations c WHERE c.cited_id = p.paper_id) dihitung "
             "ulang untuk tiap paper p di query luar.",
     "sql": "SELECT p.title, p.cited_by_count, "
            "(SELECT COUNT(*) FROM citations c WHERE c.cited_id = p.paper_id) AS cited_in_db "
            "FROM papers p ORDER BY p.cited_by_count DESC, p.title LIMIT 5"},

    # --- level 10: self-joins and set operations ---
    {"level": 10, "question": "How many unordered pairs of papers cite each other both ways (A cites B and B cites A)? "
                              "Count each pair once.",
     "hint": "Self-join citations dengan dirinya sendiri: b.citing_id = a.cited_id AND b.cited_id = a.citing_id. "
             "Syarat a.citing_id < a.cited_id supaya tiap pasangan dihitung sekali.",
     "sql": "SELECT COUNT(*) FROM citations a "
            "JOIN citations b ON b.citing_id = a.cited_id AND b.cited_id = a.citing_id "
            "WHERE a.citing_id < a.cited_id"},
    {"level": 10, "question": "Which 5 pairs of authors have co-authored the most papers together? Show the two author "
                              "names and the number of shared papers, most first (then by the two names).",
     "hint": "Self-join paper_authors pada paper_id yang sama dengan pa1.author_id < pa2.author_id (tiap pasangan sekali), "
             "lalu JOIN authors dua kali untuk kedua nama. Hitung jumlah paper bersama.",
     "sql": "SELECT au1.name AS author_1, au2.name AS author_2, COUNT(*) AS shared_papers "
            "FROM paper_authors pa1 "
            "JOIN paper_authors pa2 ON pa2.paper_id = pa1.paper_id AND pa1.author_id < pa2.author_id "
            "JOIN authors au1 ON au1.author_id = pa1.author_id "
            "JOIN authors au2 ON au2.author_id = pa2.author_id "
            "GROUP BY pa1.author_id, pa2.author_id ORDER BY shared_papers DESC, author_1, author_2 LIMIT 5"},
    {"level": 10, "question": "How many countries have at least one paper published in 2018 but no paper published in 2026?",
     "hint": "Himpunan negara 2018 dikurangi himpunan negara 2026 dengan EXCEPT (membuang yang ada di query kedua), "
             "lalu COUNT baris hasilnya.",
     "sql": "SELECT COUNT(*) FROM ("
            "SELECT DISTINCT i.country_code FROM affiliations a "
            "JOIN institutions i ON i.institution_id = a.institution_id "
            "JOIN papers p ON p.paper_id = a.paper_id "
            "WHERE p.publication_year = 2018 AND i.country_code IS NOT NULL "
            "EXCEPT "
            "SELECT DISTINCT i.country_code FROM affiliations a "
            "JOIN institutions i ON i.institution_id = a.institution_id "
            "JOIN papers p ON p.paper_id = a.paper_id "
            "WHERE p.publication_year = 2026 AND i.country_code IS NOT NULL)"},

    # --- level 11: recursive CTEs, median and deduplication ---
    {"level": 11, "question": "List every year from the earliest to the latest publication year in the data, with the "
                              "number of papers each year, including any in-between year with zero papers. Oldest first.",
     "hint": "CTE rekursif untuk deret tahun: mulai dari MIN(year), UNION ALL yr + 1 sampai MAX(year). "
             "LEFT JOIN ke papers lalu COUNT(paper_id) supaya tahun kosong tetap muncul dengan 0.",
     "sql": "WITH RECURSIVE bounds AS (SELECT MIN(publication_year) AS lo, MAX(publication_year) AS hi FROM papers), "
            "years(yr) AS (SELECT lo FROM bounds UNION ALL SELECT yr + 1 FROM years, bounds WHERE yr < hi) "
            "SELECT y.yr AS publication_year, COUNT(p.paper_id) AS papers "
            "FROM years y LEFT JOIN papers p ON p.publication_year = y.yr "
            "GROUP BY y.yr ORDER BY y.yr"},
    {"level": 11, "question": "What is the median citation count of all papers?",
     "hint": "SQLite tidak punya MEDIAN. Beri nomor urut dengan ROW_NUMBER() OVER (ORDER BY cited_by_count) dan hitung "
             "total baris COUNT(*) OVER (); ambil baris tengah ((n+1)/2 dan (n+2)/2) lalu AVG agar jumlah genap benar.",
     "sql": "WITH ordered AS (SELECT cited_by_count AS c, "
            "ROW_NUMBER() OVER (ORDER BY cited_by_count) AS rn, COUNT(*) OVER () AS n FROM papers) "
            "SELECT AVG(c) AS median_citations FROM ordered WHERE rn IN ((n + 1) / 2, (n + 2) / 2)"},
    {"level": 11, "question": "For each country, show the single most cited paper by an author affiliated there: country "
                              "code, paper title and citation count. One row per country. Order by that citation count "
                              "high to low, then country code. Skip papers with no country.",
     "hint": "Dedup dulu pasangan (negara, paper) dengan DISTINCT di CTE; lalu "
             "ROW_NUMBER() OVER (PARTITION BY country_code ORDER BY cited_by_count DESC, title) dan ambil rk = 1.",
     "sql": "WITH paper_country AS (SELECT DISTINCT i.country_code AS cc, p.paper_id, p.title, p.cited_by_count "
            "FROM affiliations a JOIN institutions i ON i.institution_id = a.institution_id "
            "JOIN papers p ON p.paper_id = a.paper_id WHERE i.country_code IS NOT NULL), "
            "ranked AS (SELECT cc, title, cited_by_count, "
            "ROW_NUMBER() OVER (PARTITION BY cc ORDER BY cited_by_count DESC, title) AS rk FROM paper_country) "
            "SELECT cc AS country_code, title, cited_by_count FROM ranked WHERE rk = 1 "
            "ORDER BY cited_by_count DESC, country_code"},

    # --- level 12: analytics pipelines (multi-CTE) and real-world shape ---
    {"level": 12, "question": "Among the 10 institutions that appear on the most distinct papers, show the institution "
                              "name, its number of distinct papers, and its average citation count per paper (1 decimal). "
                              "Most papers first, then name.",
     "hint": "Dua langkah supaya paper tak terhitung ganda: CTE pertama ambil pasangan unik (institusi, paper, sitasi) "
             "dengan DISTINCT; CTE kedua COUNT dan AVG per institusi; lalu JOIN nama, ORDER BY papers DESC, LIMIT 10.",
     "sql": "WITH inst_paper AS (SELECT DISTINCT a.institution_id, p.paper_id, p.cited_by_count "
            "FROM affiliations a JOIN papers p ON p.paper_id = a.paper_id), "
            "per_inst AS (SELECT institution_id, COUNT(*) AS papers, ROUND(AVG(cited_by_count), 1) AS avg_citations "
            "FROM inst_paper GROUP BY institution_id) "
            "SELECT i.name, t.papers, t.avg_citations FROM per_inst t "
            "JOIN institutions i ON i.institution_id = t.institution_id "
            "ORDER BY t.papers DESC, i.name LIMIT 10"},
    {"level": 12, "question": "For papers that name the MVTec AD dataset, show per year: the year, the number of such "
                              "papers, and the percentage that are open access (1 decimal). Oldest year first.",
     "hint": "Ambil paper MVTec AD lewat CTE, JOIN ke papers, lalu per tahun: COUNT(*) dan "
             "100.0 * SUM(is_open_access) / COUNT(*) dibulatkan 1 desimal.",
     "sql": "WITH mvtec AS (SELECT paper_id FROM paper_datasets WHERE dataset = 'MVTec AD') "
            "SELECT p.publication_year, COUNT(*) AS papers, "
            "ROUND(100.0 * SUM(p.is_open_access) / COUNT(*), 1) AS open_access_pct "
            "FROM papers p JOIN mvtec m ON m.paper_id = p.paper_id "
            "GROUP BY p.publication_year ORDER BY p.publication_year"},
]
LEVELS = {7: "window functions in depth", 8: "conditional aggregation and pivots",
          9: "correlated subqueries, EXISTS and anti-joins", 10: "self-joins and set operations",
          11: "recursive CTEs, median and deduplication", 12: "analytics pipelines (multi-CTE)"}

solved = set()


def _exercise(n):
    if not START <= n < START + len(EXERCISES):
        raise ValueError(f"exercises are numbered {START} to {START + len(EXERCISES) - 1}")
    return EXERCISES[n - START]


def hint(n):
    print(_exercise(n)["hint"])


def solution(n):
    print(_exercise(n)["sql"])


def check(n, sql, conn=None, show=5):
    """Print whether `sql` answers exercise n, with a reason when it does not. Returns True or False."""
    conn = conn or _connection()
    ex = _exercise(n)
    if not (sql or "").strip():
        print(f"Q{n}: write your SQL between the quotes first.")
        return False
    mine, err = _execute(sql, conn)
    if err:
        print(f"❌ Q{n}: the query does not run.\n   {err}")
        if "no such column" in err:
            print("   Check the column names with schema('<table>').")
        return False
    ref, _ = _execute(ex["sql"], conn)
    ordered = evaluate.has_order_by(ex["sql"])
    ok = evaluate.results_match(ref["rows"], mine["rows"], ordered)
    if ok:
        solved.add(n)
        print(f"✅ Q{n}: correct.")
    else:
        g, p = ref["rows"], mine["rows"]
        if len(g) != len(p):
            why = f"expected {len(g)} row(s), got {len(p)}"
        elif g and len(g[0]) != len(p[0]):
            why = f"expected {len(g[0])} column(s), got {len(p[0])}: return only what the question asks for"
        elif ordered and evaluate.results_match(g, p, ordered=False):
            why = "the right rows in the wrong order: check ORDER BY"
        else:
            why = "the same number of rows and columns, but different values"
        print(f"❌ Q{n}: {why}. hint({n}) gives a nudge.")
    if show and mine["rows"]:
        print(f"   your result ({len(mine['rows'])} row(s)):")
        print(pd.DataFrame(mine["rows"][:show], columns=mine["columns"]).to_string(index=False))
    return ok


def progress():
    for level, name in LEVELS.items():
        ns = [START + i for i, ex in enumerate(EXERCISES) if ex["level"] == level]
        print(f"Level {level} ({name}): {''.join('✅' if i in solved else '⬜' for i in ns)}")
    print(f"{len(solved)} / {len(EXERCISES)} solved")
