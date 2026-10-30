"""Few-shot example selection (M3). Uses the real dev set and embedding cache, no API calls."""
import fewshot


def test_static_is_the_pool():
    pairs = fewshot.static()
    assert len(pairs) == len(fewshot.POOL_QIDS)
    assert all(isinstance(q, str) and sql.upper().startswith(("SELECT", "WITH")) for q, sql in pairs)


def test_format_empty_is_blank():
    assert fewshot.format([]) == ""
    assert fewshot.format([("Q?", "SELECT 1")]).startswith(fewshot.INTRO)


def test_dynamic_excludes_the_query_and_returns_k():
    dev = fewshot._dev()
    question = dev.loc["a020", "question"]            # an a0xx eval question, in the embedding cache
    pairs = fewshot.dynamic(question, k=3)
    assert len(pairs) == 3
    assert all(q != question for q, _ in pairs)
    assert all((dev.question == q).any() for q, _ in pairs)   # every example comes from dev


def test_dynamic_picks_the_dedup_example_for_a_country_fanout_question():
    dev = fewshot._dev()
    top = fewshot.dynamic(dev.loc["a020", "question"], k=1)[0][1]
    assert "COUNT(DISTINCT" in top          # a020 needs dedup over the affiliation fan-out; d004 teaches it
