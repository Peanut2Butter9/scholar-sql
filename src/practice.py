"""SQL practice on the frozen snapshot, with an automatic checker (used by 00_sql_practice.ipynb).

    check(3, "SELECT ...")   # runs your SQL and compares its result with the reference answer
    hint(3)                  # a nudge, without the answer
    solution(3)              # the reference SQL
    run("SELECT ...")        # explore freely; returns a DataFrame
    schema("papers")         # a table's columns with their comments

A result is correct when it holds the same rows as the reference (the same rule as execution accuracy in
src/evaluate.py: column order is ignored, row order only counts when the reference has ORDER BY).
Your SQL goes through the same guardrails as the LLM's, so it can only read.
"""
import re

import pandas as pd

import db, evaluate, guardrails

EXERCISES = [
    # --- level 1: SELECT, WHERE, ORDER BY, LIMIT ---
    {"level": 1, "question": "How many papers are in the database?",
     "hint": "COUNT(*) menghitung baris. Satu tabel saja: papers.",
     "sql": "SELECT COUNT(*) FROM papers"},
    {"level": 1, "question": "List the title and citation count of the 5 most cited papers, most cited first.",
     "hint": "ORDER BY cited_by_count DESC, lalu LIMIT 5. Tambahkan title sebagai penentu urutan kalau ada nilai seri.",
     "sql": "SELECT title, cited_by_count FROM papers ORDER BY cited_by_count DESC, title LIMIT 5"},
    {"level": 1, "question": "How many papers were published in 2024 and are open access?",
     "hint": "Dua syarat di WHERE digabung dengan AND. is_open_access bernilai 1 atau 0.",
     "sql": "SELECT COUNT(*) FROM papers WHERE publication_year = 2024 AND is_open_access = 1"},
    {"level": 1, "question": "Which papers have 'PatchCore' in their title? Show title and year, oldest first (then by title).",
     "hint": "title LIKE '%PatchCore%': % berarti 'teks apa pun'. Di SQLite, LIKE tidak membedakan huruf besar-kecil.",
     "sql": "SELECT title, publication_year FROM papers WHERE title LIKE '%PatchCore%' ORDER BY publication_year, title"},

    # --- level 2: COUNT, AVG, GROUP BY, HAVING ---
    {"level": 2, "question": "How many papers of each type (article, conference paper, ...) are there?",
     "hint": "GROUP BY type membuat satu kelompok per jenis; COUNT(*) menghitung isi tiap kelompok. Tampilkan type juga.",
     "sql": "SELECT type, COUNT(*) FROM papers GROUP BY type"},
    {"level": 2, "question": "What is the average citation count per paper in each publication year, rounded to 1 decimal, oldest year first?",
     "hint": "ROUND(AVG(cited_by_count), 1) dengan GROUP BY publication_year, lalu ORDER BY publication_year.",
     "sql": "SELECT publication_year, ROUND(AVG(cited_by_count), 1) FROM papers GROUP BY publication_year ORDER BY publication_year"},
    {"level": 2, "question": "What percentage of all papers is open access, rounded to 1 decimal?",
     "hint": "SUM(is_open_access) menghitung yang open access. Awas: bilangan bulat dibagi bilangan bulat hasilnya bulat (1 / 3 = 0); kalikan dengan 100.0 dulu.",
     "sql": "SELECT ROUND(100.0 * SUM(is_open_access) / COUNT(*), 1) FROM papers"},
    {"level": 2, "question": "Which publication years have more than 1,000 papers? Show the year and the number of papers.",
     "hint": "Filter atas hasil hitungan memakai HAVING, bukan WHERE: GROUP BY publication_year HAVING COUNT(*) > 1000.",
     "sql": "SELECT publication_year, COUNT(*) FROM papers GROUP BY publication_year HAVING COUNT(*) > 1000"},

    # --- level 3: JOIN, NULL ---
    {"level": 3, "question": "How many papers have no known venue?",
     "hint": "Nilai kosong adalah NULL, dan NULL tidak pernah sama dengan apa pun: pakai venue_id IS NULL, bukan = NULL.",
     "sql": "SELECT COUNT(*) FROM papers WHERE venue_id IS NULL"},
    {"level": 3, "question": "Which 5 journals have the most papers? Show the journal name and the number of papers, most first (then by name).",
     "hint": "JOIN venues v ON v.venue_id = p.venue_id, filter v.type = 'journal', GROUP BY venue, ORDER BY jumlah DESC, v.name.",
     "sql": "SELECT v.name, COUNT(*) AS n FROM papers p JOIN venues v ON v.venue_id = p.venue_id "
            "WHERE v.type = 'journal' GROUP BY v.venue_id ORDER BY n DESC, v.name LIMIT 5"},
    {"level": 3, "question": "How many papers appeared in each type of venue (journal, conference, repository, ...)? Show the venue type and the number of papers, most first. Leave out papers with no known venue.",
     "hint": "Jenis venue ada di venues.type: JOIN venues, lalu GROUP BY jenisnya. JOIN biasa sudah membuang paper yang venue_id-nya NULL.",
     "sql": "SELECT v.type, COUNT(*) AS n FROM papers p JOIN venues v ON v.venue_id = p.venue_id "
            "GROUP BY v.type ORDER BY n DESC, v.type"},
    {"level": 3, "question": "Which 5 benchmark datasets are named most often in papers published in 2025? Show the dataset and the number of papers, most first (then by dataset).",
     "hint": "Tahun ada di papers, dataset ada di paper_datasets: sambungkan lewat paper_id.",
     "sql": "SELECT d.dataset, COUNT(*) AS n FROM paper_datasets d JOIN papers p ON p.paper_id = d.paper_id "
            "WHERE p.publication_year = 2025 GROUP BY d.dataset ORDER BY n DESC, d.dataset LIMIT 5"},

    # --- level 4: several JOINs and the DISTINCT trap ---
    {"level": 4, "question": "How many papers have at least one author affiliated with an institution in Germany (country code 'DE')?",
     "hint": "affiliations JOIN institutions. Satu paper bisa punya beberapa penulis Jerman, jadi hitung COUNT(DISTINCT paper_id).",
     "sql": "SELECT COUNT(DISTINCT a.paper_id) FROM affiliations a JOIN institutions i ON i.institution_id = a.institution_id "
            "WHERE i.country_code = 'DE'"},
    {"level": 4, "question": "Which 10 institutions appear on the most papers? Show the institution name, its country and the number of papers, most first (then by name).",
     "hint": "Sama seperti soal sebelumnya, tapi GROUP BY institusi. Jangan lupa DISTINCT di dalam COUNT.",
     "sql": "SELECT i.name, i.country_code, COUNT(DISTINCT a.paper_id) AS n FROM affiliations a "
            "JOIN institutions i ON i.institution_id = a.institution_id GROUP BY i.institution_id ORDER BY n DESC, i.name LIMIT 10"},
    {"level": 4, "question": "Which 5 authors are first author of the most papers? Show the author name and the number of papers, most first (then by name).",
     "hint": "paper_authors punya author_position; first author = posisi 1. Nama penulis ada di tabel authors.",
     "sql": "SELECT au.name, COUNT(*) AS n FROM paper_authors pa JOIN authors au ON au.author_id = pa.author_id "
            "WHERE pa.author_position = 1 GROUP BY pa.author_id ORDER BY n DESC, au.name LIMIT 5"},

    # --- level 5: subqueries and CTEs ---
    {"level": 5, "question": "How many papers have more citations than the average paper?",
     "hint": "Rata-ratanya sendiri adalah sebuah query: WHERE cited_by_count > (SELECT AVG(cited_by_count) FROM papers).",
     "sql": "SELECT COUNT(*) FROM papers WHERE cited_by_count > (SELECT AVG(cited_by_count) FROM papers)"},
    {"level": 5, "question": "For papers that name the VisA dataset: how many are there per year, and what is their average citation count (rounded to 1 decimal)? Oldest year first.",
     "hint": "WITH visa AS (SELECT paper_id FROM paper_datasets WHERE dataset = 'VisA') lalu JOIN visa ke papers.",
     "sql": "WITH visa AS (SELECT paper_id FROM paper_datasets WHERE dataset = 'VisA') "
            "SELECT p.publication_year, COUNT(*), ROUND(AVG(p.cited_by_count), 1) FROM papers p "
            "JOIN visa ON visa.paper_id = p.paper_id GROUP BY p.publication_year ORDER BY p.publication_year"},
    {"level": 5, "question": "How many papers in the database cite at least one of the papers that ScholarRAG indexes?",
     "hint": "citations punya citing_id (yang mengutip) dan cited_id (yang dikutip). Sambungkan cited_id ke papers dengan in_scholarrag = 1, lalu hitung citing_id yang berbeda.",
     "sql": "SELECT COUNT(DISTINCT c.citing_id) FROM citations c JOIN papers p ON p.paper_id = c.cited_id WHERE p.in_scholarrag = 1"},

    # --- level 6: window functions ---
    {"level": 6, "question": "For each year from 2022 to 2026, which paper is the most cited? Show year, title and citation count, oldest year first.",
     "hint": "ROW_NUMBER() OVER (PARTITION BY publication_year ORDER BY cited_by_count DESC, title) memberi peringkat di dalam tiap tahun; ambil peringkat 1 di query luar.",
     "sql": "SELECT publication_year, title, cited_by_count FROM ("
            "SELECT publication_year, title, cited_by_count, ROW_NUMBER() OVER "
            "(PARTITION BY publication_year ORDER BY cited_by_count DESC, title) AS rk FROM papers "
            "WHERE publication_year BETWEEN 2022 AND 2026) WHERE rk = 1 ORDER BY publication_year"},
    {"level": 6, "question": "How many papers were published each year, and how many more (or fewer) than the year before? Oldest year first.",
     "hint": "LAG(nilai) OVER (ORDER BY publication_year) mengambil nilai dari baris sebelumnya. Tahun pertama tidak punya pembanding (NULL).",
     "sql": "SELECT publication_year, COUNT(*), COUNT(*) - LAG(COUNT(*)) OVER (ORDER BY publication_year) "
            "FROM papers GROUP BY publication_year ORDER BY publication_year"},
]
LEVELS = {1: "SELECT, WHERE, ORDER BY, LIMIT", 2: "COUNT, AVG, GROUP BY, HAVING", 3: "JOIN and NULL",
          4: "several JOINs and DISTINCT", 5: "subqueries and CTEs", 6: "window functions"}

_conn = None
solved = set()


def _connection():
    global _conn
    if _conn is None:
        _conn = db.connect()
    return _conn


def _exercise(n):
    if not 1 <= n <= len(EXERCISES):
        raise ValueError(f"exercises are numbered 1 to {len(EXERCISES)}")
    return EXERCISES[n - 1]


def _execute(sql, conn):
    """Guardrails, then the read-only run. Returns (result, error message)."""
    v = guardrails.validate(sql)
    if not v.ok:
        return None, v.error
    try:
        return db.run(conn, v.sql), ""
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def run(sql, conn=None):
    res, err = _execute(sql, conn or _connection())
    if err:
        print("Error:", err)
        return None
    return pd.DataFrame(res["rows"], columns=res["columns"])


def schema(table):
    m = re.search(rf"CREATE TABLE {table} \((.*?)\n\);", db.SCHEMA_SQL.read_text(), flags=re.S)
    print(m.group(1).strip("\n") if m else f"no table '{table}'; tables: {', '.join(db.table_names())}")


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
        ns = [i for i, ex in enumerate(EXERCISES, start=1) if ex["level"] == level]
        print(f"Level {level} ({name}): {''.join('✅' if i in solved else '⬜' for i in ns)}")
    print(f"{len(solved)} / {len(EXERCISES)} solved")
