from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt

from dispatch.models import (
    SOSRequest,
    RescueUnit,
    Assignment,
    AuditLog,
)

from dispatch.services.routing import recommend_route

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
def sos_route_recommendations(request, sos_id):
    """
    GET /api/sos/<id>/routes/

    Calculate routes for available rescue units.
    Recommendations require human dispatcher review.
    """

    if request.method != "GET":
        return JsonResponse(
            {"error": "Only GET requests are allowed."},
            status=405,
        )

    sos = get_object_or_404(SOSRequest, pk=sos_id)

    rescue_units = RescueUnit.objects.filter(
        status=RescueUnit.Status.AVAILABLE,
        is_active=True,
    )

    recommendations = []

    for unit in rescue_units:
        result = recommend_route(unit, sos)

        recommendations.append({
            "unit_id": unit.id,
            "unit_name": unit.name,
            "unit_type": unit.unit_type,
            "capacity": unit.capacity,
            "can_accommodate": (
                unit.capacity >= sos.stranded_count
            ),
            **result,
        })

    recommendations.sort(
        key=lambda item: (
            not item.get("success", False),
            item.get("risk_cost", float("inf")),
        )
    )

    return JsonResponse({
        "success": True,
        "sos_id": sos.id,
        "location": sos.location_name,
        "stranded_count": sos.stranded_count,
        "available_units_checked": len(recommendations),
        "recommendations": recommendations,
        "safety_notice": (
            "Synthetic demonstration only. Routes are not guaranteed "
            "safe. A human dispatcher must approve every allocation."
        ),
    })

def rescue_units_list(request):
    """
    GET /api/units/

    Returns all active rescue units and their availability.
    """

    if request.method != "GET":
        return JsonResponse(
            {"error": "Only GET requests are allowed."},
            status=405,
        )

    units = RescueUnit.objects.filter(
        is_active=True
    ).order_by("id")

    results = []

    for unit in units:
        results.append({
            "id": unit.id,
            "name": unit.name,
            "unit_type": unit.unit_type,
            "latitude": unit.latitude,
            "longitude": unit.longitude,
            "capacity": unit.capacity,
            "max_depth_cm": unit.max_depth_cm,
            "status": unit.status,
            "is_available": (
                unit.status == RescueUnit.Status.AVAILABLE
            ),
        })

    return JsonResponse({
        "success": True,
        "total_count": len(results),
        "units": results,
    })
@csrf_exempt
def create_assignment(request, sos_id):
    """
    POST /api/sos/<sos_id>/assign/

    Creates a proposed assignment after validating
    route availability and rescue-unit capacity.
    """

    if request.method != "POST":
        return JsonResponse(
            {"error": "Only POST requests are allowed."},
            status=405,
        )

    try:
        import json
        data = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse(
            {"error": "Invalid JSON request body."},
            status=400,
        )

    unit_id = data.get("unit_id")

    if not unit_id:
        return JsonResponse(
            {"error": "unit_id is required."},
            status=400,
        )

    sos = get_object_or_404(SOSRequest, pk=sos_id)

    unit = get_object_or_404(
        RescueUnit,
        pk=unit_id,
        is_active=True,
    )

    if unit.status != RescueUnit.Status.AVAILABLE:
        return JsonResponse(
            {"error": "Selected rescue unit is not available."},
            status=400,
        )

    if sos.status in [
        SOSRequest.Status.ASSIGNED,
        SOSRequest.Status.RESOLVED,
    ]:
        return JsonResponse(
            {"error": "This SOS request is already assigned or resolved."},
            status=400,
        )

    if unit.capacity < sos.stranded_count:
        return JsonResponse(
            {
                "error": "Rescue unit capacity is insufficient.",
                "required_capacity": sos.stranded_count,
                "unit_capacity": unit.capacity,
            },
            status=400,
        )

    route_result = recommend_route(unit, sos)

    if not route_result.get("success"):
        return JsonResponse(
            {
                "error": "No valid route is available.",
                "route_details": route_result,
            },
            status=400,
        )

    assignment = Assignment.objects.create(
        sos_request=sos,
        rescue_unit=unit,
        status=Assignment.Status.PROPOSED,
        route_nodes=route_result["route_node_ids"],
        route_cost=route_result["risk_cost"],
        baseline_cost=route_result["baseline_distance_km"],
        max_route_depth_cm=route_result["max_water_depth_cm"],
    )

    AuditLog.objects.create(
        action="ASSIGNMENT_PROPOSED",
        object_type="Assignment",
        object_id=assignment.id,
        message=(
            f"Proposed {unit.name} for SOS #{sos.id}. "
            "Awaiting dispatcher confirmation."
        ),
        metadata={
            "sos_id": sos.id,
            "unit_id": unit.id,
            "route_cost": route_result["risk_cost"],
        },
    )

    return JsonResponse(
        {
            "success": True,
            "message": "Assignment proposed. Dispatcher confirmation required.",
            "assignment": {
                "id": assignment.id,
                "sos_id": sos.id,
                "unit_id": unit.id,
                "unit_name": unit.name,
                "status": assignment.status,
                "route_nodes": assignment.route_nodes,
                "route_cost": assignment.route_cost,
                "baseline_cost": assignment.baseline_cost,
                "max_route_depth_cm": assignment.max_route_depth_cm,
            },
            "safety_notice": (
                "Synthetic demonstration only. This proposal is not "
                "a real emergency dispatch."
            ),
        },
        status=201,
    )
def confirm_assignment(request, assignment_id):
    """
    POST /api/assignments/<id>/confirm/

    Confirms a proposed assignment after dispatcher authorization
    and revalidates route, capacity and availability.
    """

    if request.method != "POST":
        return JsonResponse(
            {"error": "Only POST requests are allowed."},
            status=405,
        )

    # Only authenticated staff members can confirm assignments.
    if not request.user.is_authenticated or not request.user.is_staff:
        return JsonResponse(
            {"error": "Dispatcher authorization required."},
            status=403,
        )

    with transaction.atomic():

        assignment = get_object_or_404(
            Assignment.objects.select_for_update(),
            pk=assignment_id,
        )

        if assignment.status != Assignment.Status.PROPOSED:
            return JsonResponse(
                {"error": "Only proposed assignments can be confirmed."},
                status=400,
            )

        sos = SOSRequest.objects.select_for_update().get(
            pk=assignment.sos_request_id
        )

        unit = RescueUnit.objects.select_for_update().get(
            pk=assignment.rescue_unit_id
        )

        if sos.status not in [
            SOSRequest.Status.PENDING,
            SOSRequest.Status.VERIFIED,
        ]:
            return JsonResponse(
                {"error": "SOS request is not eligible for assignment."},
                status=400,
            )

        if unit.status != RescueUnit.Status.AVAILABLE:
            return JsonResponse(
                {"error": "Rescue unit is no longer available."},
                status=400,
            )

        if unit.capacity < sos.stranded_count:
            return JsonResponse(
                {"error": "Rescue unit capacity is insufficient."},
                status=400,
            )

        # Prevent another active assignment for this SOS or unit.
        active_statuses = [
            Assignment.Status.CONFIRMED,
            Assignment.Status.IN_PROGRESS,
        ]

        if Assignment.objects.filter(
            sos_request=sos,
            status__in=active_statuses,
        ).exists():
            return JsonResponse(
                {"error": "SOS already has an active assignment."},
                status=400,
            )

        if Assignment.objects.filter(
            rescue_unit=unit,
            status__in=active_statuses,
        ).exists():
            return JsonResponse(
                {"error": "Rescue unit already has an active assignment."},
                status=400,
            )

        # Recalculate the route before confirmation.
        route_result = recommend_route(unit, sos)

        if not route_result.get("success"):
            return JsonResponse(
                {
                    "error": "Route is no longer available.",
                    "route_details": route_result,
                },
                status=409,
            )

        assignment.status = Assignment.Status.CONFIRMED
        assignment.assigned_by = request.user
        assignment.route_nodes = route_result["route_node_ids"]
        assignment.route_cost = route_result["risk_cost"]
        assignment.baseline_cost = route_result["baseline_distance_km"]
        assignment.max_route_depth_cm = route_result["max_water_depth_cm"]
        assignment.save()

        sos.status = SOSRequest.Status.ASSIGNED
        sos.save(update_fields=["status", "updated_at"])

        unit.status = RescueUnit.Status.BUSY
        unit.save(update_fields=["status"])

        AuditLog.objects.create(
            actor=request.user,
            action="ASSIGNMENT_CONFIRMED",
            object_type="Assignment",
            object_id=assignment.id,
            message=(
                f"Dispatcher confirmed assignment #{assignment.id} "
                f"for SOS #{sos.id} using {unit.name}."
            ),
            metadata={
                "sos_id": sos.id,
                "unit_id": unit.id,
                "dispatcher_id": request.user.id,
                "route_cost": route_result["risk_cost"],
            },
        )

    return JsonResponse({
        "success": True,
        "message": "Assignment confirmed successfully.",
        "assignment": {
            "id": assignment.id,
            "status": assignment.status,
            "sos_id": sos.id,
            "unit_id": unit.id,
            "unit_name": unit.name,
        },
        "sos_status": sos.status,
        "unit_status": unit.status,
        "safety_notice": (
            "Synthetic demonstration only. This is not a real emergency dispatch."
        ),
    })