"""Assignment must be stable, balanced and independent between enrollment and variant."""
from app.backend.experiments import choose_variant, is_enrolled, stable_bucket


def test_bucket_is_deterministic():
    assert stable_bucket(123, "smart_recs_v1", "variant") == stable_bucket(123, "smart_recs_v1", "variant")


def test_split_is_close_to_50_50():
    treated = sum(choose_variant(u, "smart_recs_v1", 50) == "treatment" for u in range(1, 10001))
    assert 4800 <= treated <= 5200


def test_enrollment_percent_is_respected():
    enrolled = sum(is_enrolled(u, "smart_recs_v1", 5) for u in range(1, 20001))
    assert 800 <= enrolled <= 1200   # about 5%


def test_variant_is_independent_of_enrollment():
    enrolled = [u for u in range(1, 40001) if is_enrolled(u, "smart_recs_v1", 10)]
    treated = sum(choose_variant(u, "smart_recs_v1", 50) == "treatment" for u in enrolled)
    assert abs(treated / len(enrolled) - 0.5) < 0.04


def test_different_experiments_get_different_splits():
    same = sum(choose_variant(u, "exp_a", 50) == choose_variant(u, "exp_b", 50) for u in range(1, 5001))
    assert 2300 <= same <= 2700   # about half agree, so the splits are not copies
