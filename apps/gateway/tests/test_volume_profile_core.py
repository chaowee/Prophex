from __future__ import annotations

import pytest

from prophex_gateway.services.market.volume_profile_core import (
    VolumeProfileBar,
    buckets_by_count,
    buckets_by_width,
    expand_value_area,
    poc_index,
)


def test_width_and_count_presets_keep_their_distinct_bucketing_contracts() -> None:
    bars = [
        VolumeProfileBar(low=10.0, high=11.0, volume=2.0),
        VolumeProfileBar(low=11.0, high=12.0, volume=8.0),
    ]

    width_buckets = buckets_by_width(bars, reference_range=4.0)
    assert width_buckets is not None
    assert width_buckets.base == 10.0
    assert width_buckets.width == pytest.approx(0.8)
    assert sum(width_buckets.volumes) == pytest.approx(10.0)

    fixed_buckets = buckets_by_count(
        [VolumeProfileBar(low=10.0, high=12.0, volume=5.0, close=11.0, quote_volume=55.0)],
        bucket_count=12,
        include_quote_volume=True,
    )
    assert fixed_buckets is not None
    assert len(fixed_buckets.volumes) == 12
    assert fixed_buckets.quote_volumes is not None
    assert sum(fixed_buckets.volumes) == pytest.approx(5.0)
    assert sum(fixed_buckets.quote_volumes) == pytest.approx(55.0)


def test_value_area_tie_direction_is_a_parameter_not_a_second_algorithm() -> None:
    volumes = [2.0, 5.0, 2.0]
    assert poc_index(volumes) == 1

    lower_low, lower_high, _ = expand_value_area(volumes, 1, share=0.75, tie="lower")
    upper_low, upper_high, _ = expand_value_area(volumes, 1, share=0.75, tie="upper")

    assert (lower_low, lower_high) == (0, 1)
    assert (upper_low, upper_high) == (1, 2)
