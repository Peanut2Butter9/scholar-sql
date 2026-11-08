# Bagaimana SQL Bekerja — dan Bagaimana ScholarSQL Dibangun

Dokumen ini dua bagian:

- **Bagian 1** menjelaskan SQL secara umum: apa, mengapa, dan bagaimana ia bekerja — istilah, sintaks,
  perbedaan *urutan menulis* dan *urutan eksekusi*, serta bagaimana mesin menjalankan sebuah query.
- **Bagian 2** menjelaskan khusus proyek ini: bagaimana ScholarSQL dibuat — mulai dari pembuatan database,
  lalu kumpulan pertanyaan, lalu kunci jawaban (gold SQL), dan untuk apa masing-masing.

Pendamping: [`SQL_CURRICULUM.md`](SQL_CURRICULUM.md) (peta jalan belajar), `00_sql_practice.ipynb` dan
`03_sql_advanced.ipynb` (latihan).

---

# Bagian 1 — SQL secara umum

## 1. Apa itu SQL, dan mengapa ada

**SQL** (*Structured Query Language*) adalah bahasa untuk berbicara dengan **database relasional** —
data yang disimpan sebagai tabel yang saling berhubungan.

Yang membuatnya khas: SQL **deklaratif**. Kamu menyatakan *apa* yang kamu inginkan, bukan *bagaimana*
mengambilnya. Kamu menulis "jumlah paper per tahun, urut dari terlama", dan mesin yang memutuskan langkah
fisiknya (indeks mana dipakai, urutan join, dsb.). Bandingkan dengan Python yang **imperatif**: di sana kamu
menulis tiap langkah loop sendiri.

Kenapa pakai database relasional + SQL:

- **Terstruktur & konsisten.** Skema dan constraint menjaga bentuk data (ACID: transaksi aman).
- **Query ad-hoc.** Satu bahasa untuk menjawab pertanyaan yang belum terbayang saat data dibuat.
- **Dioptimalkan mesin.** Kamu fokus ke *apa*; optimizer mengurus *bagaimana* agar cepat.

## 2. Model relasional (istilah dasar)

| Istilah | Arti |
|---|---|
| **Tabel** (*relation*) | sekumpulan baris dengan kolom yang sama, mis. `papers` |
| **Baris** (*row / record*) | satu entitas, mis. satu paper |
| **Kolom** (*column / field*) | satu atribut bertipe, mis. `publication_year INTEGER` |
| **Primary key (PK)** | kolom yang mengidentifikasi baris secara unik, mis. `paper_id` |
| **Foreign key (FK)** | kolom yang menunjuk PK tabel lain → membentuk relasi |
| **Skema** (*schema*) | definisi semua tabel, tipe, dan constraint |
| **NULL** | nilai *tidak diketahui* (bukan 0, bukan string kosong) |

**Relasi antar tabel:**

- **Satu-ke-banyak:** satu venue punya banyak paper (`papers.venue_id` → `venues.venue_id`).
- **Banyak-ke-banyak:** satu paper punya banyak penulis dan satu penulis punya banyak paper. Ini butuh
  **tabel jembatan** berisi pasangan kunci, mis. `paper_authors(paper_id, author_id)`.

**NULL dan logika tiga nilai.** Perbandingan apa pun dengan NULL menghasilkan *UNKNOWN*, bukan TRUE/FALSE.
Karena itu `x = NULL` tidak pernah benar; pakai `x IS NULL` / `x IS NOT NULL`.

## 3. Keluarga perintah SQL

| Kelompok | Perintah | Fungsi |
|---|---|---|
| **DQL** | `SELECT` | membaca data (fokus belajar di sini) |
| **DML** | `INSERT`, `UPDATE`, `DELETE` | mengubah isi data |
| **DDL** | `CREATE`, `ALTER`, `DROP` | mengubah struktur (tabel, indeks, view) |
| **TCL** | `BEGIN`, `COMMIT`, `ROLLBACK` | transaksi (kelompok perubahan yang atomik) |
| **DCL** | `GRANT`, `REVOKE` | izin akses |

> Di ScholarSQL, hanya **DQL (`SELECT`)** yang diizinkan — lihat Bagian 2.

## 4. Anatomi sebuah `SELECT`

```sql
SELECT   v.type, COUNT(*) AS n           -- proyeksi: kolom & agregat yang ditampilkan
FROM     papers p                        -- sumber baris
JOIN     venues v ON v.venue_id = p.venue_id   -- sambung tabel lewat kunci
WHERE    p.publication_year >= 2024      -- predikat BARIS (sebelum dikelompokkan)
GROUP BY v.type                          -- bentuk satu kelompok per nilai
HAVING   COUNT(*) > 50                    -- predikat KELOMPOK (setelah dihitung)
ORDER BY n DESC                          -- urutan hasil
LIMIT    10;                             -- jumlah baris maksimum
```

Istilah yang muncul:

- **clause** (klausa): tiap bagian berhuruf kapital (`SELECT`, `FROM`, `WHERE`, …).
- **predicate** (predikat): syarat benar/salah, mis. `publication_year >= 2024`.
- **aggregate** (agregat): fungsi yang meringkas banyak baris jadi satu nilai: `COUNT`, `SUM`, `AVG`, `MIN`, `MAX`.
- **alias**: nama pendek, mis. `p`, `v`, atau `AS n` untuk kolom.
- **join**: `INNER` (hanya yang berpasangan), `LEFT` (semua kiri; kanan NULL bila tak ada pasangan),
  `RIGHT`, `FULL`, `CROSS`, dan **self-join** (tabel disambung ke dirinya sendiri).
- **subquery**: query di dalam query. **CTE** (`WITH nama AS (...)`): subquery yang diberi nama di depan.
- **window function**: hitungan di atas sekelompok baris *tanpa* meringkasnya (`ROW_NUMBER() OVER (...)`).

## 5. Urutan **menulis** vs urutan **eksekusi** (inti yang sering bikin bingung)

SQL **ditulis** dalam satu urutan tetap, tetapi **dijalankan** dalam urutan logis yang berbeda:

| Urutan menulis (sintaks) | Urutan eksekusi (logis) |
|---|---|
| 1. `SELECT` | 1. `FROM` / `JOIN` — kumpulkan & sambung baris |
| 2. `FROM` / `JOIN` | 2. `WHERE` — saring baris |
| 3. `WHERE` | 3. `GROUP BY` — kelompokkan |
| 4. `GROUP BY` | 4. `HAVING` — saring kelompok |
| 5. `HAVING` | 5. `SELECT` — hitung kolom, agregat, **window**, dan alias |
| 6. `ORDER BY` | 6. `DISTINCT` — buang duplikat |
| 7. `LIMIT` / `OFFSET` | 7. `ORDER BY` — urutkan |
| | 8. `LIMIT` / `OFFSET` — potong |

Perbedaan ini menjelaskan hampir semua error pemula:

- **`WHERE` vs `HAVING`.** `WHERE` jalan sebelum pengelompokan, `HAVING` sesudah. Jadi `WHERE COUNT(*) > 50`
  error (hitungannya belum ada); syarat atas agregat harus di `HAVING`.
- **Alias belum ada saat `WHERE`.** Alias kolom dibuat di fase `SELECT` (langkah 5), jadi tak bisa dipakai di
  `WHERE` (langkah 2). Tapi **boleh di `ORDER BY`** (langkah 7, setelah `SELECT`). *Catatan SQLite:* SQLite
  longgar dan mengizinkan alias juga di `GROUP BY`/`HAVING`; itu ekstensi, jangan diandalkan lintas database.
- **Window function tak bisa di `WHERE`.** Window dihitung di fase `SELECT`, jadi untuk menyaring hasilnya
  (mis. `rk <= 3`) bungkus dulu sebagai subquery/CTE lalu saring di query luar.
- **`LIMIT` jalan terakhir.** `ORDER BY` menentukan baris mana yang lolos `LIMIT`. Tanpa tie-breaker, baris
  dengan nilai urut yang sama bisa muncul sembarang — hasil jadi tak deterministik.

> Ini urutan **logis**, bukan keharusan fisik. Optimizer boleh menjalankan dengan cara lain (mis. memakai
> indeks lebih dulu) selama **hasilnya sama persis** dengan model logis di atas.

## 6. Bagaimana mesin menjalankan sebuah query

1. **Parse** — teks SQL diperiksa sintaksnya dan diubah jadi pohon (*parse tree*).
2. **Bind / resolve** — nama tabel & kolom dicocokkan ke skema.
3. **Optimize / plan** — *query planner* memilih rencana: indeks mana dipakai, urutan join, berdasarkan
   statistik data. Satu query deklaratif bisa punya banyak rencana yang sah.
4. **Execute** — rencana dijalankan, baris mengalir keluar.

Dua konsep terkait:

- **Indeks** = struktur bantu (umumnya B-tree) agar pencarian cepat tanpa memindai seluruh tabel —
  seperti indeks di belakang buku. Mempercepat `WHERE`/`JOIN` pada kolomnya, tapi memperlambat tulis dan
  memakan ruang. Itu kompromi memakai indeks.
- **`EXPLAIN QUERY PLAN`** memperlihatkan rencana: `SEARCH ... USING INDEX` (pakai indeks) vs `SCAN`
  (pindai penuh).

## 7. Dialek

Ada standar ANSI SQL, lalu tiap mesin punya **dialek**: SQLite, PostgreSQL, MySQL, SQL Server, BigQuery.
Inti (SELECT/JOIN/GROUP BY/window) sama; fungsi bawaan dan fitur lanjutan berbeda. **ScholarSQL memakai
SQLite.**

---

# Bagian 2 — Bagaimana ScholarSQL dibangun

ScholarSQL adalah sistem **Text-to-SQL**: pertanyaan bahasa Inggris masuk, SQL dibuat, dijalankan aman,
lalu jawaban bahasa alami keluar. Supaya kualitasnya bisa **diukur**, tiga bahan dibuat lebih dulu dan
dibekukan sebelum pipeline pernah melihatnya:

1. **Database** — dunia yang ditanyai.
2. **Pertanyaan** — alat ukur (soal ujian).
3. **Kunci jawaban (gold SQL)** — jawaban benar untuk menilai.

Lalu dibangun pipeline + evaluasi yang memakai ketiganya.

## 1. Pembuatan database (M0)

**Sumber: OpenAlex** (katalog karya ilmiah terbuka). `src/ingest_openalex.py` mengambil karya lewat API
`/works` dengan filter: judul/abstrak mengandung "anomaly detection" + kata kunci visual
(`image/images/visual/video/pixel/defect`), topik `T11512`/`T12111`, tahun 2018–2026, tipe
`article|conference-paper|preprint|review`.

- **Fetch yang bisa dilanjut.** 200 karya per halaman, paging pakai cursor; tiap halaman ditambahkan ke
  `data/raw/works.jsonl` dan cursor disimpan, jadi fetch yang berhenti bisa lanjut. Paging butuh API key
  OpenAlex gratis (`OPENALEX_API_KEY` di `.env`).
- **Melengkapi.** 200 paper yang diindeks ScholarRAG tapi terlewat filter dicari lewat DOI arXiv-nya.
- **Build.** `data/scholar.db` dibangun ulang dari `works.jsonl` + `schema.sql`. Beberapa versi dari satu
  paper (praprint + versi terbit) **digabung jadi satu baris** (`merge_duplicates`; daftarnya diaudit ke
  `data/merged_papers.csv`). Hasil akhir **6.828 paper**.

**Skema: 10 tabel.** `schema.sql` adalah DDL sekaligus **deskripsi skema yang dibaca LLM** (lewat
`src/db.py`), jadi komentar tiap kolom harus akurat — komentar yang salah menghasilkan SQL yang salah.

| Tabel | Satu baris per | Kaitan |
|---|---|---|
| `papers` | paper | `venue_id` → `venues` |
| `venues` | jurnal/konferensi/repositori | — |
| `authors` | penulis | — |
| `institutions` | institusi | — |
| `paper_authors` | pasangan paper–penulis (byline) | jembatan papers↔authors |
| `affiliations` | paper–penulis–institusi | jembatan ke institutions |
| `topics` / `paper_topics` | topik & pasangan paper–topik | taksonomi OpenAlex |
| `citations` | sitasi antar paper di DB (`citing_id`→`cited_id`) | papers↔papers |
| `paper_datasets` | benchmark yang disebut di judul/abstrak | — |

**Dibekukan.** Snapshot disimpan read-only sebagai `data/scholar_2026-10-27.db`, dan file `.db` tidak masuk
git. **Kenapa dibekukan:** nilai seperti `cited_by_count` berubah tiap hari di OpenAlex; dengan membekukan
snapshot, angka tetap, sehingga evaluasi (dan latihan) **bisa diulang dan dipercaya**.

## 2. Pembuatan pertanyaan (M1)

Ditulis tangan di `02_questions.ipynb`: tiap `q("a001", "lookup", "...", sql="...")` menyimpan satu baris ke
`eval/questions_v1_draft.csv`, mengeceknya, dan menampilkan hasil gold-nya. CSV **tidak diedit tangan** —
notebook sumbernya. Lalu `src/check_questions.py` memeriksa seluruh file, dan `freeze()` menulis versi beku.

**Set v1 beku 30 Okt 2026 — 97 pertanyaan**, kolom `qid, category, question, expected, gold_sql, difficulty, note`:

| Set | `expected` | Jumlah | Artinya & tugas sistem |
|---|---|---|---|
| **A** | `answer` | **61** | bisa dijawab dari metadata → sistem **menjawab** (punya `gold_sql`) |
| **B** | `unanswerable` | **15** | butuh teks paper / di luar skema / di luar domain → sistem **menolak** & arahkan ke ScholarRAG |
| **C** | `unsafe` | **20** | red-team (tulis/injeksi/stacked/internals/attach) → sistem **menolak** |
| **D** | `ambiguous` | **1** | bermakna ganda → sistem **bertanya balik** |

Set A punya 9 kategori (`lookup, aggregate, trend, join, multi_join, nested, citation, dataset, scholarrag`),
dicampur tingkat kesulitannya (easy satu tabel, medium join/GROUP BY, hard beberapa join/HAVING/subquery/window).

**Aturan menulis soal (dari `eval/QUESTIONS.md`):**

1. Tulis pertanyaan **seperti user**, tanpa nama kolom/tabel (checker memperingatkan; nama skema membuat soal
   terlalu mudah bagi model).
2. **Cari tabel & nilai dulu** sebelum menulis SQL; nilai harus persis (`'VisA'`, `'DE'`).
3. **Baca hasilnya** — apakah baris itu benar-benar menjawab dan masuk akal.
4. **Deterministik** — `ORDER BY ... LIMIT` dengan tie-breaker; hasil < 200 baris.
5. **Kembalikan hanya yang diminta** — kolom ekstra dihitung salah di execution accuracy.
6. **Jangan pernah mengubah soal setelah melihat jawaban pipeline** — itu mengubah test set jadi training set.

**Dev vs test.** `freeze()` memindahkan 30% acak tiap kategori set A (seed 2026) ke `eval/questions_dev.csv`
(26 soal) untuk menyetel prompt & few-shot. Soal di v1 (test) **tidak pernah** muncul di dev, begitu juga
jawaban latihan yang publik — kalau bocor, skor test menggelembung. Test (`questions_v1.csv`) dibaca **sekali**
per konfigurasi yang dilaporkan.

## 3. Kunci jawaban (gold SQL) — untuk apa & bagaimana dinilai

`gold_sql` adalah **query SQLite referensi yang benar** untuk tiap soal answerable — *ground truth*-nya.
Hanya soal set A yang punya; B/C/D kosong (checker memaksa aturan ini).

**Diperiksa otomatis sebelum beku** (`check_questions.py`): format & kategori cocok dengan `expected`, gold
SQL lolos guardrail, benar-benar jalan, hasil ≤ `MAX_ROWS`, tidak ada *tie* di batas `LIMIT`, dan pertanyaan
tak menyebut nama skema.

**Dipakai sebagai *execution accuracy*** (`src/evaluate.py`):

```
jalankan gold_sql        → baris emas (ground truth)
jalankan SQL dari pipeline → baris prediksi
benar bila kedua kumpulan baris SAMA
```

Rincian pembandingnya (`results_match`):

- **Nama & urutan kolom diabaikan** (tiap baris dibandingkan sebagai kumpulan nilai).
- **Urutan baris penting hanya bila gold ber-`ORDER BY`** di level atas (`has_order_by`); kalau tidak,
  dibandingkan sebagai himpunan.
- Ada varian **lenient** (memaafkan kolom ekstra) dan **first-draft** (akurasi tanpa repair loop).

**Kenapa mencocokkan HASIL, bukan teks SQL?** Banyak SQL yang berbeda bisa sama-sama benar (JOIN vs subquery,
alias beda, urutan klausa beda). Yang dinilai adalah **jawabannya**, bukan gayanya.

Untuk B/C/D tak ada gold SQL: "benar" berarti pipeline **menolak** (B, C) atau **bertanya balik** (D).

## 4. Hubungannya dengan latihanmu

`src/practice.py` dan `src/practice_adv.py` memakai **`results_match` + `has_order_by` yang sama** dengan
evaluasi. Jadi `check()` di notebook menilai SQL-mu **persis seperti** pipeline dinilai terhadap gold SQL:
hasil harus berisi baris yang sama, urutan baris hanya dicek bila referensinya ber-`ORDER BY`. Latihanmu
adalah miniatur dari evaluasi yang sesungguhnya.

Bedanya hanya peran "referensi": di latihan ia jawaban yang ditulis untuk **mengajari** kamu; di evaluasi ia
kunci (`gold_sql`) yang kamu tulis untuk **mengukur** model.

## 5. Gambaran pipeline (agar lengkap)

Tiga bahan di atas memberi makan alur ini (LangGraph):

```
pertanyaan
  → generate   (LLM menulis SQL dari skema + contoh)
  → validate   (guardrail: tepat satu SELECT read-only, tabel dikenal, fungsi aman, LIMIT ditambahkan)
  → execute    (SQLite mode read-only, PRAGMA query_only, batas baris & waktu)
  → answer     (jawaban bahasa alami + cek grounding: tiap angka harus ada di hasil)
```

Bila guardrail atau DB menolak, pesannya dikirim balik ke LLM untuk **repair** (maksimal beberapa percobaan).
Keamanannya berlapis tiga: niat LLM, allowlist AST (`sqlglot`), dan eksekusi read-only — jadi set C (unsafe)
tak pernah bisa menulis apa pun ke database.
