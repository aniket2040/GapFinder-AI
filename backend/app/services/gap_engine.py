from collections import defaultdict

from sqlalchemy import select

from app.db.models import Topic, TopicMastery
from app.db.session import AsyncSessionLocal


def classify(accuracy: float) -> str:
    if accuracy < 0.50:
        return "weak"
    if accuracy < 0.80:
        return "medium"
    return "strong"


async def latest_mastery(user_id: str) -> dict[str, dict]:
    async with AsyncSessionLocal() as db:
        rows = (await db.scalars(
            select(TopicMastery)
            .where(TopicMastery.user_id == user_id)
            .order_by(TopicMastery.attempt_number.desc(), TopicMastery.created_at.desc())
        )).all()
        seen: set[str] = set()
        result: dict[str, dict] = {}
        for row in rows:
            if row.topic_id in seen:
                continue
            seen.add(row.topic_id)
            topic = await db.get(Topic, row.topic_id)
            result[row.topic_id] = {
                "topic_id": row.topic_id,
                "topic_name": topic.name if topic else "Unknown topic",
                "accuracy": row.accuracy,
                "status": row.status,
                "diagnostic_reason": row.diagnostic_reason,
                "priority_score": row.priority_score,
                "exam_weight": topic.exam_weight if topic else 1.0,
                "attempt_number": row.attempt_number,
            }
    return result


def score_responses(responses: list[dict], topics: dict[str, Topic]) -> list[TopicMastery]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for response in responses:
        grouped[response["topic_id"]].append(response)
    snapshots = []
    for topic_id, items in grouped.items():
        correct = sum(1 for item in items if item["is_correct"])
        accuracy = correct / len(items)
        status = classify(accuracy)
        topic = topics.get(topic_id)
        weight = topic.exam_weight if topic else 1.0
        missed = len(items) - correct
        topic_name = topic.name if topic else "this topic"
        if missed:
            review_sections = []
            for item in items:
                if item["is_correct"]:
                    continue
                section = item.get("section_title") or item.get("question_text") or "the missed concept"
                page_number = item.get("page_number")
                label = f"{section} (p. {page_number})" if page_number else section
                if label not in review_sections:
                    review_sections.append(label)
            focus = "; focus on " + ", ".join(review_sections[:3]) if review_sections else ""
            if len(review_sections) > 3:
                focus += f", and {len(review_sections) - 3} more cited sections"
            reason = f"Missed {missed} of {len(items)} questions on {topic_name}{focus}."
        else:
            reason = f"Answered all {len(items)} questions correctly on {topic_name}."
        snapshots.append({
            "topic_id": topic_id,
            "accuracy": accuracy,
            "status": status,
            "diagnostic_reason": reason,
            "priority_score": (1 - accuracy) * weight,
        })
    return snapshots


def build_revision_days(
    rows: list[dict],
    available_days: int,
    hours_per_day: float,
) -> list[dict]:
    prioritized = sorted(
        rows,
        key=lambda row: (row["status"] != "strong", row["priority_score"]),
        reverse=True,
    )
    if not prioritized:
        return [{"day": day, "hours": hours_per_day, "topics": []} for day in range(1, available_days + 1)]

    total_hours = available_days * hours_per_day
    remaining_by_topic = []
    strong_rows = [row for row in prioritized if row["status"] == "strong"]
    non_strong_rows = [row for row in prioritized if row["status"] != "strong"]
    strong_weights = [max(row["priority_score"], 0.05) for row in strong_rows]
    strong_weight_total = sum(strong_weights)
    strong_cap = min(0.5, hours_per_day * 0.25)
    strong_allocations = []
    for row, weight in zip(strong_rows, strong_weights):
        desired = total_hours * weight / strong_weight_total if strong_weight_total else 0.0
        strong_allocations.append((row, round(min(desired, strong_cap), 2)))

    non_strong_budget = max(0.0, total_hours - sum(hours for _, hours in strong_allocations))
    non_strong_weights = [max(row["priority_score"], 0.0) for row in non_strong_rows]
    non_strong_weight_total = sum(non_strong_weights) or float(len(non_strong_rows))
    for row, weight in zip(non_strong_rows, non_strong_weights):
        desired = non_strong_budget * (weight or 1.0) / non_strong_weight_total
        remaining_by_topic.append((row, round(desired, 2)))
    remaining_by_topic.extend(strong_allocations)

    days = [{"day": day, "hours": hours_per_day, "topics": []} for day in range(1, available_days + 1)]
    for row, topic_hours in remaining_by_topic:
        remaining = topic_hours
        for day in days:
            used = sum(topic["allocated_hours"] for topic in day["topics"])
            capacity = round(hours_per_day - used, 2)
            if capacity <= 0 or remaining <= 0:
                continue
            allocated = round(min(capacity, remaining), 2)
            if allocated == 0:
                continue
            day["topics"].append({**row, "allocated_hours": allocated})
            remaining = round(remaining - allocated, 2)
    return days


def revision_change_summary(
    rows: list[dict],
    previous_mastery: dict[str, TopicMastery],
    previous_plan: dict | None,
    current_plan: dict,
) -> str:
    def hours_by_topic(plan: dict | None) -> dict[str, float]:
        hours: dict[str, float] = defaultdict(float)
        for day in (plan or {}).get("days", []):
            for topic in day.get("topics", []):
                if topic.get("topic_id"):
                    hours[topic["topic_id"]] += topic.get("allocated_hours", 0.0)
        return hours

    previous_hours = hours_by_topic(previous_plan)
    current_hours = hours_by_topic(current_plan)
    changes = []
    for row in rows:
        old = previous_mastery.get(row["topic_id"])
        if old is None:
            continue
        old_hours = previous_hours.get(row["topic_id"], 0.0)
        new_hours = current_hours.get(row["topic_id"], 0.0)
        if old.accuracy == row["accuracy"] and old_hours == new_hours and old.status == row["status"]:
            continue
        changes.append(
            f"{row['topic_name']}: {old.accuracy:.0%} → {row['accuracy']:.0%} "
            f"({old.status} → {row['status']}); planned {old_hours:g}h → {new_hours:g}h"
        )
    return "; ".join(changes) if changes else "Plan priorities were refreshed from the latest topic diagnosis."
