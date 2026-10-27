"""Mapping one OpenAlex work to table rows (offline; the shape follows the real API, Oct 2026)."""
import copy, json, sqlite3

import ingest_openalex as ingest

WORK = {
    "id": "https://openalex.org/W1",
    "doi": "https://doi.org/10.1109/CVPR52688.2022.01392",
    "title": "Towards Total Recall in Industrial Anomaly Detection",
    "publication_year": 2022, "publication_date": "2022-06-01", "type": "conference-paper",
    "cited_by_count": 1500, "open_access": {"is_oa": True},
    "primary_location": {"source": {"id": "https://openalex.org/S1", "display_name": "CVPR", "type": "conference",
                                    "issn_l": None, "host_organization_name": "IEEE"}},
    "locations": [{"landing_page_url": "https://doi.org/10.1109/cvpr52688.2022.01392"},
                  {"landing_page_url": "http://arxiv.org/abs/2106.08265"}],
    "authorships": [
        {"author": {"id": "https://openalex.org/A1", "display_name": "Karsten Roth",
                    "orcid": "https://orcid.org/0000-0002-0000-0001"}, "is_corresponding": True,
         "institutions": [{"id": "https://openalex.org/I1", "display_name": "University of Tübingen",
                           "country_code": "DE", "type": "education"},
                          {"id": "https://openalex.org/I2", "display_name": "Amazon", "country_code": "US",
                           "type": "company"}]},
        {"author": {"id": None, "display_name": "Unknown"}, "institutions": []},
        {"author": {"id": "https://openalex.org/A2", "display_name": "Latha Pemula"}, "institutions": []},
    ],
    "primary_topic": {"id": "https://openalex.org/T1"},
    "topics": [{"id": "https://openalex.org/T1", "display_name": "Industrial Vision Systems", "score": 0.99,
                "subfield": {"display_name": "Computer Vision and Pattern Recognition"},
                "field": {"display_name": "Computer Science"}},
               {"id": "https://openalex.org/T2", "display_name": "Anomaly Detection Techniques", "score": 0.6,
                "subfield": {"display_name": "Artificial Intelligence"}, "field": {"display_name": "Computer Science"}}],
    "referenced_works": ["https://openalex.org/W2", "https://openalex.org/W99"],
    "abstract_inverted_index": {"PatchCore": [0], "reaches": [1], "99.6%": [2], "on": [3], "MVTec": [4], "AD": [5],
                                "and": [6], "MVTec-3D.": [7]},
}


def test_work_to_rows():
    r = ingest.work_to_rows(WORK)
    assert r["paper"] == ("W1", WORK["title"], "PatchCore reaches 99.6% on MVTec AD and MVTec-3D.", 2022, "2022-06-01",
                          "conference-paper", "S1", "10.1109/cvpr52688.2022.01392", "2106.08265", 1500, 1)
    assert r["paper_authors"] == [("W1", "A1", 1, 1), ("W1", "A2", 3, 0)]   # posisi tetap urutan byline
    assert r["authors"]["A1"] == ("A1", "Karsten Roth", "0000-0002-0000-0001")
    assert r["affiliations"] == [("W1", "A1", "I1"), ("W1", "A1", "I2")]
    assert r["paper_topics"] == [("W1", "T1", 0.99, 1), ("W1", "T2", 0.6, 0)]
    assert r["references"] == ["W2", "W99"]
    assert r["paper_datasets"] == [("W1", "MVTec 3D-AD"), ("W1", "MVTec AD")]


def test_dataset_patterns():
    found = lambda text: [d for d, p in ingest.DATASETS.items() if ingest.re.search(p, text)]
    assert found("Results on MVTec 3D-AD only.") == ["MVTec 3D-AD"]
    assert found("We test on MVTec-AD, VisA and the MVTec LOCO AD benchmark.") == ["MVTec LOCO AD", "MVTec AD", "VisA"]
    assert found("visa applications and an avenue for research") == []
    assert found("UCSD Ped2, CUHK Avenue and ShanghaiTech") == ["UCSD Ped", "CUHK Avenue", "ShanghaiTech"]


def test_arxiv_id():
    assert ingest.arxiv_id({"doi": "https://doi.org/10.48550/arxiv.2307.11085", "locations": []}) == "2307.11085"
    assert ingest.arxiv_id({"doi": None, "locations": [{"landing_page_url": "https://arxiv.org/pdf/1912.11850v2.pdf"}]}) == "1912.11850"
    assert ingest.arxiv_id({"doi": "https://doi.org/10.1016/x", "locations": []}) is None


def version(**changes):
    w = copy.deepcopy(WORK)
    w.update(changes)
    return w


AUTHOR = lambda aid, name: {"author": {"id": f"https://openalex.org/{aid}", "display_name": name}, "institutions": []}
PUBLISHED = version(open_access={"is_oa": False}, abstract_inverted_index=None, referenced_works=[],
                    locations=[{"landing_page_url": "https://doi.org/10.1109/cvpr52688.2022.01392"}])
PREPRINT = version(id="https://openalex.org/W5", doi="https://doi.org/10.48550/arxiv.2106.08265", type="preprint",
                   title="Towards total recall in industrial anomaly detection.", publication_year=2021,
                   cited_by_count=300, authorships=[AUTHOR("A1", "Karsten Roth"), AUTHOR("A3", "Peter Gehler")],
                   referenced_works=["https://openalex.org/W1", "https://openalex.org/W2"])
SAME_TITLE = version(id="https://openalex.org/W6", authorships=[AUTHOR("A9", "Someone Else")], cited_by_count=3)
CITER = version(id="https://openalex.org/W7", title="A later paper", authorships=[AUTHOR("A9", "Someone Else")],
                referenced_works=["https://openalex.org/W5"])


def test_merge_keeps_published_version():
    rows, alias = ingest.merge_duplicates([ingest.work_to_rows(w) for w in (PREPRINT, PUBLISHED, SAME_TITLE, CITER)])
    assert alias == {"W5": "W1"}                                   # W6: judul sama, tanpa penulis bersama
    kept = {r["paper"][0]: dict(zip(ingest.PAPER_COLUMNS, r["paper"])) for r in rows}
    assert set(kept) == {"W1", "W6", "W7"}
    w1 = kept["W1"]
    assert (w1["type"], w1["publication_year"], w1["arxiv_id"]) == ("conference-paper", 2022, "2106.08265")
    assert w1["abstract"].startswith("PatchCore") and w1["is_open_access"] == 1
    assert w1["cited_by_count"] == 1800                            # jumlah sitasi semua versi


def test_build_remaps_citations(tmp_path, monkeypatch):
    works = tmp_path / "works.jsonl"
    works.write_text("\n".join(json.dumps(w) for w in (PREPRINT, PUBLISHED, SAME_TITLE, CITER)) + "\n")
    for name, value in [("WORKS", works), ("MERGES", tmp_path / "merged.csv"), ("SCHOLARRAG_SELECTED", tmp_path / "none")]:
        monkeypatch.setattr(ingest, name, value)
    path = tmp_path / "scholar.db"
    ingest.build(path)
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT paper_id FROM papers ORDER BY 1").fetchall() == [("W1",), ("W6",), ("W7",)]
        # W7 mengutip preprint W5 -> menjadi W1; W5 -> W1 (diri sendiri setelah digabung) hilang
        assert c.execute("SELECT * FROM citations").fetchall() == [("W7", "W1")]
        assert c.execute("SELECT COUNT(*) FROM authors WHERE author_id = 'A3'").fetchone()[0] == 0
    assert (tmp_path / "merged.csv").read_text().splitlines()[1].startswith("W1,W5,")
