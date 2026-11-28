"""Feature flag reads and experiment assignment.

Assignment rules (see PRD FR-9, NFR-3 and docs/06):
- Eligible: serviceable city AND signup completed AND (flag audience is 'all' OR user is internal).
- Enrollment: a stable hash puts each user in a bucket 0-99. Users with bucket < enrollment_percent
  are enrolled. This allows a 5% beta and then 100%.
- Variant: a second, independent stable hash. Bucket < treatment_percent -> treatment.
- The first assignment is stored in experiment_assignments and is always reused, even if the
  percentages change later. A user never switches groups.
- When the flag is switched off (kill switch), everyone gets the control experience, but stored
  assignments are kept so the analysis stays intent-to-treat.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.backend.db import cursor

FLAG_KEY = "smart_recommendations"


def stable_bucket(user_id: int, experiment_id: str, salt: str) -> int:
    """Return a bucket 0-99 that never changes for the same inputs."""
    digest = hashlib.sha256(f"{experiment_id}:{salt}:{user_id}".encode()).hexdigest()
    return int(digest[:12], 16) % 100


def choose_variant(user_id: int, experiment_id: str, treatment_percent: int) -> str:
    return "treatment" if stable_bucket(user_id, experiment_id, "variant") < treatment_percent else "control"


def is_enrolled(user_id: int, experiment_id: str, enrollment_percent: int) -> bool:
    return stable_bucket(user_id, experiment_id, "enroll") < enrollment_percent


@dataclass
class Flag:
    flag_key: str
    is_enabled: bool
    audience: str
    enrollment_percent: int
    treatment_percent: int
    experiment_id: str
    updated_at: object = None
    updated_by: str = "system"


def get_flag(flag_key: str = FLAG_KEY) -> Flag:
    with cursor() as cur:
        cur.execute("""SELECT flag_key, is_enabled, audience, enrollment_percent, treatment_percent,
                              experiment_id, updated_at, updated_by
                       FROM feature_flags WHERE flag_key = %s""", (flag_key,))
        row = cur.fetchone()
    if row is None:
        return Flag(flag_key, False, "internal", 0, 50, "smart_recs_v1")
    return Flag(**row)


def update_flag(changes: dict, updated_by: str, flag_key: str = FLAG_KEY) -> Flag:
    allowed = {"is_enabled", "audience", "enrollment_percent", "treatment_percent"}
    changes = {k: v for k, v in changes.items() if k in allowed and v is not None}
    if changes:
        sets = ", ".join(f"{k} = %({k})s" for k in changes)
        with cursor(commit=True) as cur:
            cur.execute(f"""UPDATE feature_flags SET {sets}, updated_at = NOW(), updated_by = %(by)s
                            WHERE flag_key = %(key)s""", {**changes, "by": updated_by, "key": flag_key})
    return get_flag(flag_key)


def get_or_create_assignment(user: dict, flag: Flag) -> tuple[str | None, str]:
    """Return (variant or None, reason). Creates the assignment the first time only."""
    with cursor() as cur:
        cur.execute("""SELECT variant FROM experiment_assignments
                       WHERE experiment_id = %s AND user_id = %s""", (flag.experiment_id, user["user_id"]))
        row = cur.fetchone()
    if row:
        return row["variant"], "existing_assignment"

    if not flag.is_enabled:
        return None, "flag_disabled"
    if not user["is_serviceable"]:
        return None, "not_serviceable"
    if user["signup_completed_at"] is None:
        return None, "signup_incomplete"
    if flag.audience == "internal" and not user.get("is_internal"):
        return None, "not_in_audience"
    if not is_enrolled(user["user_id"], flag.experiment_id, flag.enrollment_percent):
        return None, "not_enrolled"

    variant = choose_variant(user["user_id"], flag.experiment_id, flag.treatment_percent)
    reason = "internal_user" if user.get("is_internal") else "serviceable_signed_up_user"
    with cursor(commit=True) as cur:
        cur.execute("""INSERT INTO experiment_assignments
                         (experiment_id, user_id, variant, assigned_at, eligibility_reason)
                       VALUES (%s, %s, %s, NOW(), %s)
                       ON CONFLICT (experiment_id, user_id) DO NOTHING""",
                    (flag.experiment_id, user["user_id"], variant, reason))
        cur.execute("""SELECT variant FROM experiment_assignments
                       WHERE experiment_id = %s AND user_id = %s""", (flag.experiment_id, user["user_id"]))
        stored = cur.fetchone()["variant"]
    return stored, "new_assignment"


def experience_for(variant: str | None, flag: Flag) -> str:
    """What the user actually sees. The kill switch overrides the stored variant."""
    if variant == "treatment" and flag.is_enabled:
        return "treatment"
    return "control"
