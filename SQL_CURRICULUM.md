# Kurikulum SQL — dari dasar sampai tingkat industri

Peta jalan belajar SQL bertahap, memakai database ScholarSQL (`data/scholar.db`) sebagai bahan latihan.
Latihan inti ada di notebook dengan checker otomatis (`check()`); sebagian topik lanjutan butuh engine
lain (PostgreSQL) atau database yang bisa ditulis, dan itu ditandai.

**Tanda:** ✅ sudah dilatih &nbsp;•&nbsp; ▶️ ada di notebook sekarang &nbsp;•&nbsp; 🔜 belum / butuh engine lain.

---

## Tahap 0 — Fondasi &nbsp;✅ `00_sql_practice.ipynb` (Level 1–6, soal 1–20)

| Level | Topik |
|---|---|
| 1 | `SELECT`, `WHERE`, `ORDER BY`, `LIMIT` |
| 2 | agregat (`COUNT`/`SUM`/`AVG`), `GROUP BY`, `HAVING` |
| 3 | `JOIN` dan penanganan `NULL` |
| 4 | beberapa `JOIN` dan jebakan `COUNT(DISTINCT ...)` |
| 5 | subquery dan CTE (`WITH`) |
| 6 | window dasar (`ROW_NUMBER`, `LAG`) |

## Tahap 1 — Analitik menengah–lanjut &nbsp;▶️ `03_sql_advanced.ipynb` (Level 7–12, soal 21–38)

| Level | Topik |
|---|---|
| 7 | window mendalam: ranking/top-N per kelompok, running total, share (`OVER ()`), moving average (frame `ROWS BETWEEN`) |
| 8 | conditional aggregation & pivot: `CASE` di dalam agregat, `COUNT(DISTINCT CASE ...)` |
| 9 | subquery berkorelasi, `EXISTS`/`NOT EXISTS`, anti-join |
| 10 | self-join dan operasi himpunan (`UNION`/`INTERSECT`/`EXCEPT`) |
| 11 | recursive CTE, median tanpa fungsi bawaan, deduplikasi |
| 12 | pipeline analitik multi-CTE, menghindari double counting |

Selesaikan ini dulu sampai `progress()` penuh sebelum lanjut.

## Tahap 2 — Performa & struktur &nbsp;🔜 butuh `sqlite3` CLI pada salinan yang bisa ditulis

Operasi di bawah ini **menulis** atau di luar `SELECT`, jadi diblokir harness read-only di notebook.
Latih dengan `sqlite3 data/scholar.db` (bukan file beku `scholar_2026-10-27.db`), atau DuckDB.

- `EXPLAIN QUERY PLAN`: membaca `SEARCH ... USING INDEX` vs `SCAN` (pindai penuh).
- Index: kapan membantu, index komposit, urutan kolom, trade-off (tulis lebih lambat, makan ruang).
- `VIEW` untuk query yang sering dipakai; di Postgres ada *materialized view*.
- Transaksi, ACID, isolation level (konsep).
- DDL: `CREATE`/`ALTER TABLE`, constraint (`PRIMARY KEY`, `FOREIGN KEY`, `CHECK`, `UNIQUE`), tipe data, generated column.

## Tahap 3 — SQL lanjutan khas PostgreSQL &nbsp;🔜 butuh PostgreSQL

Pasang Postgres lokal (atau DuckDB untuk sebagian), impor data, lalu latih:

- Agregat `FILTER (WHERE ...)` — pivot lebih bersih daripada `CASE`.
- `DISTINCT ON` untuk satu baris per kelompok tanpa window.
- Frame window `RANGE`/`GROUPS`, `EXCLUDE`; `QUALIFY` (DuckDB/warehouse) untuk menyaring window tanpa subquery.
- Array, `JSON`/`JSONB`, `LATERAL` join, `generate_series()`.
- `GROUPING SETS` / `ROLLUP` / `CUBE` untuk subtotal.
- Date/time & interval, regex, full-text search.

## Tahap 4 — Gudang data & analytics engineering &nbsp;🔜

- Engine kolumnar: BigQuery / Snowflake / DuckDB — partisi, clustering, fungsi aproksimasi, sampling.
- Pemodelan data: normalisasi vs denormalisasi, star/snowflake schema, tabel fact & dimension, slowly changing dimensions.
- Pola analitik: funnel, retention/cohort, sessionization, gaps-and-islands lanjutan.
- dbt: model, `test`, materialisasi incremental, dokumentasi, lineage.

## Tahap 5 — Produksi & wawancara &nbsp;🔜

- Query tuning: statistik & `ANALYZE`, join order, sargability, hindari pola N+1.
- Data quality checks; upsert idempoten (`MERGE` / `INSERT ... ON CONFLICT`).
- Keamanan: least privilege, query berparameter (anti SQL injection).
- Latihan wawancara: top-N per kelompok, median/persentil, running total, cohort, deduplikasi.

---

## Cara melatih tiap tahap

- **Tahap 0–1:** notebook di repo ini, dinilai otomatis oleh `check()`.
- **Tahap 2+:** `sqlite3 data/scholar.db` untuk index/EXPLAIN/DDL; untuk fitur Postgres/warehouse, pasang
  PostgreSQL atau DuckDB di laptop (ringan) dan impor beberapa tabel sebagai CSV.

## Sumber yang bagus

- **Dasar interaktif:** SQLBolt, Mode Analytics SQL Tutorial.
- **Latihan:** PGExercises (Postgres), StrataScratch / LeetCode Database (soal wawancara).
- **Referensi:** dokumentasi SQLite (`sqlite.org`) dan PostgreSQL (`postgresql.org/docs`).
- **Performa & index:** *Use The Index, Luke* (`use-the-index-luke.com`).
- **Konsep sistem data:** buku *Designing Data-Intensive Applications* (Martin Kleppmann).
