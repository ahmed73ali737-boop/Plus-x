from postgres_mixed_load import evaluate, summarize


def test_percentiles_use_nearest_rank_including_slow_samples():
    assert summarize(list(range(1, 101))) == {'count': 100, 'p95_ms': 95, 'p99_ms': 99}
    assert summarize([]) == {'count': 0, 'p95_ms': None, 'p99_ms': None}


def test_production_thresholds_require_explicit_input():
    observed = {'count': 10, 'p95_ms': 12, 'p99_ms': 15}
    assert evaluate(observed, 0.1, {}) == {}
    assert evaluate(observed, 0.1, {'p95_ms': 13, 'p99_ms': 14, 'error_rate': 0}) == {
        'p95_ms': True, 'p99_ms': False, 'error_rate': False}
