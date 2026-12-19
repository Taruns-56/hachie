
from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from dispatch.models import SOSRequest


def sos_queue(request):
    """
    GET /api/sos/

    Returns SOS requests ranked by priority score.
    Optional filters:
        status=PENDING
        medical_urgency=true
        flood_severity=HIGH
    """

    if request.method != "GET":
        return JsonResponse(
            {"error": "Only GET requests are allowed."},
            status=405,
        )

    queryset = SOSRequest.objects.all()

    # Filter by report status
    status = request.GET.get("status", "").upper()

    if status:
        valid_statuses = set(SOSRequest.Status.values)

        if status not in valid_statuses:
            return JsonResponse(
                {
                    "error": "Invalid status.",
                    "valid_values": list(valid_statuses),
                },
                status=400,
            )

        queryset = queryset.filter(status=status)

    # Filter by medical urgency (Boolean field)
    medical_urgency = request.GET.get("medical_urgency", "").lower()

    if medical_urgency:
        if medical_urgency not in ["true", "false"]:
            return JsonResponse(
                {
                    "error": "medical_urgency must be true or false."
                },
                status=400,
            )

        queryset = queryset.filter(
            medical_urgency=(medical_urgency == "true")
        )

    # Filter by flood severity
    flood_severity = request.GET.get("flood_severity", "").upper()

    if flood_severity:
        valid_severities = set(SOSRequest.FloodSeverity.values)

        if flood_severity not in valid_severities:
            return JsonResponse(
                {
                    "error": "Invalid flood severity.",
                    "valid_values": list(valid_severities),
                },
                status=400,
            )

        queryset = queryset.filter(
            flood_severity=flood_severity
        )

    # Rank highest-priority requests first
    queryset = queryset.order_by(
        "-priority_score",
        "reported_at",
        "id",
    )

    total_count = queryset.count()

    # Limit response size
    try:
        limit = int(request.GET.get("limit", 50))
    except ValueError:
        return JsonResponse(
            {"error": "limit must be an integer."},
            status=400,
        )

    if limit < 1 or limit > 100:
        return JsonResponse(
            {"error": "limit must be between 1 and 100."},
            status=400,
        )

    reports = []

    for sos in queryset[:limit]:
        reports.append({
            "id": sos.id,
            "reporter_name": sos.reporter_name,
            "location_name": sos.location_name,
            "latitude": sos.latitude,
            "longitude": sos.longitude,
            "stranded_count": sos.stranded_count,
            "children_count": sos.children_count,
            "elderly_count": sos.elderly_count,
            "disabled_count": sos.disabled_count,
            "medical_urgency": sos.medical_urgency,
            "flood_severity": sos.flood_severity,
            "status": sos.status,
            "confidence_score": sos.confidence_score,
            "validation_flags": sos.validation_flags,
            "priority_score": sos.priority_score,
            "score_breakdown": sos.score_breakdown,
            "reported_at": (
                sos.reported_at.isoformat()
                if sos.reported_at else None
            ),
        })

    return JsonResponse({
        "success": True,
        "total_count": total_count,
        "returned_count": len(reports),
        "results": reports,
    })


def sos_detail(request, sos_id):
    """
    GET /api/sos/<id>/

    Returns complete details of one SOS request,
    including its validation and priority explanation.
    """

    if request.method != "GET":
        return JsonResponse(
            {"error": "Only GET requests are allowed."},
            status=405,
        )

    sos = get_object_or_404(SOSRequest, pk=sos_id)

    return JsonResponse({
        "success": True,
        "report": {
            "id": sos.id,
            "reporter_name": sos.reporter_name,
            "reporter_phone": sos.reporter_phone,
            "location_name": sos.location_name,
            "latitude": sos.latitude,
            "longitude": sos.longitude,
            "stranded_count": sos.stranded_count,
            "children_count": sos.children_count,
            "elderly_count": sos.elderly_count,
            "disabled_count": sos.disabled_count,
            "medical_urgency": sos.medical_urgency,
            "flood_severity": sos.flood_severity,
            "status": sos.status,
            "is_complete": sos.is_complete,
            "is_verified": sos.is_verified,
            "confidence_score": sos.confidence_score,
            "validation_flags": sos.validation_flags,
            "duplicate_of_id": sos.duplicate_of_id,
            "priority_score": sos.priority_score,
            "score_breakdown": sos.score_breakdown,
            "reported_at": (
                sos.reported_at.isoformat()
                if sos.reported_at else None
            ),
            "created_at": sos.created_at.isoformat(),
            "updated_at": sos.updated_at.isoformat(),
        },
    })
