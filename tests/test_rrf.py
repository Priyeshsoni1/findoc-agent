from _findoc.retrieval import rrf


def test_rrf_rewards_agreement():
    fused = dict(rrf([["a", "b", "c"], ["b", "a", "d"]], k=60))
    # a and b appear in both lists, so they outrank single-list items
    assert min(fused["a"], fused["b"]) > max(fused["c"], fused["d"])


def test_rrf_is_rank_based_not_score_based():
    # Only order matters: identical rankings give identical fused output
    assert rrf([["x", "y"]]) == rrf([["x", "y"]])
    top = rrf([["x", "y"], ["y", "x"]])
    assert {top[0][0], top[1][0]} == {"x", "y"}
    assert abs(top[0][1] - top[1][1]) < 1e-12


def test_rrf_single_list_keeps_order():
    assert [c for c, _ in rrf([["p", "q", "r"]])] == ["p", "q", "r"]
