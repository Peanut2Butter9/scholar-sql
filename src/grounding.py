"""Check that the answer's numbers come from the result (M4).

A deterministic, measure-only check: every number the answer states should appear in the result
table, be the row count, or be echoed from the question. A number that matches none of these is
"unsupported" — a sign the model added a figure the data does not back. The check reports; it does
not rewrite the answer (repair is a later experiment, as the prompt-v0 check is in ScholarRAG).

Known limits (see the tests): numbers written as words ("five"), numbers inside identifiers
("ResNet-50"), and a percentage of a stored fraction (45% vs 0.45) are not resolved.
"""
import re

# Angka berdiri sendiri: ribuan boleh pakai koma, desimal opsional, persen opsional. Lookbehind/lookahead
# memastikan angka tidak menempel pada huruf/angka lain, supaya "ResNet50" atau "v3.2" tidak terbaca.
NUMBER = re.compile(r"(?<![A-Za-z0-9.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?(?![A-Za-z0-9])")


def numbers(text):
    """Every standalone number in text as (raw, value, decimals); decimals = digits shown after the point."""
    out = []
    for m in NUMBER.finditer(text or ""):
        raw = m.group()
        tok = raw.rstrip("%").replace(",", "")
        out.append((raw, float(tok), len(tok.split(".")[1]) if "." in tok else 0))
    return out


def table_numbers(rows):
    """Every number in the result: numeric cells, and numbers inside string cells."""
    cands = set()
    for row in rows:
        for v in row:
            if isinstance(v, bool):               # bool subclass int di Python; bukan angka jawaban
                continue
            if isinstance(v, (int, float)):
                cands.add(float(v))
            elif isinstance(v, str):
                for _, val, _ in numbers(v):
                    cands.add(val)
    return cands


def check(answer, rows, question=""):
    """Report whether every number in `answer` is backed by the result, the row count, or the question.

    Returns {grounded, unsupported, answer_numbers}. A number is supported when some candidate equals it
    once both are rounded to the precision the answer shows (so "3.14" matches a stored 3.14159)."""
    cands = table_numbers(rows)
    cands.add(float(len(rows)))                        # "the 5 journals ..." = jumlah baris hasil
    cands |= {val for _, val, _ in numbers(question)}  # angka yang diulang dari pertanyaan bukan halusinasi
    ans = numbers(answer)
    unsupported = [raw for raw, val, dec in ans
                   if not any(round(val, dec) == round(c, dec) for c in cands)]
    return {"grounded": not unsupported, "unsupported": unsupported, "answer_numbers": len(ans)}
