-- ScholarSQL schema (SQLite), built from OpenAlex by src/ingest_openalex.py.
-- This file is also the schema description the LLM sees (src/db.py: schema_text), so every
-- comment must stay accurate: a wrong comment produces wrong SQL.

-- Journals, conferences and repositories (arXiv) where papers appear.
CREATE TABLE venues (
    venue_id TEXT PRIMARY KEY,           -- OpenAlex source id, e.g. 'S2485537415'
    name TEXT NOT NULL,                  -- e.g. 'IEEE Access', 'arXiv (Cornell University)'
    type TEXT,                           -- 'journal', 'conference', 'repository', 'book series', ...
    issn_l TEXT,                         -- linking ISSN; NULL for most conferences
    publisher TEXT                       -- host organization, e.g. 'Institute of Electrical and Electronics Engineers', 'Springer Nature'; may be NULL
);

-- One row per paper on visual anomaly detection, published 2018 or later. A paper that OpenAlex lists as
-- several works (e.g. an arXiv preprint and its published version) is one row: the published version.
CREATE TABLE papers (
    paper_id TEXT PRIMARY KEY,           -- OpenAlex work id of the published version, e.g. 'W2797697401'
    title TEXT NOT NULL,
    abstract TEXT,                       -- NULL when OpenAlex has no abstract
    publication_year INTEGER NOT NULL,   -- year of the published version (a preprint may be a year earlier)
    publication_date TEXT,               -- ISO date 'YYYY-MM-DD'
    type TEXT NOT NULL,                  -- 'article', 'conference-paper', 'preprint' or 'review'
    venue_id TEXT REFERENCES venues(venue_id),   -- main venue; NULL when unknown
    doi TEXT,                            -- bare DOI in lower case, e.g. '10.1109/tpami.2018.2823766'
    arxiv_id TEXT,                       -- e.g. '1804.07091' (no version suffix); NULL if not on arXiv
    cited_by_count INTEGER NOT NULL,     -- citations from ALL of OpenAlex (summed over the paper's versions), not only from papers in this database
    is_open_access INTEGER NOT NULL,     -- 1 = some version is open access (e.g. on arXiv), 0 = not
    in_scholarrag INTEGER NOT NULL DEFAULT 0     -- 1 = full text indexed by ScholarRAG (189 papers; the other 11 of its 200 are not in OpenAlex)
);

CREATE TABLE authors (
    author_id TEXT PRIMARY KEY,          -- OpenAlex author id, e.g. 'A5000238164'
    name TEXT NOT NULL,                  -- display name, e.g. 'Kyeongbo Kong'
    orcid TEXT                           -- e.g. '0000-0002-1135-7502'; NULL for most authors
);

CREATE TABLE institutions (
    institution_id TEXT PRIMARY KEY,     -- OpenAlex institution id, e.g. 'I201448701'
    name TEXT NOT NULL,                  -- e.g. 'Tsinghua University'
    country_code TEXT,                   -- ISO 3166-1 alpha-2, e.g. 'CN', 'US', 'DE', 'ID'
    type TEXT                            -- 'education', 'company', 'facility', 'government', 'nonprofit', ...
);

-- Who wrote which paper, in byline order.
CREATE TABLE paper_authors (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id),
    author_id TEXT NOT NULL REFERENCES authors(author_id),
    author_position INTEGER NOT NULL,    -- 1 = first author; the last author has the highest position of that paper
    is_corresponding INTEGER NOT NULL,   -- 1 = corresponding author
    PRIMARY KEY (paper_id, author_id)
);

-- Institutions an author listed on a specific paper. An author can list several institutions on
-- one paper, so joining through this table repeats papers: use COUNT(DISTINCT paper_id).
CREATE TABLE affiliations (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id),
    author_id TEXT NOT NULL REFERENCES authors(author_id),
    institution_id TEXT NOT NULL REFERENCES institutions(institution_id),
    PRIMARY KEY (paper_id, author_id, institution_id)
);

-- OpenAlex topic taxonomy (topic < subfield < field).
CREATE TABLE topics (
    topic_id TEXT PRIMARY KEY,           -- e.g. 'T11512'
    name TEXT NOT NULL,                  -- e.g. 'Anomaly Detection Techniques and Applications'
    subfield TEXT,                       -- e.g. 'Computer Vision and Pattern Recognition'
    field TEXT                           -- e.g. 'Computer Science'
);

CREATE TABLE paper_topics (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id),
    topic_id TEXT NOT NULL REFERENCES topics(topic_id),
    score REAL NOT NULL,                 -- OpenAlex topic score, 0-1
    is_primary INTEGER NOT NULL,         -- 1 = the paper's primary topic (exactly one per paper)
    PRIMARY KEY (paper_id, topic_id)
);

-- Citations between papers that are BOTH in this database (citing_id cites cited_id).
-- For citations from all of OpenAlex use papers.cited_by_count instead.
CREATE TABLE citations (
    citing_id TEXT NOT NULL REFERENCES papers(paper_id),
    cited_id TEXT NOT NULL REFERENCES papers(paper_id),
    PRIMARY KEY (citing_id, cited_id)
);

-- Benchmark datasets NAMED in a paper's title or abstract (keyword match). Named is not always used:
-- a paper may only mention a benchmark, and one used but not named in the abstract is missing.
CREATE TABLE paper_datasets (
    paper_id TEXT NOT NULL REFERENCES papers(paper_id),
    dataset TEXT NOT NULL,               -- canonical name, e.g. 'MVTec AD', 'VisA', 'UCSD Ped' (Ped1 and Ped2 together)
    PRIMARY KEY (paper_id, dataset)
);

CREATE INDEX idx_papers_year ON papers(publication_year);
CREATE INDEX idx_papers_venue ON papers(venue_id);
CREATE INDEX idx_pa_author ON paper_authors(author_id);
CREATE INDEX idx_aff_inst ON affiliations(institution_id);
CREATE INDEX idx_pt_topic ON paper_topics(topic_id);
CREATE INDEX idx_cit_cited ON citations(cited_id);
CREATE INDEX idx_pd_dataset ON paper_datasets(dataset);
