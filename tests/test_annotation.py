from uslegalqa.annotation import compare, divergence, kappa


def test_kappa_perfect_and_chance():
    assert kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"], ordinal=False)["kappa"] == 1.0
    assert kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"], ordinal=False)["kappa"] == 0.0


def test_weighted_kappa_penalises_distant_disagreement_more():
    near = kappa(["2", "1", "0", "2"], ["1", "1", "0", "2"], ordinal=True)["kappa"]
    far = kappa(["2", "1", "0", "2"], ["0", "1", "0", "2"], ordinal=True)["kappa"]
    assert near > far


def test_compare_skips_blank_and_lists_disagreements():
    a = [{"id": "1", "c": "x"}, {"id": "2", "c": "y"}, {"id": "3", "c": ""}]
    b = [{"id": "1", "c": "x"}, {"id": "2", "c": "x"}, {"id": "3", "c": "x"}]
    r = compare({"A": a, "B": b}, "id", ["c"], ordinal=False)["A vs B: c"]
    assert r["n"] == 2 and r["disagreements"] == ["2"]


def test_divergence_shows_skipped_source_text():
    window = "The Court held that the statute applies. See Smith v. Jones, 1 U. S. 1. It reversed the judgment below."
    span = "The Court held that the statute applies. It reversed the judgment below."
    assert "Smith v. Jones" in divergence(span, window)
