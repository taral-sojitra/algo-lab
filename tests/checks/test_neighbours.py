from lab.checks.neighbours import neighbour_params


def test_trend_filter_neighbours():
    variants, skipped = neighbour_params("trend_filter", {"sma_days": 200}, 0.2)
    assert variants == [("sma_days 160", {"sma_days": 160}), ("sma_days 240", {"sma_days": 240})] and skipped == []


def test_breakout_neighbours_move_one_setting_at_a_time():
    base = {"entry_days": 55, "exit_days": 20, "atr_days": 20, "atr_mult": 2.0}
    variants, _ = neighbour_params("breakout", base, 0.2)
    assert len(variants) == 8
    assert ("atr_mult 1.6", {**base, "atr_mult": 1.6}) in variants and ("entry_days 66", {**base, "entry_days": 66}) in variants


def test_rounding_back_to_the_original_moves_by_one_and_invalid_is_skipped():
    variants, skipped = neighbour_params("trend_filter", {"sma_days": 2}, 0.2)
    assert [v[1]["sma_days"] for v in variants] == [1, 3]
    variants, skipped = neighbour_params("trend_filter", {"sma_days": 1}, 0.2)
    assert [v[1]["sma_days"] for v in variants] == [2] and skipped == ["sma_days 0 (invalid)"]
