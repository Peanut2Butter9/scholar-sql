"""Answer number-check (M4, src/grounding.py): every number in the answer must be backed by the result."""
import grounding


def test_numbers_set_is_exactly_the_standalone_ones():
    raws = {raw for raw, _, _ in grounding.numbers(
        "1,234 papers, mean 3.14, a 45% share; ResNet50, COVID19 and bge384 are names")}
    assert raws == {"1,234", "3.14", "45%"}               # angka yang menempel huruf tidak dihitung


def test_numbers_values_and_precision():
    vals = {raw: (val, dec) for raw, val, dec in grounding.numbers("1,234 and 3.14 and 45%")}
    assert vals["1,234"] == (1234.0, 0)
    assert vals["3.14"] == (3.14, 2)
    assert vals["45%"] == (45.0, 0)


def test_supported_by_cell_and_rowcount():
    rows = [["PatchCore", 1500], ["PaDiM", 1200]]
    g = grounding.check("The 2 methods have 1,500 and 1,200 citations.", rows)
    assert g["grounded"] and g["unsupported"] == [] and g["answer_numbers"] == 3


def test_decimal_rounding_tolerance():
    rows = [["avg", 3.14159]]
    assert grounding.check("The average is 3.14.", rows)["grounded"]       # dibulatkan ke presisi jawaban
    assert grounding.check("The average is 3.1.", rows)["grounded"]
    assert not grounding.check("The average is 3.99.", rows)["grounded"]


def test_question_numbers_are_not_flagged():
    rows = [["A paper title"]]                             # tak ada angka di hasil; 1 baris
    g = grounding.check("In 2025 there was 1 paper.", rows, question="How many papers in 2025?")
    assert g["grounded"]                                   # 2025 dari pertanyaan, 1 = jumlah baris


def test_unsupported_number_is_flagged():
    rows = [["PatchCore", 1500]]
    g = grounding.check("PatchCore has 9999 citations.", rows)
    assert not g["grounded"] and g["unsupported"] == ["9999"]


def test_empty_result_answer_is_grounded():
    g = grounding.check("The database has no matching records.", rows=[])
    assert g["grounded"] and g["answer_numbers"] == 0


def test_number_inside_a_string_cell_counts():
    rows = [["arXiv:2106.08265"]]
    assert grounding.check("See arXiv 2106.08265.", rows)["grounded"]


def test_bool_cell_is_not_counted_as_one():
    rows = [["a", True], ["b", False]]                     # jumlah baris = 2
    assert not grounding.check("There is 1 flagged paper.", rows)["grounded"]   # True bukan angka 1
    assert grounding.check("There are 2 papers.", rows)["grounded"]


def test_hyphenated_identifier_is_a_known_false_positive():
    # Keterbatasan yang didokumentasikan di modul: angka setelah tanda hubung tetap terbaca.
    g = grounding.check("The backbone is ResNet-50.", rows=[["backbone name"]])
    assert g["unsupported"] == ["50"]
