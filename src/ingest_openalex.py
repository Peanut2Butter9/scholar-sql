"""M0: build data/scholar.db from OpenAlex.

    .venv/bin/python src/ingest_openalex.py                 # fetch (resumable), then build
    .venv/bin/python src/ingest_openalex.py --max-pages 1   # quick test: first 200 works
    .venv/bin/python src/ingest_openalex.py --build-only    # rebuild the database, no network

Fetch: OpenAlex /works with FILTER, 200 works per page, cursor paging. Each page is appended to
data/raw/works.jsonl and the next cursor saved to data/raw/cursor.json, so a stopped fetch resumes.
Then ScholarRAG's 200 papers that the filter missed are looked up by arXiv DOI.
Paging past the first page needs a free OpenAlex API key (https://openalex.org/settings/api; put it in
.env as OPENALEX_API_KEY). Each request costs about $0.001 of the key's $1 daily budget (Oct 2026).
Build: recreates data/scholar.db from works.jsonl and schema.sql, merging versions of one paper
(merge_duplicates; the list goes to data/merged_papers.csv).
"""
import argparse, json, os, re, time

import pandas as pd
import requests
from dotenv import load_dotenv

import db

API = "https://api.openalex.org/works"
# OpenAlex menaruh paper visual AD di topik T11512 "Anomaly Detection Techniques and Applications"
# (129 dari 189 paper ScholarRAG yang ditemukan) dan T12111 "Industrial Vision Systems and Defect
# Detection" (52), bukan di subfield Computer Vision (1). T11512 juga memuat AD non-visual (time series,
# jaringan), jadi kata kunci visual wajib. Okt 2026: ~7.000 works, mencakup 111/189 paper ScholarRAG;
# sisanya ditambahkan lewat fetch_scholarrag.
FILTER = ('title_and_abstract.search:"anomaly detection" AND (image OR images OR visual OR video OR pixel OR defect),'
          "primary_topic.id:T11512|T12111,publication_year:2018-2026,type:article|conference-paper|preprint|review")
FIELDS = ("id,doi,title,publication_year,publication_date,type,cited_by_count,open_access,primary_location,"
          "locations,authorships,topics,primary_topic,referenced_works,abstract_inverted_index")

RAW = db.DATA / "raw"
WORKS = RAW / "works.jsonl"
CURSOR = RAW / "cursor.json"
MERGES = db.DATA / "merged_papers.csv"     # versi yang digabung, untuk audit
SCHOLARRAG_SELECTED = db.ROOT.parent / "scholar-rag" / "data" / "selected.jsonl"

# nama kanonik -> regex pada judul + abstrak
DATASETS = {
    "MVTec 3D-AD": r"(?i)mvtec[\s-]*3d",
    "MVTec LOCO AD": r"(?i)mvtec[\s-]*loco",
    "MVTec AD": r"(?i)mvtec(?![\s-]*(?:3d|loco))",
    "VisA": r"\bVisA\b",
    "MPDD": r"\bMPDD\b",
    "BTAD": r"\bBTAD\b",
    "Real-IAD": r"(?i)real[\s-]?iad\b",
    "KolektorSDD": r"(?i)kolektor",
    "DAGM": r"\bDAGM\b",
    "Eyecandies": r"(?i)eyecandies",
    "UCSD Ped": r"(?i)\bucsd\b|\bped[12]\b",
    "CUHK Avenue": r"(?i:cuhk[\s-]*avenue)|\bAvenue\b",
    "ShanghaiTech": r"(?i)shanghaitech",
    "UCF-Crime": r"(?i)ucf[\s-]?crime",
    "XD-Violence": r"(?i)xd[\s-]?violence",
    "BraTS": r"(?i)\bbrats\b",
}


def short_id(url):
    return url.rsplit("/", 1)[-1] if url else None


def abstract_text(inv):
    """OpenAlex stores abstracts as {word: [positions]}."""
    if not inv:
        return None
    pos = {i: w for w, idxs in inv.items() for i in idxs}
    return " ".join(pos[i] for i in sorted(pos))


def arxiv_id(work):
    urls = [work.get("doi") or ""] + [l.get("landing_page_url") or "" for l in work.get("locations") or []]
    for u in urls:
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})|10\.48550/arxiv\.(\d{4}\.\d{4,5})", u, flags=re.I)
        if m:
            return m.group(1) or m.group(2)
    return None


def scholarrag_ids():
    if not SCHOLARRAG_SELECTED.exists():
        return set()
    with open(SCHOLARRAG_SELECTED) as f:
        return {re.sub(r"v\d+$", "", json.loads(l)["id"]) for l in f}


def _get(params):
    key = os.getenv("OPENALEX_API_KEY")
    if key:
        params = {**params, "api_key": key}
    for attempt in range(5):
        r = requests.get(API, params=params, timeout=60)
        if r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(5 * (attempt + 1))
    if r.status_code != 200:
        raise RuntimeError(f"OpenAlex HTTP {r.status_code}: {r.text[:300]}")
    return r.json()


def read_works():
    with open(WORKS) as f:
        return [json.loads(l) for l in f]


def fetch(max_pages=None):
    RAW.mkdir(parents=True, exist_ok=True)
    state = json.loads(CURSOR.read_text()) if CURSOR.exists() else {"cursor": "*", "pages": 0}
    with open(WORKS, "a") as f:
        while state["cursor"] and (max_pages is None or state["pages"] < max_pages):
            d = _get({"filter": FILTER, "select": FIELDS, "per-page": 200, "cursor": state["cursor"]})
            for w in d["results"]:
                f.write(json.dumps(w) + "\n")
            f.flush()
            state = {"cursor": d["meta"].get("next_cursor") if d["results"] else None,
                     "pages": state["pages"] + 1, "count": d["meta"]["count"]}
            CURSOR.write_text(json.dumps(state))
            print(f"page {state['pages']}: {len(d['results'])} works ({state['count']} matched)")
            time.sleep(0.2)
    return state["cursor"] is None


def fetch_scholarrag():
    """Add ScholarRAG's papers that FILTER missed, looked up by their arXiv DOI."""
    missing = sorted(scholarrag_ids() - {arxiv_id(w) for w in read_works()})
    found = 0
    with open(WORKS, "a") as f:
        for i in range(0, len(missing), 50):
            dois = "|".join(f"10.48550/arxiv.{a}" for a in missing[i:i + 50])
            for w in _get({"filter": f"doi:{dois}", "select": FIELDS, "per-page": 50})["results"]:
                f.write(json.dumps(w) + "\n")
                found += 1
    print(f"ScholarRAG: {len(missing)} papers not matched by the filter, {found} found by arXiv DOI")


def work_to_rows(w):
    """One OpenAlex work -> rows per table (dicts keep the entity tables free of duplicates)."""
    pid = short_id(w["id"])
    src = (w.get("primary_location") or {}).get("source") or {}
    text = f"{w.get('title') or ''} {abstract_text(w.get('abstract_inverted_index')) or ''}"
    out = {"venues": {}, "authors": {}, "institutions": {}, "topics": {},
           "paper_authors": [], "affiliations": [], "paper_topics": [], "paper_datasets": [],
           "references": [short_id(r) for r in w.get("referenced_works") or []], "arxiv_id": arxiv_id(w)}
    if src.get("id"):
        out["venues"][short_id(src["id"])] = (short_id(src["id"]), src.get("display_name"), src.get("type"),
                                              src.get("issn_l"), src.get("host_organization_name"))
    doi = (w.get("doi") or "").lower().removeprefix("https://doi.org/") or None
    out["paper"] = (pid, w["title"], abstract_text(w.get("abstract_inverted_index")), w["publication_year"],
                    w.get("publication_date"), w["type"], short_id(src.get("id")), doi, out["arxiv_id"],
                    w.get("cited_by_count") or 0, int(bool((w.get("open_access") or {}).get("is_oa"))))
    for pos, a in enumerate(w.get("authorships") or [], start=1):
        aid = short_id((a.get("author") or {}).get("id"))
        if not aid:
            continue
        orcid = (a["author"].get("orcid") or "").removeprefix("https://orcid.org/") or None
        out["authors"][aid] = (aid, a["author"].get("display_name") or "", orcid)
        out["paper_authors"].append((pid, aid, pos, int(bool(a.get("is_corresponding")))))
        for inst in a.get("institutions") or []:
            iid = short_id(inst.get("id"))
            if iid:
                out["institutions"][iid] = (iid, inst.get("display_name") or "", inst.get("country_code"), inst.get("type"))
                out["affiliations"].append((pid, aid, iid))
    primary = short_id((w.get("primary_topic") or {}).get("id"))
    for t in w.get("topics") or []:
        tid = short_id(t["id"])
        out["topics"][tid] = (tid, t["display_name"], (t.get("subfield") or {}).get("display_name"),
                              (t.get("field") or {}).get("display_name"))
        out["paper_topics"].append((pid, tid, t.get("score") or 0.0, int(tid == primary)))
    out["paper_datasets"] = [(pid, name) for name, pattern in DATASETS.items() if re.search(pattern, text)]
    return out


PAPER_COLUMNS = ("paper_id", "title", "abstract", "publication_year", "publication_date", "type", "venue_id",
                 "doi", "arxiv_id", "cited_by_count", "is_open_access")     # urutan tuple r["paper"]
P = {c: i for i, c in enumerate(PAPER_COLUMNS)}


def title_key(title):
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def merge_duplicates(rows):
    """Merge OpenAlex works that are versions of one paper: same normalized title AND at least one shared
    author (a generic title like "Anomaly detection system" alone is not enough).

    Keeps the published version (not a preprint, then the most cited, then the lowest id). It takes the
    abstract and arXiv id from another version when it has none, cited_by_count = the sum over versions,
    open access if any version is, and the union of references and dataset mentions.
    Returns (rows without the merged versions, {merged paper_id: kept paper_id})."""
    groups = {}
    for r in rows:
        groups.setdefault(title_key(r["paper"][P["title"]]), []).append(r)
    alias = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        authors = [{a for _, a, _, _ in m["paper_authors"]} for m in members]
        root = list(range(len(members)))          # union-find: versi yang berbagi penulis jadi satu kelompok
        find = lambda i: i if root[i] == i else find(root[i])
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                if authors[i] & authors[j]:
                    root[find(j)] = find(i)
        clusters = {}
        for i in range(len(members)):
            clusters.setdefault(find(i), []).append(members[i])
        for ms in clusters.values():
            if len(ms) < 2:
                continue
            keep = min(ms, key=lambda m: (m["paper"][P["type"]] == "preprint", -m["paper"][P["cited_by_count"]],
                                          m["paper"][P["paper_id"]]))
            others = [m for m in ms if m is not keep]
            kid = keep["paper"][P["paper_id"]]
            p = list(keep["paper"])
            p[P["abstract"]] = p[P["abstract"]] or next((m["paper"][P["abstract"]] for m in others if m["paper"][P["abstract"]]), None)
            p[P["arxiv_id"]] = p[P["arxiv_id"]] or next((m["arxiv_id"] for m in others if m["arxiv_id"]), None)
            p[P["cited_by_count"]] = sum(m["paper"][P["cited_by_count"]] for m in ms)
            p[P["is_open_access"]] = max(m["paper"][P["is_open_access"]] for m in ms)
            keep["paper"], keep["arxiv_id"] = tuple(p), p[P["arxiv_id"]]
            keep["references"] = list(dict.fromkeys(x for m in ms for x in m["references"]))
            keep["paper_datasets"] = sorted({(kid, d) for m in ms for _, d in m["paper_datasets"]})
            for m in others:
                alias[m["paper"][P["paper_id"]]] = kid
    return [r for r in rows if r["paper"][P["paper_id"]] not in alias], alias


def build(path=db.BUILD_PATH):
    works = {short_id(w["id"]): w for w in read_works()}      # duplikat (resume) -> yang terakhir menang
    rows, alias = merge_duplicates([work_to_rows(w) for w in works.values()])
    pd.DataFrame([(kid, mid, works[mid]["title"]) for mid, kid in alias.items()],
                 columns=["paper_id", "merged_id", "title"]).sort_values("paper_id").to_csv(MERGES, index=False)
    print(f"merged {len(alias):,} duplicate works into {len(set(alias.values())):,} papers (list: {MERGES.name})")
    rag_ids = scholarrag_ids()
    if path.exists():
        path.unlink()
    conn = db.create(path)
    ins = lambda table, data: conn.executemany(
        f"INSERT OR IGNORE INTO {table} VALUES ({','.join('?' * len(data[0]))})", data) if data else None
    for table in ("venues", "authors", "institutions", "topics"):
        ins(table, list({k: v for r in rows for k, v in r[table].items()}.values()))
    ins("papers", [r["paper"] + (int(r["arxiv_id"] in rag_ids),) for r in rows])
    for table in ("paper_authors", "affiliations", "paper_topics", "paper_datasets"):
        ins(table, [x for r in rows for x in r[table]])
    pairs = {(r["paper"][P["paper_id"]], alias.get(c, c)) for r in rows for c in r["references"] if c in works}
    ins("citations", sorted((a, b) for a, b in pairs if a != b))     # sitasi ke versi yang digabung -> versi terbit
    conn.commit()
    counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in db.table_names()}
    conn.close()
    print(f"{path}: " + ", ".join(f"{t} {n:,}" for t, n in counts.items()))
    if rag_ids:
        print(f"ScholarRAG papers in the database: {len({r['arxiv_id'] for r in rows} & rag_ids)} / {len(rag_ids)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pages", type=int, help="stop after this many pages in total (200 works each)")
    ap.add_argument("--build-only", action="store_true")
    args = ap.parse_args()
    load_dotenv(db.ROOT / ".env")
    if not args.build_only:
        if fetch(args.max_pages) and SCHOLARRAG_SELECTED.exists():
            fetch_scholarrag()
    build()
