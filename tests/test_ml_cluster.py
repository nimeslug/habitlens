import datetime as dt

import numpy as np
import pytest

from habitlens.demo import load_demo
from habitlens.ml.cluster import cluster_days, day_features, structure
from habitlens.ml.dataset import DayMatrix, load_days
from habitlens.ml.predict import load_sleep
from tests.test_views import EXAMPLE

NAN = np.nan
START = dt.date(2026, 1, 5)  # pazartesi


def matrix(values: np.ndarray, habits: list[str]) -> DayMatrix:
    dates = [START + dt.timedelta(days=i) for i in range(len(values))]
    return DayMatrix(dates, habits, {h: h.title() for h in habits}, values.astype(float))


def two_day_types(days: int = 120, noise: float = 0.05, seed: int = 0) -> DayMatrix:
    """Hafta içi: work + read; hafta sonu: walk + cook. Az miktarda gürültü."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(days):
        weekend = (START + dt.timedelta(days=i)).weekday() >= 5
        row = np.array([0, 0, 1, 1] if weekend else [1, 1, 0, 0], dtype=float)
        flip = rng.random(4) < noise
        rows.append(np.where(flip, 1 - row, row))
    return matrix(np.array(rows), ["work", "read", "walk", "cook"])


def test_clear_day_types_are_found_and_stable():
    result = cluster_days(two_day_types(), {})

    assert result.k == 2
    assert result.structure == "strong"
    assert result.stability > 0.9  # her başlangıç aynı gruplamayı buluyor
    assert sum(t.days for t in result.types) == 120
    weekend = next(t for t in result.types if sum(t.weekdays[5:]) > sum(t.weekdays[:5]))
    weekday = next(t for t in result.types if t is not weekend)
    assert sum(weekend.weekdays[5:]) >= 32  # 34 hafta sonu gününün neredeyse hepsi
    assert sum(weekday.weekdays[:5]) >= 84  # 86 hafta içi gününün neredeyse hepsi
    assert next(tr for tr in weekend.traits if tr.key == "walk").value > 0.9
    assert {tr.key for tr in weekend.traits[:4]} == {"work", "read", "walk", "cook"}


def test_random_days_have_no_structure():
    # k-means her veride grup bulur; yazı-tura günlerde bile. Ölçüler bunu yakalamalı.
    rng = np.random.default_rng(1)
    values = (rng.random((150, 6)) < 0.5).astype(float)
    result = cluster_days(matrix(values, [f"h{i}" for i in range(6)]), {})
    assert result.structure == "none"
    assert result.stability < 0.8


def test_tiny_groups_do_not_win_even_with_a_higher_silhouette():
    result = cluster_days(two_day_types(), {})
    assert result.silhouettes[6] > result.silhouettes[2]  # 6 grup "daha iyi" görünüyor
    assert 6 not in result.allowed  # ama birkaç günlük gruplar içeriyor
    assert min(t.days for t in result.types) >= 6  # %5 x 120


def test_habits_tracked_only_a_few_months_are_left_out():
    values = two_day_types().values
    short_lived = np.full((120, 1), NAN)
    short_lived[:20] = 1  # sadece ilk 20 gün takip edilmiş
    days = matrix(np.hstack([values, short_lived]), ["work", "read", "walk", "cook", "old"])

    features = day_features(days, {})
    assert "old" not in features.keys
    assert features.keys[-3:] == ["overall", "short_sleep", "long_sleep"]
    assert not np.isnan(features.values).any()


def test_types_are_numbered_from_the_busiest_and_labels_match():
    result = cluster_days(two_day_types(), {})
    tempo = [next(tr.value for tr in t.traits if tr.key == "overall") for t in result.types]
    assert tempo == sorted(tempo, reverse=True)
    for t in result.types:
        assert sum(1 for label in result.labels.values() if label == t.id) == t.days


def test_too_few_days():
    assert cluster_days(two_day_types(days=20), {}) is None


def test_structure_levels():
    assert structure(0.6) == "strong"
    assert structure(0.3) == "weak"
    assert structure(0.1) == "none"


@pytest.mark.integration
def test_demo_days_can_be_clustered(session):
    load_demo(session, EXAMPLE)
    session.flush()
    connection = session.connection()

    result = cluster_days(load_days(connection), load_sleep(connection))

    assert result is not None
    assert len(result.labels) == 86
    assert sum(t.days for t in result.types) == 86
