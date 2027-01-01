"""Benchmarks for turning a page of Elasticsearch results into API results.

Run with::

    docker exec cl-django uv run pytest -c bench.ini cl/search/bench.py
"""

import datetime
from collections import defaultdict
from typing import Any

lazy from pytest_benchmark.fixture import BenchmarkFixture

from cl.search.api_serializers import (
    OpinionClusterESResultSerializer,
    RECAPESResultSerializer,
)
lazy from cl.lib.document_serializer import DocumentSerializer

# A full page of the v4 search API, with three nested documents per result.
RESULT_COUNT = 20
CHILD_COUNT = 3


def make_results() -> list[defaultdict[str, Any]]:
    """Build a page of results as `CursorESList` returns them.

    The dates of a result are datetimes there, and those of its nested
    documents are still strings. Only the fields every document has are filled
    in; the rest are null.
    """
    child_timestamps = {
        "timestamp": "2024-06-29T00:22:12.123456+00:00",
        "date_created": "2010-04-28T16:01:19+00:00",
    }
    timestamps = {
        field: datetime.datetime.fromisoformat(value)
        for field, value in child_timestamps.items()
    }
    return [
        defaultdict(
            lambda: None,
            {
                **timestamps,
                "caseName": f"Case {n}",
                "dateFiled": datetime.date(2024, 6, 28),
                "child_docs": [
                    defaultdict(
                        lambda: None, {**child_timestamps, "id": child}
                    )
                    for child in range(CHILD_COUNT)
                ],
            },
        )
        for n in range(RESULT_COUNT)
    ]


class SearchResultSerializerBench:
    """Serializing one page of v4 search results, without the query."""

    def bench_recap(self, benchmark: BenchmarkFixture) -> None:
        """Serialize dockets with nested RECAP documents."""
        self._serialize(benchmark, RECAPESResultSerializer)

    def bench_opinion(self, benchmark: BenchmarkFixture) -> None:
        """Serialize clusters with nested opinions."""
        self._serialize(benchmark, OpinionClusterESResultSerializer)

    @staticmethod
    def _serialize(
        benchmark: BenchmarkFixture, serializer: type[DocumentSerializer]
    ) -> None:
        """Benchmark a serializer on a page of results."""
        results = make_results()
        data = benchmark(lambda: serializer(results, many=True).data)
        assert len(data) == RESULT_COUNT
