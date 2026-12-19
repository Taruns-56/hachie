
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

    # Combined urgency: medical emergencies always score 1.0; otherwise use
    # the declared urgency level (CRITICAL=1.0, HIGH=0.75, MEDIUM=0.50, LOW=0.25).
    urgency_level_value = URGENCY_VALUES.get(
        str(request.urgency or "").upper(), 0.0
    )
    urgency = max(
        1.0 if request.medical_urgency else 0.0,
        urgency_level_value,
    )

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


FACTOR_LABELS = {
    "urgency": "urgency / medical need",
    "vulnerability": "vulnerable people",
    "headcount": "stranded headcount",
    "severity": "flood severity",
    "wait_time": "waiting time",
    "confidence": "report confidence",
}


def explain_priority_score(request):
    """
    Build a human-readable explanation of an SOS request's priority score
    using its saved score_breakdown (or computing one in memory without saving).
    """
    breakdown = request.score_breakdown or {}
    if not breakdown:
        computed = calculate_priority_score(request, save=False)
        breakdown = computed["breakdown"]
        score = computed["score"]
    else:
        score = float(request.priority_score or 0.0)

    ranked_factors = sorted(
        (
            {
                "factor": key,
                "label": FACTOR_LABELS.get(key, key),
                "normalized_value": value.get("normalized_value", 0.0),
                "weight": value.get("weight", PRIORITY_WEIGHTS.get(key, 0.0)),
                "contribution": value.get("contribution", 0.0),
            }
            for key, value in breakdown.items()
            if isinstance(value, dict)
        ),
        key=lambda item: item["contribution"],
        reverse=True,
    )

    top_factors = [
        f"{item['label']} (+{item['contribution']:.1f})"
        for item in ranked_factors[:3]
        if item["contribution"] > 0
    ]

    reasons = []
    if request.medical_urgency:
        reasons.append(
            "Medical emergency reported (urgency factor raised to maximum 1.0)."
        )
    elif str(request.urgency or "").upper() in ("CRITICAL", "HIGH"):
        reasons.append(
            f"Declared urgency is {request.urgency.upper()} without a medical flag."
        )

    vulnerable_parts = []
    if request.children_count:
        vulnerable_parts.append(f"{request.children_count} children")
    if request.elderly_count:
        vulnerable_parts.append(f"{request.elderly_count} elderly")
    if request.disabled_count:
        vulnerable_parts.append(f"{request.disabled_count} disabled")
    if vulnerable_parts:
        reasons.append(
            f"Includes vulnerable people: {', '.join(vulnerable_parts)} "
            f"out of {request.stranded_count} stranded."
        )

    if str(request.flood_severity or "").upper() in ("EXTREME", "HIGH"):
        reasons.append(f"Flood severity is rated {request.flood_severity.upper()}.")

    flags = request.validation_flags or []
    warnings = []
    if "incomplete" in flags:
        warnings.append("Report is incomplete and needs coordinator follow-up.")
    if "stale" in flags:
        warnings.append("Report is stale (older than threshold); verify current status.")
    if "low_confidence" in flags:
        warnings.append("Confidence score is low; corroboration recommended.")
    if "possible_duplicate" in flags:
        warnings.append("Flagged as a possible duplicate of another report.")
    if "unverified" in flags:
        warnings.append("Report has not been verified yet.")

    if score >= 75:
        tier = "CRITICAL"
    elif score >= 55:
        tier = "HIGH"
    elif score >= 35:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    if top_factors:
        summary = (
            f"Score {score:.2f}/100 ({tier}). Primary drivers: "
            f"{', '.join(top_factors)}."
        )
    else:
        summary = f"Score {score:.2f}/100 ({tier})."

    return {
        "score": round(score, 2),
        "tier": tier,
        "summary": summary,
        "top_factors": ranked_factors[:3],
        "reasons": reasons,
        "warnings": warnings,
    }
