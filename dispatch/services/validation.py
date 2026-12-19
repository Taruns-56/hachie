
from datetime import timedelta
from math import radians, sin, cos, sqrt, atan2

from django.utils import timezone

from dispatch.models import SOSRequest


# Validation configuration
STALE_AFTER_HOURS = 6
DUPLICATE_WINDOW_HOURS = 2
DUPLICATE_DISTANCE_METERS = 100
LOW_CONFIDENCE_THRESHOLD = 0.50


def calculate_distance_meters(lat1, lon1, lat2, lon2):
    """
    Calculate the distance between two geographic coordinates
    using the Haversine formula.
    """
    earth_radius = 6_371_000

    lat1, lon1, lat2, lon2 = map(
        radians, [lat1, lon1, lat2, lon2]
    )

    delta_lat = lat2 - lat1
    delta_lon = lon2 - lon1

    a = (
        sin(delta_lat / 2) ** 2
        + cos(lat1) * cos(lat2) * sin(delta_lon / 2) ** 2
    )

    c = 2 * atan2(sqrt(a), sqrt(1 - a))

    return earth_radius * c


def find_possible_duplicate(request):
    """
    Find another SOS report with a similar location,
    stranded headcount, and reporting time.

    This identifies possible duplicates, not confirmed duplicates.
    """

    if request.latitude is None or request.longitude is None:
        return None

    if request.reported_at is None:
        return None

    time_limit = request.reported_at - timedelta(
        hours=DUPLICATE_WINDOW_HOURS
    )

    candidates = SOSRequest.objects.exclude(
        pk=request.pk
    ).filter(
        reported_at__gte=time_limit,
        reported_at__lte=request.reported_at,
        stranded_count=request.stranded_count,
        latitude__isnull=False,
        longitude__isnull=False,
    )

    for candidate in candidates:
        distance = calculate_distance_meters(
            request.latitude,
            request.longitude,
            candidate.latitude,
            candidate.longitude,
        )

        if distance <= DUPLICATE_DISTANCE_METERS:
            return candidate

    return None


def validate_sos_request(request, save=True, now=None):
    """
    Validate an SOS request and attach review flags.

    The function never deletes or silently discards reports.

    Returns:
        {
            "request": SOSRequest,
            "flags": list,
            "is_flagged": bool,
            "possible_duplicate": SOSRequest or None
        }
    """

    now = now or timezone.now()
    flags = []

    # 1. Check mandatory information
    required_fields = {
        "reporter_name": request.reporter_name,
        "reporter_phone": request.reporter_phone,
        "location_name": request.location_name,
        "latitude": request.latitude,
        "longitude": request.longitude,
        "stranded_count": request.stranded_count,
        "medical_urgency": request.medical_urgency,
        "flood_severity": request.flood_severity,
    }

    missing_fields = [
        field
        for field, value in required_fields.items()
        if value is None or value == ""
    ]

    if missing_fields or not request.is_complete:
        flags.append("incomplete")

    # 2. Validate geographic coordinates
    if request.latitude is not None:
        if not -90 <= request.latitude <= 90:
            flags.append("invalid_latitude")

    if request.longitude is not None:
        if not -180 <= request.longitude <= 180:
            flags.append("invalid_longitude")

    # 3. Validate stranded and vulnerable headcounts
    if request.stranded_count is not None:
        if request.stranded_count < 1:
            flags.append("invalid_headcount")

        vulnerable_count = (
            (request.children_count or 0)
            + (request.elderly_count or 0)
            + (request.disabled_count or 0)
        )

        if vulnerable_count > request.stranded_count:
            flags.append("invalid_vulnerable_count")

    # 4. Check reporting age
    if request.reported_at:
        age = now - request.reported_at

        if age > timedelta(hours=STALE_AFTER_HOURS):
            flags.append("stale")

        if age < timedelta(seconds=0):
            flags.append("future_report_time")

    # 5. Check verification status
    if not request.is_verified:
        flags.append("unverified")

    # 6. Check confidence score
    if request.confidence_score < LOW_CONFIDENCE_THRESHOLD:
        flags.append("low_confidence")

    # 7. Check explicitly linked duplicates
    possible_duplicate = None

    if request.duplicate_of_id:
        possible_duplicate = request.duplicate_of
        flags.append("possible_duplicate")
    else:
        possible_duplicate = find_possible_duplicate(request)

        if possible_duplicate:
            flags.append("possible_duplicate")

    # Remove duplicate flag entries
    flags = list(dict.fromkeys(flags))

    # Preserve the flags for dispatcher review
    request.validation_flags = flags

    # Flag reports requiring review without changing
    # assignments or already resolved requests.
        # Only serious validation issues automatically change
    # the report status to FLAGGED.
    # Unverified reports remain PENDING for human review.

    blocking_flags = {
        "incomplete",
        "stale",
        "low_confidence",
        "possible_duplicate",
        "invalid_latitude",
        "invalid_longitude",
        "invalid_headcount",
        "invalid_vulnerable_count",
        "future_report_time",
    }

    requires_flagging = any(
        flag in blocking_flags for flag in flags
    )

    if request.status in [
        SOSRequest.Status.PENDING,
        SOSRequest.Status.FLAGGED,
    ]:
        if requires_flagging:
            request.status = SOSRequest.Status.FLAGGED
        else:
            request.status = SOSRequest.Status.PENDING

    if save:
        request.save(
            update_fields=["validation_flags", "status", "updated_at"]
        )

    return {
        "request": request,
        "flags": flags,
        "is_flagged": bool(flags),
        "possible_duplicate": possible_duplicate,
    }
