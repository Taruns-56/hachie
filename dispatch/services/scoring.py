
from datetime import timedelta

from django.utils import timezone

from dispatch.models import SOSRequest


# Priority weights: total = 1.0 (100%)
PRIORITY_WEIGHTS = {
    "urgency": 0.30,
    "vulnerability": 0.20,
    "headcount": 0.15,
    "severity": 0.15,
    "wait_time": 0.10,
    "confidence": 0.10,
}

# Normalized urgency values
URGENCY_VALUES = {
    "LOW": 0.25,
    "MEDIUM": 0.50,
    "HIGH": 0.75,
    "CRITICAL": 1.00,
}

# Normalized flood severity values
SEVERITY_VALUES = {
    "LOW": 0.25,
    "MODERATE": 0.50,
    "HIGH": 0.75,
    "EXTREME": 1.00,
}

# Configuration
HEADCOUNT_SATURATION = 10
WAIT_TIME_SATURATION_HOURS = 6


def clamp(value, minimum=0.0, maximum=1.0):
    """Keep a numeric value inside a defined range."""
    return max(minimum, min(value, maximum))


def calculate_vulnerability_score(request):
    """
    Calculate the proportion of vulnerable people
    among all stranded people.

    Children, elderly people, and disabled people
    contribute to vulnerability.
    """

    stranded = max(request.stranded_count or 0, 1)

    vulnerable = (
        (request.children_count or 0)
        + (request.elderly_count or 0)
        + (request.disabled_count or 0)
    )

    return clamp(vulnerable / stranded)


def calculate_headcount_score(request):
    """
    Normalize stranded headcount.

    Ten or more stranded people receive the maximum score.
    """

    count = max(request.stranded_count or 0, 0)

    return clamp(count / HEADCOUNT_SATURATION)


def calculate_wait_time_score(request, now):
    """
    Calculate urgency based on how long the report
    has been waiting.

    Six or more hours receives the maximum score.
    """

    if not request.reported_at:
        return 0.0

    waiting_hours = max(
        (now - request.reported_at).total_seconds() / 3600,
        0,
    )

    return clamp(
        waiting_hours / WAIT_TIME_SATURATION_HOURS
    )


def calculate_priority_score(request, now=None, save=True):
    """
    Calculate an explainable SOS priority score.

    Returns:
        {
            "score": float,
            "breakdown": dict
        }

    The final score is between 0 and 100.
    """

    now = now or timezone.now()

    urgency = urgency = 1.0 if request.medical_urgency else 0.0

    vulnerability = calculate_vulnerability_score(request)

    headcount = calculate_headcount_score(request)

    severity = SEVERITY_VALUES.get(
        str(request.flood_severity).upper(), 0.0
    )

    wait_time = calculate_wait_time_score(request, now)

    confidence = clamp(
        float(request.confidence_score or 0.0)
    )

    factors = {
        "urgency": urgency,
        "vulnerability": vulnerability,
        "headcount": headcount,
        "severity": severity,
        "wait_time": wait_time,
        "confidence": confidence,
    }

    breakdown = {}

    total_score = 0.0

    for factor, normalized_value in factors.items():

        weight = PRIORITY_WEIGHTS[factor]

        contribution = normalized_value * weight * 100

        breakdown[factor] = {
            "normalized_value": round(normalized_value, 4),
            "weight": weight,
            "contribution": round(contribution, 2),
        }

        total_score += contribution

    total_score = round(clamp(total_score, 0, 100), 2)

    if save:
        request.priority_score = total_score
        request.score_breakdown = breakdown

        request.save(
            update_fields=[
                "priority_score",
                "score_breakdown",
                "updated_at",
            ]
        )

    return {
        "score": total_score,
        "breakdown": breakdown,
    }


def recalculate_all_priorities(now=None):
    """
    Recalculate scores for every SOS request.

    Flagged reports are also scored so dispatchers
    can see their urgency while reviewing them.
    """

    now = now or timezone.now()

    results = []

    requests = SOSRequest.objects.all()

    for request in requests:
        result = calculate_priority_score(
            request,
            now=now,
            save=True,
        )

        results.append({
            "id": request.id,
            "location": request.location_name,
            "score": result["score"],
        })

    return results
