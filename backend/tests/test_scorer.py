"""Tests for the hybrid scoring formula and reranker."""

import math
from datetime import datetime, timezone, timedelta

import pytest

from src.query.scorer import (
    compute_hybrid_score,
    path_similarity,
    recency_decay,
    rerank,
    session_match,
)


class TestRecencyDecay:
    def test_very_recent_scores_near_one(self):
        now = datetime.now(timezone.utc)
        score = recency_decay(now)
        assert score > 0.95

    def test_half_life_at_48h(self):
        two_days_ago = datetime.now(timezone.utc) - timedelta(hours=48)
        score = recency_decay(two_days_ago, half_life_hours=48.0)
        assert abs(score - 0.5) < 0.01

    def test_old_event_scores_low(self):
        two_weeks_ago = datetime.now(timezone.utc) - timedelta(days=14)
        score = recency_decay(two_weeks_ago)
        assert score < 0.1

    def test_score_always_positive(self):
        ancient = datetime(2000, 1, 1, tzinfo=timezone.utc)
        score = recency_decay(ancient)
        assert score > 0

    def test_newer_scores_higher(self):
        recent = datetime.now(timezone.utc) - timedelta(hours=1)
        old = datetime.now(timezone.utc) - timedelta(days=7)
        assert recency_decay(recent) > recency_decay(old)


class TestPathSimilarity:
    def test_exact_match_returns_one(self):
        assert path_similarity("/home/user/project/src/auth.py", "/home/user/project/src/auth.py") == 1.0

    def test_same_directory_returns_0_7(self):
        score = path_similarity(
            "/home/user/project/src/auth.py",
            "/home/user/project/src/user.py",
        )
        assert score == 0.7

    def test_no_path_returns_zero(self):
        assert path_similarity(None, "/some/path") == 0.0
        assert path_similarity("/some/path", None) == 0.0
        assert path_similarity(None, None) == 0.0

    def test_completely_different_paths_return_zero(self):
        score = path_similarity("/home/alice/projectA/main.py", "/home/bob/projectB/other.py")
        assert score == 0.0

    def test_windows_backslashes_normalized(self):
        score = path_similarity(
            r"C:\Users\dev\project\src\auth.py",
            r"C:\Users\dev\project\src\user.py",
        )
        assert score == 0.7


class TestSessionMatch:
    def test_same_session_returns_one(self):
        assert session_match("session-abc", "session-abc") == 1.0

    def test_different_session_returns_zero(self):
        assert session_match("session-abc", "session-xyz") == 0.0

    def test_no_query_session_returns_zero(self):
        assert session_match("session-abc", None) == 0.0


class TestComputeHybridScore:
    def _make_row(self, cosine=0.9, age_hours=1, filepath="/proj/src/auth.py", session="session-abc"):
        created_at = datetime.now(timezone.utc) - timedelta(hours=age_hours)
        return {
            "cosine_score": cosine,
            "created_at": created_at,
            "filepath": filepath,
            "session_id": session,
        }

    def test_perfect_match_scores_high(self):
        row = self._make_row(cosine=1.0, age_hours=0.1)
        score = compute_hybrid_score(
            row,
            query_filepath="/proj/src/auth.py",
            query_session_id="session-abc",
        )
        assert score > 0.9

    def test_weights_sum_to_one(self):
        # With all signals at 1.0: 0.4 + 0.3 + 0.2 + 0.1 = 1.0
        row = self._make_row(cosine=1.0, age_hours=0)
        score = compute_hybrid_score(
            row,
            query_filepath="/proj/src/auth.py",
            query_session_id="session-abc",
        )
        # recency at 0 hours ≈ 1.0, path exact = 1.0, session match = 1.0
        assert score <= 1.01  # allow tiny float rounding

    def test_old_irrelevant_event_scores_low(self):
        row = self._make_row(cosine=0.1, age_hours=720)  # 30 days old
        score = compute_hybrid_score(row)
        assert score < 0.15

    def test_score_is_float(self):
        row = self._make_row()
        score = compute_hybrid_score(row)
        assert isinstance(score, float)


class TestRerank:
    def _make_rows(self, n: int):
        rows = []
        for i in range(n):
            age = i * 2  # progressively older
            rows.append({
                "id": f"chunk-{i}",
                "cosine_score": 1.0 - i * 0.05,
                "created_at": datetime.now(timezone.utc) - timedelta(hours=age),
                "filepath": f"/proj/src/file{i}.py",
                "session_id": "session-abc",
                "event_type": "file_edit",
                "source": "vscode",
                "content": f"Content {i}",
                "project_id": "proj-123",
            })
        return rows

    def test_returns_top_k(self):
        rows = self._make_rows(20)
        result = rerank(rows, top_k=5)
        assert len(result) == 5

    def test_sorted_by_hybrid_score_descending(self):
        rows = self._make_rows(10)
        result = rerank(rows, top_k=10)
        scores = [r["hybrid_score"] for r in result]
        assert scores == sorted(scores, reverse=True)

    def test_empty_input(self):
        assert rerank([]) == []

    def test_top_k_larger_than_input(self):
        rows = self._make_rows(3)
        result = rerank(rows, top_k=100)
        assert len(result) == 3

    def test_hybrid_score_added_to_each_row(self):
        rows = self._make_rows(5)
        result = rerank(rows)
        for row in result:
            assert "hybrid_score" in row
            assert 0.0 <= row["hybrid_score"] <= 1.1
