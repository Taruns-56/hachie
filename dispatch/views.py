from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from dispatch.models import (
    Assignment,
    AuditLog,
    Hazard,
    RescueUnit,
    RoadEdge,
    RoadNode,
    SOSRequest,
)
from dispatch.services.api import (
    SAFETY_NOTICE,
    api_error,
    api_success,
    paginate_queryset,
    parse_bool,
    parse_date_param,
    parse_float,
    parse_int,
    parse_json_body,
    require_methods,
)
from dispatch.services.authz import (
    ROLE_ADMIN,
    ROLE_COORDINATOR,
    ROLE_DISPATCHER,
    ROLE_VOLUNTEER,
    can_view_reporter_phone,
    is_admin_user,
    is_coordinator_user,
    is_dispatcher_user,
    is_volunteer_user,
    require_auth,
    require_roles,
)
from dispatch.services.routing import recommend_route
from dispatch.services.scoring import calculate_priority_score, explain_priority_score
from dispatch.services.validation import validate_sos_request


ACTIVE_ASSIGNMENT_STATUSES = [
    Assignment.Status.CONFIRMED,
    Assignment.Status.IN_PROGRESS,
]

OPEN_ASSIGNMENT_STATUSES = [
    Assignment.Status.PROPOSED,
    Assignment.Status.CONFIRMED,
    Assignment.Status.IN_PROGRESS,
]

ALLOWED_ASSIGNMENT_TRANSITIONS = {
    Assignment.Status.PROPOSED: [
        Assignment.Status.CONFIRMED,
        Assignment.Status.CANCELLED,
    ],
    Assignment.Status.CONFIRMED: [
        Assignment.Status.IN_PROGRESS,
        Assignment.Status.CANCELLED,
    ],
    Assignment.Status.IN_PROGRESS: [
        Assignment.Status.COMPLETED,
        Assignment.Status.CANCELLED,
    ],
    Assignment.Status.COMPLETED: [],
    Assignment.Status.CANCELLED: [],
}


def serialize_sos_summary(sos, user):
    include_phone = can_view_reporter_phone(user, sos)
    data = {
        "id": sos.id,
        "reporter_name": sos.reporter_name,
        "location_name": sos.location_name,
        "latitude": sos.latitude,
        "longitude": sos.longitude,
        "stranded_count": sos.stranded_count,
        "children_count": sos.children_count,
        "elderly_count": sos.elderly_count,
        "disabled_count": sos.disabled_count,
        "urgency": sos.urgency,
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
        "submitted_by_id": sos.submitted_by_id,
        "reported_at": sos.reported_at.isoformat() if sos.reported_at else None,
        "phone_redacted": not include_phone,
    }
    if include_phone:
        data["reporter_phone"] = sos.reporter_phone
    return data


def serialize_assignment(assignment, include_route_coords=False):
    sos = assignment.sos_request
    unit = assignment.rescue_unit
    dispatcher = assignment.assigned_by
    rec_unit = assignment.recommended_unit

    detour_km = None
    route_coords = []
    if include_route_coords and assignment.route_nodes:
        nodes_by_id = {
            node.id: node
            for node in RoadNode.objects.filter(id__in=assignment.route_nodes)
        }
        route_coords = [
            {
                "id": nid,
                "name": nodes_by_id[nid].name,
                "latitude": nodes_by_id[nid].latitude,
                "longitude": nodes_by_id[nid].longitude,
            }
            for nid in assignment.route_nodes
            if nid in nodes_by_id
        ]

    payload = {
        "id": assignment.id,
        "status": assignment.status,
        "allowed_transitions": ALLOWED_ASSIGNMENT_TRANSITIONS.get(assignment.status, []),
        "sos_id": assignment.sos_request_id,
        "sos_location": sos.location_name,
        "sos_status": sos.status,
        "sos_priority_score": sos.priority_score,
        "sos_stranded_count": sos.stranded_count,
        "sos_urgency": sos.urgency,
        "sos_medical_urgency": sos.medical_urgency,
        "unit_id": assignment.rescue_unit_id,
        "unit_name": unit.name,
        "unit_type": unit.unit_type,
        "unit_capacity": unit.capacity,
        "unit_status": unit.status,
        "recommended_unit_id": assignment.recommended_unit_id,
        "recommended_unit_name": rec_unit.name if rec_unit else None,
        "is_override": bool(
            assignment.recommended_unit_id
            and assignment.recommended_unit_id != assignment.rescue_unit_id
        ),
        "assigned_by_id": assignment.assigned_by_id,
        "assigned_by": dispatcher.username if dispatcher else None,
        "route_nodes": assignment.route_nodes,
        "route_cost": assignment.route_cost,
        "baseline_cost": assignment.baseline_cost,
        "detour_km": detour_km,
        "max_route_depth_cm": assignment.max_route_depth_cm,
        "override_note": assignment.override_note,
        "override_reason": assignment.override_reason,
        "created_at": assignment.created_at.isoformat(),
        "updated_at": assignment.updated_at.isoformat(),
    }
    if include_route_coords:
        payload["route"] = route_coords
        actual_dist = None
        if len(assignment.route_nodes or []) >= 2:
            edge_map = {
                (e.from_node_id, e.to_node_id): e.distance_km
                for e in RoadEdge.objects.filter(
                    from_node_id__in=assignment.route_nodes,
                    to_node_id__in=assignment.route_nodes,
                )
            }
            actual_dist = sum(
                edge_map.get((assignment.route_nodes[i], assignment.route_nodes[i + 1]), 0.0)
                for i in range(len(assignment.route_nodes) - 1)
            )
            payload["route_distance_km"] = round(actual_dist, 3)
            if assignment.baseline_cost is not None:
                detour_km = round(actual_dist - assignment.baseline_cost, 3)
                payload["detour_km"] = detour_km
        else:
            payload["route_distance_km"] = None

        live_comparison = recommend_route(unit, sos)
        payload["baseline_route"] = (
            live_comparison.get("baseline_route", [])
            if live_comparison.get("success")
            else []
        )
        payload["baseline_distance_km"] = assignment.baseline_cost
        payload["vehicle_depth_limit_cm"] = unit.max_depth_cm

        if actual_dist is not None and assignment.baseline_cost is not None:
            depth_txt = (
                f"{assignment.max_route_depth_cm:.1f} cm max depth"
                if assignment.max_route_depth_cm is not None
                else "water depth recorded"
            )
            limit_txt = (
                f" within {unit.max_depth_cm} cm vehicle limit"
                if unit.max_depth_cm is not None
                else " (no vehicle depth limit)"
            )
            if detour_km is not None and detour_km > 0.001:
                payload["route_explanation"] = (
                    f"Risk-aware route ({actual_dist:.3f} km, risk cost {assignment.route_cost:.2f}) "
                    f"takes a +{detour_km:.3f} km detour vs. the {assignment.baseline_cost:.3f} km "
                    f"baseline shortest path to reduce flood/hazard exposure ({depth_txt}{limit_txt}). "
                    "Blocked and inactive roads were excluded."
                )
            else:
                payload["route_explanation"] = (
                    f"Matches the {actual_dist:.3f} km shortest passable route "
                    f"(risk cost {assignment.route_cost:.2f}, {depth_txt}{limit_txt}). "
                    "Blocked and inactive roads were excluded."
                )
        elif live_comparison.get("route_explanation"):
            payload["route_explanation"] = live_comparison["route_explanation"]
        else:
            payload["route_explanation"] = (
                "Recommended synthetic route requires human dispatcher verification."
            )
        payload["route_disclaimer"] = (
            "Recommended synthetic route — requires human verification and is not guaranteed safe."
        )
    return payload


def _evaluate_unit_recommendations(sos, active_units_only=False):
    """Evaluate route and suitability for rescue units using preloaded graph data."""
    units_qs = RescueUnit.objects.filter(is_active=True).order_by("id")
    if active_units_only:
        units_qs = units_qs.filter(status=RescueUnit.Status.AVAILABLE)

    nodes = list(RoadNode.objects.all())
    edges = list(
        RoadEdge.objects.filter(is_active=True, is_blocked=False).select_related(
            "from_node", "to_node"
        )
    )
    hazards = list(Hazard.objects.filter(is_active=True))

    recommendations = []
    for unit in units_qs:
        unit_available = unit.status == RescueUnit.Status.AVAILABLE
        can_accommodate = unit.capacity >= sos.stranded_count

        if not unit_available:
            reasons = [f"Unit status is {unit.status} (must be AVAILABLE)."]
            if not can_accommodate:
                reasons.append(
                    f"Capacity {unit.capacity} is below required {sos.stranded_count}."
                )
            recommendations.append({
                "unit_id": unit.id,
                "unit_name": unit.name,
                "unit_type": unit.unit_type,
                "capacity": unit.capacity,
                "max_depth_cm": unit.max_depth_cm,
                "vehicle_depth_limit_cm": unit.max_depth_cm,
                "unit_status": unit.status,
                "unit_available": False,
                "can_accommodate": can_accommodate,
                "route_available": False,
                "overall_eligible": False,
                "is_recommended": False,
                "eligibility_reasons": reasons,
                "rejection_reasons": reasons,
                "success": False,
                "reason": f"Unit is unavailable ({unit.status}).",
                "route_explanation": f"{unit.name} is currently {unit.status} and cannot be recommended.",
            })
            continue

        route_result = recommend_route(
            unit,
            sos,
            nodes=nodes,
            edges=edges,
            hazards=hazards,
        )
        route_available = bool(route_result.get("success"))

        reasons = []
        if not can_accommodate:
            reasons.append(
                f"Capacity {unit.capacity} is below required {sos.stranded_count}."
            )
        if not route_available:
            reasons.append(
                route_result.get("reason", "No traversable route found.")
            )

        overall_eligible = route_available and can_accommodate and unit_available

        recommendations.append({
            "unit_id": unit.id,
            "unit_name": unit.name,
            "unit_type": unit.unit_type,
            "capacity": unit.capacity,
            "max_depth_cm": unit.max_depth_cm,
            "unit_status": unit.status,
            "unit_available": unit_available,
            "can_accommodate": can_accommodate,
            "route_available": route_available,
            "overall_eligible": overall_eligible,
            "is_recommended": overall_eligible,
            "eligibility_reasons": reasons,
            "rejection_reasons": reasons,
            **route_result,
        })

    recommendations.sort(
        key=lambda item: (
            not item["overall_eligible"],
            not item["route_available"],
            item.get("risk_cost", float("inf")),
        )
    )
    return recommendations


@require_auth
def sos_queue(request):
    """
    GET  /api/sos/  - Ranked SOS queue with filters, search, sorting, pagination.
    POST /api/sos/  - Submit a new SOS request (validated and scored automatically).
    """
    method_err = require_methods(request, ["GET", "POST"])
    if method_err:
        return method_err

    if request.method == "POST":
        return _create_sos_request(request)

    queryset = SOSRequest.objects.all()

    # Citizens may only view their own submitted reports.
    if not is_volunteer_user(request.user):
        queryset = queryset.filter(submitted_by=request.user)

    status = request.GET.get("status", "").strip().upper()
    if status:
        valid_statuses = set(SOSRequest.Status.values)
        if status not in valid_statuses:
            return api_error(
                "Invalid status.",
                status=400,
                details={"valid_values": sorted(valid_statuses)},
            )
        queryset = queryset.filter(status=status)

    urgency = request.GET.get("urgency", "").strip().upper()
    if urgency:
        valid_urgencies = set(SOSRequest.Urgency.values)
        if urgency not in valid_urgencies:
            return api_error(
                "Invalid urgency.",
                status=400,
                details={"valid_values": sorted(valid_urgencies)},
            )
        queryset = queryset.filter(urgency=urgency)

    medical_urgency = request.GET.get("medical_urgency", "").strip()
    if medical_urgency:
        parsed, err = parse_bool(medical_urgency, "medical_urgency")
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(medical_urgency=parsed)

    flood_severity = request.GET.get("flood_severity", "").strip().upper()
    if flood_severity:
        valid_severities = set(SOSRequest.FloodSeverity.values)
        if flood_severity not in valid_severities:
            return api_error(
                "Invalid flood severity.",
                status=400,
                details={"valid_values": sorted(valid_severities)},
            )
        queryset = queryset.filter(flood_severity=flood_severity)

    is_verified = request.GET.get("is_verified", "").strip()
    if is_verified:
        parsed, err = parse_bool(is_verified, "is_verified")
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(is_verified=parsed)

    flagged = request.GET.get("flagged", "").strip()
    if flagged:
        parsed, err = parse_bool(flagged, "flagged")
        if err:
            return api_error(err, status=400)
        if parsed:
            queryset = queryset.filter(status=SOSRequest.Status.FLAGGED)
        else:
            queryset = queryset.exclude(status=SOSRequest.Status.FLAGGED)

    search = request.GET.get("q", "").strip()
    if search:
        search_q = (
            Q(location_name__icontains=search)
            | Q(reporter_name__icontains=search)
        )
        if search.isdigit():
            search_q |= Q(id=int(search))
        queryset = queryset.filter(search_q)

    sort_map = {
        "priority": ("-priority_score", "reported_at", "id"),
        "priority_asc": ("priority_score", "reported_at", "id"),
        "newest": ("-reported_at", "-id"),
        "oldest": ("reported_at", "id"),
        "headcount": ("-stranded_count", "-priority_score"),
        "location": ("location_name", "-priority_score"),
    }
    sort_key = request.GET.get("sort", "priority").strip().lower()
    if sort_key not in sort_map:
        return api_error(
            "Invalid sort option.",
            status=400,
            details={"valid_values": sorted(sort_map.keys())},
        )
    queryset = queryset.order_by(*sort_map[sort_key])

    items, pagination, err_resp = paginate_queryset(queryset, request, default_limit=50)
    if err_resp:
        return err_resp

    reports = [serialize_sos_summary(sos, request.user) for sos in items]

    return api_success(
        data={
            **pagination,
            "results": reports,
            "safety_notice": SAFETY_NOTICE,
        },
        message="SOS queue retrieved successfully.",
    )


def _create_sos_request(request):
    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    location_name = str(data.get("location_name", "")).strip()
    if not location_name:
        return api_error("location_name is required.", status=400)

    latitude, err = parse_float(data.get("latitude"), "latitude", minimum=-90, maximum=90)
    if err:
        return api_error(err, status=400)

    longitude, err = parse_float(data.get("longitude"), "longitude", minimum=-180, maximum=180)
    if err:
        return api_error(err, status=400)

    stranded_count, err = parse_int(data.get("stranded_count"), "stranded_count", minimum=1, maximum=10000)
    if err:
        return api_error(err, status=400)

    children_count, err = parse_int(data.get("children_count", 0), "children_count", minimum=0)
    if err:
        return api_error(err, status=400)
    elderly_count, err = parse_int(data.get("elderly_count", 0), "elderly_count", minimum=0)
    if err:
        return api_error(err, status=400)
    disabled_count, err = parse_int(data.get("disabled_count", 0), "disabled_count", minimum=0)
    if err:
        return api_error(err, status=400)

    if children_count + elderly_count + disabled_count > stranded_count:
        return api_error(
            "Combined vulnerable counts cannot exceed stranded_count.",
            status=400,
        )

    urgency = str(data.get("urgency", SOSRequest.Urgency.MEDIUM)).upper()
    if urgency not in SOSRequest.Urgency.values:
        return api_error(
            "Invalid urgency level.",
            status=400,
            details={"valid_values": list(SOSRequest.Urgency.values)},
        )

    flood_severity = str(data.get("flood_severity", SOSRequest.FloodSeverity.MODERATE)).upper()
    if flood_severity not in SOSRequest.FloodSeverity.values:
        return api_error(
            "Invalid flood severity.",
            status=400,
            details={"valid_values": list(SOSRequest.FloodSeverity.values)},
        )

    medical_urgency_raw = data.get("medical_urgency", False)
    medical_urgency, err = parse_bool(medical_urgency_raw, "medical_urgency")
    if err:
        return api_error(err, status=400)

    confidence_score = 0.65
    if "confidence_score" in data and data.get("confidence_score") not in (None, ""):
        confidence_score, err = parse_float(
            data.get("confidence_score"),
            "confidence_score",
            minimum=0.0,
            maximum=1.0,
        )
        if err:
            return api_error(err, status=400)

    reported_at = timezone.now()
    if data.get("reported_at"):
        reported_at, err = parse_date_param(str(data["reported_at"]))
        if err:
            return api_error(err, status=400)
        if reported_at > timezone.now() + timedelta(minutes=5):
            return api_error("reported_at cannot be in the future.", status=400)

    reporter_name = str(
        data.get("reporter_name") or request.user.get_full_name() or request.user.username
    ).strip()[:120]
    reporter_phone = str(data.get("reporter_phone", "")).strip()[:20]

    with transaction.atomic():
        sos = SOSRequest.objects.create(
            reporter_name=reporter_name,
            reporter_phone=reporter_phone,
            location_name=location_name[:255],
            latitude=latitude,
            longitude=longitude,
            stranded_count=stranded_count,
            children_count=children_count,
            elderly_count=elderly_count,
            disabled_count=disabled_count,
            urgency=urgency,
            medical_urgency=medical_urgency,
            flood_severity=flood_severity,
            status=SOSRequest.Status.PENDING,
            is_complete=bool(reporter_name and reporter_phone),
            is_verified=False,
            confidence_score=confidence_score,
            reported_at=reported_at,
            submitted_by=request.user,
        )

        validation = validate_sos_request(sos, save=True)
        if validation["possible_duplicate"] and not sos.duplicate_of_id:
            sos.duplicate_of = validation["possible_duplicate"]
            sos.save(update_fields=["duplicate_of", "updated_at"])

        calculate_priority_score(sos, save=True)

        AuditLog.objects.create(
            actor=request.user,
            action="SOS_SUBMITTED",
            object_type="SOSRequest",
            object_id=sos.id,
            message=f"SOS #{sos.id} submitted for {sos.location_name}.",
            metadata={
                "status": sos.status,
                "priority_score": sos.priority_score,
                "validation_flags": sos.validation_flags,
            },
        )

    payload = serialize_sos_summary(sos, request.user)
    payload["priority_explanation"] = explain_priority_score(sos)
    payload["created_at"] = sos.created_at.isoformat()
    payload["updated_at"] = sos.updated_at.isoformat()

    return api_success(
        data={"report": payload, "safety_notice": SAFETY_NOTICE},
        message="SOS request submitted, validated, and scored.",
        status=201,
    )


@require_auth
def sos_detail(request, sos_id):
    """
    GET /api/sos/<id>/
    Returns complete details of one SOS request with explainable priority breakdown.
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    sos = get_object_or_404(
        SOSRequest.objects.select_related("duplicate_of", "submitted_by"),
        pk=sos_id,
    )

    if not is_volunteer_user(request.user) and sos.submitted_by_id != request.user.id:
        return api_error("You do not have permission to view this SOS request.", status=403)

    report = serialize_sos_summary(sos, request.user)
    report["created_at"] = sos.created_at.isoformat()
    report["updated_at"] = sos.updated_at.isoformat()
    report["priority_explanation"] = explain_priority_score(sos)
    report["duplicate_of"] = (
        {
            "id": sos.duplicate_of.id,
            "location_name": sos.duplicate_of.location_name,
            "status": sos.duplicate_of.status,
            "reported_at": sos.duplicate_of.reported_at.isoformat()
            if sos.duplicate_of.reported_at
            else None,
        }
        if sos.duplicate_of
        else None
    )

    if is_volunteer_user(request.user):
        report["possible_duplicates"] = [
            {
                "id": dup.id,
                "location_name": dup.location_name,
                "status": dup.status,
                "priority_score": dup.priority_score,
                "reported_at": dup.reported_at.isoformat() if dup.reported_at else None,
            }
            for dup in sos.possible_duplicates.order_by("-reported_at")[:10]
        ]
    else:
        report["possible_duplicates"] = []

    if is_coordinator_user(request.user):
        report["assignments"] = [
            serialize_assignment(a)
            for a in sos.assignments.select_related(
                "sos_request", "rescue_unit", "assigned_by", "recommended_unit"
            ).all()[:10]
        ]

    if is_volunteer_user(request.user):
        report["field_reports"] = [
            {
                "id": fr.id,
                "report_type": fr.report_type,
                "location_name": fr.location_name,
                "estimated_water_depth_cm": fr.estimated_water_depth_cm,
                "stranded_count_update": fr.stranded_count_update,
                "road_blocked": fr.road_blocked,
                "notes": fr.notes,
                "submitted_by": fr.submitted_by.username if fr.submitted_by else None,
                "created_at": fr.created_at.isoformat(),
            }
            for fr in sos.field_reports.select_related("submitted_by").all()[:10]
        ]

    return api_success(
        data={"report": report, "safety_notice": SAFETY_NOTICE},
        message="SOS request details retrieved successfully.",
    )


@require_roles(ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def sos_route_recommendations(request, sos_id):
    """
    GET /api/sos/<id>/routes/
    Calculate risk-aware and baseline routes for active rescue units.
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    sos = get_object_or_404(SOSRequest, pk=sos_id)
    include_unavailable = request.GET.get("include_unavailable", "false").lower() == "true"

    recommendations = _evaluate_unit_recommendations(
        sos,
        active_units_only=not include_unavailable,
    )

    unavailable_units = []
    if not include_unavailable:
        for u in RescueUnit.objects.filter(
            Q(is_active=False) | ~Q(status=RescueUnit.Status.AVAILABLE)
        ).order_by("id"):
            reason = (
                "Unit is inactive."
                if not u.is_active
                else f"Unit status is {u.status} (must be AVAILABLE)."
            )
            unavailable_units.append({
                "unit_id": u.id,
                "unit_name": u.name,
                "unit_type": u.unit_type,
                "capacity": u.capacity,
                "max_depth_cm": u.max_depth_cm,
                "unit_status": u.status,
                "is_active": u.is_active,
                "overall_eligible": False,
                "is_recommended": False,
                "rejection_reasons": [reason],
            })

    eligible_count = sum(1 for r in recommendations if r.get("overall_eligible"))
    valid_route_count = sum(1 for r in recommendations if r.get("route_available"))
    has_eligible = eligible_count > 0
    has_valid_route = valid_route_count > 0

    no_safe_route_notice = None
    if not has_valid_route:
        no_safe_route_notice = (
            "No safe or traversable route found for any available rescue unit. "
            "Blocked roads, inactive segments, or vehicle water-depth limits prevent access."
        )
    elif not has_eligible:
        no_safe_route_notice = (
            "No available rescue unit meets all eligibility requirements (route feasibility "
            "and stranded headcount capacity). Human coordinator review required."
        )

    return api_success(
        data={
            "sos_id": sos.id,
            "location": sos.location_name,
            "latitude": sos.latitude,
            "longitude": sos.longitude,
            "stranded_count": sos.stranded_count,
            "sos_status": sos.status,
            "priority_score": sos.priority_score,
            "available_units_checked": sum(1 for r in recommendations if r.get("unit_available")),
            "eligible_units_count": eligible_count,
            "has_eligible_unit": has_eligible,
            "has_valid_route": has_valid_route,
            "no_safe_route_notice": no_safe_route_notice,
            "recommendations": recommendations,
            "unavailable_units": unavailable_units,
            "safety_notice": SAFETY_NOTICE,
        },
        message="Route recommendations calculated successfully.",
    )


def serialize_unit(unit, active_assignment=None, open_proposals_count=0):
    return {
        "id": unit.id,
        "name": unit.name,
        "unit_type": unit.unit_type,
        "latitude": unit.latitude,
        "longitude": unit.longitude,
        "capacity": unit.capacity,
        "max_depth_cm": unit.max_depth_cm,
        "status": unit.status,
        "is_active": unit.is_active,
        "is_available": unit.is_active and unit.status == RescueUnit.Status.AVAILABLE,
        "has_active_assignment": active_assignment is not None,
        "open_proposals_count": open_proposals_count,
        "current_assignment": (
            {
                "id": active_assignment.id,
                "status": active_assignment.status,
                "sos_id": active_assignment.sos_request_id,
                "sos_location": active_assignment.sos_request.location_name,
                "sos_stranded_count": active_assignment.sos_request.stranded_count,
                "max_route_depth_cm": active_assignment.max_route_depth_cm,
            }
            if active_assignment
            else None
        ),
    }


@require_roles(ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def rescue_units_list(request):
    """
    GET  /api/units/ - List rescue units with filters & active assignment info.
    POST /api/units/ - Create a new rescue unit (Administrator only).
    """
    method_err = require_methods(request, ["GET", "POST"])
    if method_err:
        return method_err

    if request.method == "POST":
        if not is_admin_user(request.user):
            return api_error(
                "Administrator privileges are required to create rescue units.",
                status=403,
            )
        return _create_rescue_unit(request)

    active_assignments_prefetch = Prefetch(
        "assignments",
        queryset=Assignment.objects.filter(
            status__in=ACTIVE_ASSIGNMENT_STATUSES
        ).select_related("sos_request"),
        to_attr="current_active_assignments",
    )

    units = RescueUnit.objects.prefetch_related(active_assignments_prefetch).order_by("id")

    include_inactive_raw = request.GET.get("include_inactive", "").strip()
    is_active_raw = request.GET.get("is_active", "").strip()

    if include_inactive_raw or is_active_raw:
        if not is_admin_user(request.user):
            return api_error(
                "Administrator privileges are required to query inactive rescue units.",
                status=403,
            )
        if is_active_raw:
            parsed_active, err = parse_bool(is_active_raw, "is_active")
            if err:
                return api_error(err, status=400)
            units = units.filter(is_active=parsed_active)
        else:
            parsed_inc, err = parse_bool(include_inactive_raw, "include_inactive")
            if err:
                return api_error(err, status=400)
            if not parsed_inc:
                units = units.filter(is_active=True)
    else:
        units = units.filter(is_active=True)

    status = request.GET.get("status", "").strip().upper()
    if status:
        if status not in RescueUnit.Status.values:
            return api_error(
                "Invalid unit status.",
                status=400,
                details={"valid_values": list(RescueUnit.Status.values)},
            )
        units = units.filter(status=status)

    unit_type = request.GET.get("unit_type", "").strip().upper()
    if unit_type:
        if unit_type not in RescueUnit.UnitType.values:
            return api_error(
                "Invalid unit type.",
                status=400,
                details={"valid_values": list(RescueUnit.UnitType.values)},
            )
        units = units.filter(unit_type=unit_type)

    is_available = request.GET.get("is_available", "").strip()
    if is_available:
        parsed, err = parse_bool(is_available, "is_available")
        if err:
            return api_error(err, status=400)
        if parsed:
            units = units.filter(status=RescueUnit.Status.AVAILABLE)
        else:
            units = units.exclude(status=RescueUnit.Status.AVAILABLE)

    min_capacity = request.GET.get("min_capacity", "").strip()
    if min_capacity:
        parsed_cap, err = parse_int(min_capacity, "min_capacity", minimum=1)
        if err:
            return api_error(err, status=400)
        units = units.filter(capacity__gte=parsed_cap)

    search = request.GET.get("q", "").strip()
    if search:
        search_q = Q(name__icontains=search)
        if search.isdigit():
            search_q |= Q(id=int(search))
        units = units.filter(search_q)

    unit_list = list(units)
    proposal_counts = {}
    if unit_list:
        for row in (
            Assignment.objects.filter(
                rescue_unit_id__in=[u.id for u in unit_list],
                status=Assignment.Status.PROPOSED,
            )
            .values_list("rescue_unit_id", flat=True)
        ):
            proposal_counts[row] = proposal_counts.get(row, 0) + 1

    results = []
    for unit in unit_list:
        active_list = getattr(unit, "current_active_assignments", [])
        current_assignment = active_list[0] if active_list else None
        results.append(
            serialize_unit(
                unit,
                active_assignment=current_assignment,
                open_proposals_count=proposal_counts.get(unit.id, 0),
            )
        )

    return api_success(
        data={
            "total_count": len(results),
            "summary": {
                "available_count": sum(1 for u in results if u["status"] == RescueUnit.Status.AVAILABLE and u["is_active"]),
                "busy_count": sum(1 for u in results if u["status"] == RescueUnit.Status.BUSY and u["is_active"]),
                "offline_count": sum(1 for u in results if u["status"] == RescueUnit.Status.OFFLINE and u["is_active"]),
                "inactive_count": sum(1 for u in results if not u["is_active"]),
            },
            "units": results,
        },
        message="Rescue units retrieved successfully.",
    )


def _create_rescue_unit(request):
    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    name = str(data.get("name", "")).strip()
    if not name:
        return api_error("name is required.", status=400)

    unit_type = str(data.get("unit_type", "")).strip().upper()
    if unit_type not in RescueUnit.UnitType.values:
        return api_error(
            "Invalid unit_type.",
            status=400,
            details={"valid_values": list(RescueUnit.UnitType.values)},
        )

    latitude, err = parse_float(data.get("latitude"), "latitude", minimum=-90, maximum=90)
    if err:
        return api_error(err, status=400)

    longitude, err = parse_float(data.get("longitude"), "longitude", minimum=-180, maximum=180)
    if err:
        return api_error(err, status=400)

    capacity, err = parse_int(data.get("capacity"), "capacity", minimum=1, maximum=1000)
    if err:
        return api_error(err, status=400)

    if "max_depth_cm" in data and data.get("max_depth_cm") not in (None, ""):
        max_depth_cm, err = parse_float(data.get("max_depth_cm"), "max_depth_cm", minimum=0, maximum=5000)
        if err:
            return api_error(err, status=400)
    else:
        max_depth_cm = 30.0 if unit_type == RescueUnit.UnitType.TRUCK else None

    status = str(data.get("status", RescueUnit.Status.AVAILABLE)).strip().upper()
    if status not in (RescueUnit.Status.AVAILABLE, RescueUnit.Status.OFFLINE):
        return api_error(
            "New rescue units must start with status AVAILABLE or OFFLINE.",
            status=400,
        )

    is_active = True
    if "is_active" in data and data.get("is_active") not in (None, ""):
        is_active, err = parse_bool(data.get("is_active"), "is_active")
        if err:
            return api_error(err, status=400)

    with transaction.atomic():
        unit = RescueUnit.objects.create(
            name=name[:120],
            unit_type=unit_type,
            latitude=latitude,
            longitude=longitude,
            capacity=capacity,
            max_depth_cm=max_depth_cm,
            status=status,
            is_active=is_active,
        )
        AuditLog.objects.create(
            actor=request.user,
            action="UNIT_CREATED",
            object_type="RescueUnit",
            object_id=unit.id,
            message=f"Administrator created rescue unit '{unit.name}' ({unit.unit_type}).",
            metadata={
                "unit_type": unit.unit_type,
                "capacity": unit.capacity,
                "max_depth_cm": unit.max_depth_cm,
                "status": unit.status,
                "is_active": unit.is_active,
            },
        )

    return api_success(
        data={"unit": serialize_unit(unit)},
        message="Rescue unit created successfully.",
        status=201,
    )


@require_roles(ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def rescue_unit_detail(request, unit_id):
    """
    GET  /api/units/<unit_id>/ - Detailed rescue unit view.
    POST /api/units/<unit_id>/ - Update unit specs, status, or active flag (Administrator only).
    """
    method_err = require_methods(request, ["GET", "POST"])
    if method_err:
        return method_err

    if request.method == "POST":
        if not is_admin_user(request.user):
            return api_error(
                "Administrator privileges are required to modify rescue units.",
                status=403,
            )
        return _update_rescue_unit(request, unit_id)

    unit = get_object_or_404(RescueUnit, pk=unit_id)
    if not unit.is_active and not is_admin_user(request.user):
        return api_error("Rescue unit not found.", status=404)

    active_assignment = (
        Assignment.objects.filter(
            rescue_unit=unit,
            status__in=ACTIVE_ASSIGNMENT_STATUSES,
        )
        .select_related("sos_request", "assigned_by")
        .first()
    )
    open_proposals_count = Assignment.objects.filter(
        rescue_unit=unit,
        status=Assignment.Status.PROPOSED,
    ).count()

    detail = serialize_unit(
        unit,
        active_assignment=active_assignment,
        open_proposals_count=open_proposals_count,
    )
    if is_coordinator_user(request.user):
        detail["recent_assignments"] = [
            serialize_assignment(a)
            for a in unit.assignments.select_related(
                "sos_request", "rescue_unit", "recommended_unit", "assigned_by"
            ).order_by("-created_at")[:15]
        ]
    if is_dispatcher_user(request.user):
        detail["history"] = [
            {
                "id": log.id,
                "actor": log.actor.username if log.actor else "System",
                "action": log.action,
                "message": log.message,
                "metadata": log.metadata,
                "created_at": log.created_at.isoformat(),
            }
            for log in AuditLog.objects.filter(
                object_type="RescueUnit",
                object_id=unit.id,
            ).select_related("actor")[:20]
        ]

    return api_success(
        data={"unit": detail},
        message="Rescue unit details retrieved successfully.",
    )


def _update_rescue_unit(request, unit_id):
    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    with transaction.atomic():
        unit = get_object_or_404(RescueUnit.objects.select_for_update(), pk=unit_id)
        active_assignment = (
            Assignment.objects.select_for_update()
            .filter(rescue_unit=unit, status__in=ACTIVE_ASSIGNMENT_STATUSES)
            .select_related("sos_request")
            .first()
        )

        changes = {}

        if "name" in data:
            name = str(data.get("name") or "").strip()
            if not name:
                return api_error("name cannot be empty.", status=400)
            if name[:120] != unit.name:
                changes["name"] = {"from": unit.name, "to": name[:120]}
                unit.name = name[:120]

        if "unit_type" in data and data.get("unit_type") not in (None, ""):
            unit_type = str(data.get("unit_type")).strip().upper()
            if unit_type not in RescueUnit.UnitType.values:
                return api_error(
                    "Invalid unit_type.",
                    status=400,
                    details={"valid_values": list(RescueUnit.UnitType.values)},
                )
            if unit_type != unit.unit_type:
                if active_assignment:
                    return api_error(
                        f"Cannot change vehicle type while unit has active assignment #{active_assignment.id}.",
                        status=409,
                    )
                changes["unit_type"] = {"from": unit.unit_type, "to": unit_type}
                unit.unit_type = unit_type

        if "latitude" in data and data.get("latitude") not in (None, ""):
            lat, err = parse_float(data.get("latitude"), "latitude", minimum=-90, maximum=90)
            if err:
                return api_error(err, status=400)
            if lat != unit.latitude:
                changes["latitude"] = {"from": unit.latitude, "to": lat}
                unit.latitude = lat

        if "longitude" in data and data.get("longitude") not in (None, ""):
            lon, err = parse_float(data.get("longitude"), "longitude", minimum=-180, maximum=180)
            if err:
                return api_error(err, status=400)
            if lon != unit.longitude:
                changes["longitude"] = {"from": unit.longitude, "to": lon}
                unit.longitude = lon

        if "capacity" in data and data.get("capacity") not in (None, ""):
            cap, err = parse_int(data.get("capacity"), "capacity", minimum=1, maximum=1000)
            if err:
                return api_error(err, status=400)
            if active_assignment and cap < active_assignment.sos_request.stranded_count:
                return api_error(
                    f"Cannot reduce capacity below active SOS #{active_assignment.sos_request_id} stranded count "
                    f"({active_assignment.sos_request.stranded_count}).",
                    status=400,
                )
            if cap != unit.capacity:
                changes["capacity"] = {"from": unit.capacity, "to": cap}
                unit.capacity = cap

        if "max_depth_cm" in data:
            raw_depth = data.get("max_depth_cm")
            if raw_depth in (None, ""):
                new_depth = None
            else:
                new_depth, err = parse_float(raw_depth, "max_depth_cm", minimum=0, maximum=5000)
                if err:
                    return api_error(err, status=400)
                if (
                    active_assignment
                    and active_assignment.max_route_depth_cm is not None
                    and new_depth < active_assignment.max_route_depth_cm
                ):
                    return api_error(
                        f"Cannot reduce max water depth below active assignment #{active_assignment.id} "
                        f"route max depth ({active_assignment.max_route_depth_cm} cm).",
                        status=400,
                    )
            if new_depth != unit.max_depth_cm:
                changes["max_depth_cm"] = {"from": unit.max_depth_cm, "to": new_depth}
                unit.max_depth_cm = new_depth

        if "is_active" in data and data.get("is_active") not in (None, ""):
            new_active, err = parse_bool(data.get("is_active"), "is_active")
            if err:
                return api_error(err, status=400)
            if not new_active and active_assignment:
                return api_error(
                    f"Cannot deactivate unit while active assignment #{active_assignment.id} is {active_assignment.status}.",
                    status=409,
                )
            if new_active != unit.is_active:
                changes["is_active"] = {"from": unit.is_active, "to": new_active}
                unit.is_active = new_active

        if "status" in data and data.get("status") not in (None, ""):
            new_status = str(data.get("status")).strip().upper()
            if new_status not in RescueUnit.Status.values:
                return api_error(
                    "Invalid unit status.",
                    status=400,
                    details={"valid_values": list(RescueUnit.Status.values)},
                )
            if new_status != unit.status:
                if active_assignment and new_status != RescueUnit.Status.BUSY:
                    return api_error(
                        f"Cannot set status to {new_status} while unit has active assignment #{active_assignment.id} "
                        f"({active_assignment.status}). Complete or cancel the assignment first.",
                        status=409,
                    )
                if new_status == RescueUnit.Status.BUSY and not active_assignment:
                    return api_error(
                        "Cannot manually set status to BUSY without an active confirmed or in-progress assignment.",
                        status=400,
                    )
                changes["status"] = {"from": unit.status, "to": new_status}
                unit.status = new_status

        unit.save()

        if changes:
            AuditLog.objects.create(
                actor=request.user,
                action="UNIT_UPDATED",
                object_type="RescueUnit",
                object_id=unit.id,
                message=f"Administrator updated rescue unit '{unit.name}'.",
                metadata={"changes": changes},
            )

        open_proposals_count = Assignment.objects.filter(
            rescue_unit=unit,
            status=Assignment.Status.PROPOSED,
        ).count()

    return api_success(
        data={
            "unit": serialize_unit(
                unit,
                active_assignment=active_assignment,
                open_proposals_count=open_proposals_count,
            )
        },
        message="Rescue unit updated successfully.",
    )


@require_roles(ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def create_assignment(request, sos_id):
    """
    POST /api/sos/<sos_id>/assign/
    Creates a proposed assignment after validating eligibility, capacity,
    route availability, duplicate prevention, and optional override reason.
    """
    method_err = require_methods(request, ["POST"])
    if method_err:
        return method_err

    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    unit_id = data.get("unit_id")
    if unit_id in (None, ""):
        return api_error("unit_id is required.", status=400)
    unit_id, err = parse_int(unit_id, "unit_id", minimum=1)
    if err:
        return api_error(err, status=400)

    override_note = str(data.get("override_note", "")).strip()
    override_reason = str(data.get("override_reason", "")).strip()

    with transaction.atomic():
        sos = get_object_or_404(SOSRequest.objects.select_for_update(), pk=sos_id)
        unit = get_object_or_404(
            RescueUnit.objects.select_for_update(),
            pk=unit_id,
            is_active=True,
        )

        if sos.status not in (SOSRequest.Status.PENDING, SOSRequest.Status.VERIFIED):
            return api_error(
                f"SOS request with status '{sos.status}' is not eligible for assignment proposal.",
                status=400,
            )

        if unit.status != RescueUnit.Status.AVAILABLE:
            return api_error("Selected rescue unit is not available.", status=400)

        if unit.capacity < sos.stranded_count:
            return api_error(
                "Rescue unit capacity is insufficient.",
                status=400,
                details={
                    "required_capacity": sos.stranded_count,
                    "unit_capacity": unit.capacity,
                },
            )

        if Assignment.objects.filter(
            sos_request=sos,
            status__in=OPEN_ASSIGNMENT_STATUSES,
        ).exists():
            return api_error(
                "This SOS request already has a proposed or active assignment.",
                status=409,
            )

        if Assignment.objects.filter(
            rescue_unit=unit,
            status__in=OPEN_ASSIGNMENT_STATUSES,
        ).exists():
            return api_error(
                "Selected rescue unit already has a proposed or active assignment.",
                status=409,
            )

        recommendations = _evaluate_unit_recommendations(sos, active_units_only=True)
        eligible = [r for r in recommendations if r["overall_eligible"]]
        top_recommended_id = eligible[0]["unit_id"] if eligible else None
        recommended_unit = (
            RescueUnit.objects.filter(pk=top_recommended_id).first()
            if top_recommended_id
            else None
        )

        selected_rec = next(
            (r for r in recommendations if r["unit_id"] == unit.id),
            None,
        )
        if not selected_rec or not selected_rec.get("route_available"):
            return api_error(
                "No valid route is available.",
                status=400,
                details={"route_details": selected_rec or {}},
            )

        is_override = bool(top_recommended_id and top_recommended_id != unit.id)
        if is_override and not (override_reason or override_note):
            return api_error(
                "override_reason is required when selecting a different unit than the top recommendation.",
                status=400,
                details={
                    "recommended_unit_id": top_recommended_id,
                    "recommended_unit_name": recommended_unit.name if recommended_unit else None,
                },
            )

        assignment = Assignment.objects.create(
            sos_request=sos,
            rescue_unit=unit,
            recommended_unit=recommended_unit,
            assigned_by=request.user,
            status=Assignment.Status.PROPOSED,
            route_nodes=selected_rec["route_node_ids"],
            route_cost=selected_rec["risk_cost"],
            baseline_cost=selected_rec["baseline_distance_km"],
            max_route_depth_cm=selected_rec["max_water_depth_cm"],
            override_note=override_note,
            override_reason=override_reason or (override_note if is_override else ""),
        )

        AuditLog.objects.create(
            actor=request.user,
            action="ASSIGNMENT_PROPOSED",
            object_type="Assignment",
            object_id=assignment.id,
            message=(
                f"Proposed {unit.name} for SOS #{sos.id}. "
                + ("Human override recorded. " if is_override else "")
                + "Awaiting dispatcher confirmation."
            ),
            metadata={
                "sos_id": sos.id,
                "unit_id": unit.id,
                "recommended_unit_id": top_recommended_id,
                "is_override": is_override,
                "override_reason": assignment.override_reason,
                "route_cost": selected_rec["risk_cost"],
            },
        )

    return api_success(
        data={
            "assignment": serialize_assignment(assignment),
            "safety_notice": SAFETY_NOTICE,
        },
        message="Assignment proposed. Dispatcher confirmation required.",
        status=201,
    )


def _perform_confirm(assignment, sos, unit, user, override_note=None, override_reason=None):
    """Shared atomic confirmation logic for /confirm/ and /status/."""
    if sos.status not in (SOSRequest.Status.PENDING, SOSRequest.Status.VERIFIED):
        return None, api_error("SOS request is not eligible for assignment.", status=400)

    if not unit.is_active:
        return None, api_error("Rescue unit is inactive.", status=400)

    if unit.status != RescueUnit.Status.AVAILABLE:
        return None, api_error("Rescue unit is no longer available.", status=400)

    if unit.capacity < sos.stranded_count:
        return None, api_error("Rescue unit capacity is insufficient.", status=400)

    if Assignment.objects.filter(
        sos_request=sos,
        status__in=ACTIVE_ASSIGNMENT_STATUSES,
    ).exclude(pk=assignment.pk).exists():
        return None, api_error("SOS already has an active assignment.", status=409)

    if Assignment.objects.filter(
        rescue_unit=unit,
        status__in=ACTIVE_ASSIGNMENT_STATUSES,
    ).exclude(pk=assignment.pk).exists():
        return None, api_error("Rescue unit already has an active assignment.", status=409)

    route_result = recommend_route(unit, sos)
    if not route_result.get("success"):
        return None, api_error(
            "Route is no longer available.",
            status=409,
            details={"route_details": route_result},
        )

    assignment.status = Assignment.Status.CONFIRMED
    assignment.assigned_by = user
    assignment.route_nodes = route_result["route_node_ids"]
    assignment.route_cost = route_result["risk_cost"]
    assignment.baseline_cost = route_result["baseline_distance_km"]
    assignment.max_route_depth_cm = route_result["max_water_depth_cm"]
    if override_note is not None:
        assignment.override_note = override_note
    if override_reason is not None:
        assignment.override_reason = override_reason

    try:
        assignment.save()
    except IntegrityError:
        return None, api_error(
            "Conflicting active assignment detected.",
            status=409,
        )

    sos.status = SOSRequest.Status.ASSIGNED
    sos.save(update_fields=["status", "updated_at"])

    unit.status = RescueUnit.Status.BUSY
    unit.save(update_fields=["status"])

    AuditLog.objects.create(
        actor=user,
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
            "recommended_unit_id": assignment.recommended_unit_id,
            "dispatcher_id": user.id,
            "route_cost": route_result["risk_cost"],
            "override_reason": assignment.override_reason,
        },
    )
    return route_result, None


@require_roles(ROLE_DISPATCHER, ROLE_ADMIN)
def confirm_assignment(request, assignment_id):
    """
    POST /api/assignments/<id>/confirm/
    Confirms a proposed assignment after dispatcher authorization and revalidation.
    """
    method_err = require_methods(request, ["POST"])
    if method_err:
        return method_err

    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    override_note = (
        str(data["override_note"]).strip() if "override_note" in data and data["override_note"] is not None else None
    )
    override_reason = (
        str(data["override_reason"]).strip() if "override_reason" in data and data["override_reason"] is not None else None
    )

    with transaction.atomic():
        assignment = get_object_or_404(
            Assignment.objects.select_for_update(),
            pk=assignment_id,
        )

        if assignment.status != Assignment.Status.PROPOSED:
            return api_error("Only proposed assignments can be confirmed.", status=400)

        sos = SOSRequest.objects.select_for_update().get(pk=assignment.sos_request_id)
        unit = RescueUnit.objects.select_for_update().get(pk=assignment.rescue_unit_id)

        _, err_response = _perform_confirm(
            assignment,
            sos,
            unit,
            request.user,
            override_note=override_note,
            override_reason=override_reason,
        )
        if err_response:
            return err_response

    return api_success(
        data={
            "assignment": serialize_assignment(assignment),
            "sos_status": sos.status,
            "unit_status": unit.status,
            "safety_notice": SAFETY_NOTICE,
        },
        message="Assignment confirmed successfully.",
    )


@require_roles(ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def assignments_list(request):
    """
    GET /api/assignments/
    Filterable, paginated list of assignments.
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    queryset = Assignment.objects.select_related(
        "sos_request",
        "rescue_unit",
        "recommended_unit",
        "assigned_by",
    ).order_by("-created_at", "-id")

    status = request.GET.get("status", "").strip().upper()
    if status:
        if status not in Assignment.Status.values:
            return api_error(
                "Invalid assignment status.",
                status=400,
                details={"valid_values": list(Assignment.Status.values)},
            )
        queryset = queryset.filter(status=status)

    unit_id = request.GET.get("unit_id", "").strip()
    if unit_id:
        parsed_unit_id, err = parse_int(unit_id, "unit_id", minimum=1)
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(rescue_unit_id=parsed_unit_id)

    sos_id = request.GET.get("sos_id", "").strip()
    if sos_id:
        parsed_sos_id, err = parse_int(sos_id, "sos_id", minimum=1)
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(sos_request_id=parsed_sos_id)

    single_date = request.GET.get("date", "").strip()
    if single_date:
        start_dt, err = parse_date_param(single_date, end_of_day=False)
        if err:
            return api_error(err, status=400)
        end_dt, _ = parse_date_param(single_date, end_of_day=True)
        queryset = queryset.filter(created_at__gte=start_dt, created_at__lte=end_dt)

    date_from = request.GET.get("date_from", "").strip()
    if date_from:
        start_dt, err = parse_date_param(date_from, end_of_day=False)
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(created_at__gte=start_dt)

    date_to = request.GET.get("date_to", "").strip()
    if date_to:
        end_dt, err = parse_date_param(date_to, end_of_day=True)
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(created_at__lte=end_dt)

    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(sos_request__location_name__icontains=search)
            | Q(rescue_unit__name__icontains=search)
            | Q(override_reason__icontains=search)
        )

    items, pagination, err_resp = paginate_queryset(queryset, request, default_limit=20)
    if err_resp:
        return err_resp

    return api_success(
        data={
            **pagination,
            "results": [serialize_assignment(item) for item in items],
            "safety_notice": SAFETY_NOTICE,
        },
        message="Assignments retrieved successfully.",
    )


@require_roles(ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def assignment_detail(request, assignment_id):
    """
    GET /api/assignments/<id>/
    Detailed assignment record including route coordinates and SOS/unit info.
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    assignment = get_object_or_404(
        Assignment.objects.select_related(
            "sos_request",
            "rescue_unit",
            "recommended_unit",
            "assigned_by",
        ),
        pk=assignment_id,
    )

    detail = serialize_assignment(assignment, include_route_coords=True)
    detail["sos"] = serialize_sos_summary(assignment.sos_request, request.user)
    detail["unit"] = {
        "id": assignment.rescue_unit.id,
        "name": assignment.rescue_unit.name,
        "unit_type": assignment.rescue_unit.unit_type,
        "capacity": assignment.rescue_unit.capacity,
        "max_depth_cm": assignment.rescue_unit.max_depth_cm,
        "status": assignment.rescue_unit.status,
        "latitude": assignment.rescue_unit.latitude,
        "longitude": assignment.rescue_unit.longitude,
    }
    detail["history"] = [
        {
            "id": log.id,
            "actor": log.actor.username if log.actor else None,
            "action": log.action,
            "message": log.message,
            "metadata": log.metadata,
            "created_at": log.created_at.isoformat(),
        }
        for log in AuditLog.objects.filter(
            object_type="Assignment",
            object_id=assignment.id,
        ).select_related("actor")[:25]
    ]

    return api_success(
        data={"assignment": detail, "safety_notice": SAFETY_NOTICE},
        message="Assignment details retrieved successfully.",
    )


@require_roles(ROLE_DISPATCHER, ROLE_ADMIN)
def update_assignment_status(request, assignment_id):
    """
    POST /api/assignments/<id>/status/
    Transitions an assignment through its valid lifecycle states while
    synchronizing SOS and rescue unit statuses and recording an AuditLog entry.
    """
    method_err = require_methods(request, ["POST"])
    if method_err:
        return method_err

    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    target_status = str(data.get("status", "")).strip().upper()
    if target_status not in Assignment.Status.values:
        return api_error(
            "Invalid assignment status.",
            status=400,
            details={"valid_values": list(Assignment.Status.values)},
        )

    note = str(
        data.get("cancellation_reason")
        or data.get("reason")
        or data.get("note")
        or data.get("override_note")
        or ""
    ).strip()

    with transaction.atomic():
        assignment = get_object_or_404(
            Assignment.objects.select_for_update(),
            pk=assignment_id,
        )
        sos = SOSRequest.objects.select_for_update().get(pk=assignment.sos_request_id)
        unit = RescueUnit.objects.select_for_update().get(pk=assignment.rescue_unit_id)

        old_status = assignment.status
        allowed = ALLOWED_ASSIGNMENT_TRANSITIONS.get(old_status, [])
        if target_status not in allowed:
            return api_error(
                f"Invalid status transition from '{old_status}' to '{target_status}'.",
                status=400,
                details={"allowed_transitions": allowed},
            )

        if (
            target_status == Assignment.Status.CANCELLED
            and old_status == Assignment.Status.IN_PROGRESS
            and not note
        ):
            return api_error(
                "A cancellation reason is required to cancel an in-progress assignment.",
                status=400,
            )

        if old_status == Assignment.Status.PROPOSED and target_status == Assignment.Status.CONFIRMED:
            _, err_response = _perform_confirm(
                assignment,
                sos,
                unit,
                request.user,
                override_note=note or None,
            )
            if err_response:
                return err_response
        else:
            assignment.status = target_status
            if note:
                formatted_note = (
                    f"[Cancelled: {note}]"
                    if target_status == Assignment.Status.CANCELLED
                    else note
                )
                assignment.override_note = (
                    f"{assignment.override_note}\n{formatted_note}".strip()
                    if assignment.override_note
                    else formatted_note
                )
            try:
                assignment.save()
            except IntegrityError:
                return api_error(
                    "Conflicting active assignment detected.",
                    status=409,
                )

            if target_status == Assignment.Status.IN_PROGRESS:
                sos.status = SOSRequest.Status.ASSIGNED
                sos.save(update_fields=["status", "updated_at"])
                unit.status = RescueUnit.Status.BUSY
                unit.save(update_fields=["status"])

            elif target_status == Assignment.Status.COMPLETED:
                sos.status = SOSRequest.Status.RESOLVED
                sos.save(update_fields=["status", "updated_at"])
                other_active = Assignment.objects.filter(
                    rescue_unit=unit,
                    status__in=ACTIVE_ASSIGNMENT_STATUSES,
                ).exclude(pk=assignment.pk).exists()
                if not other_active and unit.status != RescueUnit.Status.OFFLINE:
                    unit.status = RescueUnit.Status.AVAILABLE
                    unit.save(update_fields=["status"])

            elif target_status == Assignment.Status.CANCELLED:
                other_sos_active = Assignment.objects.filter(
                    sos_request=sos,
                    status__in=ACTIVE_ASSIGNMENT_STATUSES,
                ).exclude(pk=assignment.pk).exists()
                if not other_sos_active and sos.status == SOSRequest.Status.ASSIGNED:
                    sos.status = (
                        SOSRequest.Status.VERIFIED
                        if sos.is_verified
                        else SOSRequest.Status.PENDING
                    )
                    sos.save(update_fields=["status", "updated_at"])

                other_unit_active = Assignment.objects.filter(
                    rescue_unit=unit,
                    status__in=ACTIVE_ASSIGNMENT_STATUSES,
                ).exclude(pk=assignment.pk).exists()
                if not other_unit_active and unit.status != RescueUnit.Status.OFFLINE:
                    unit.status = RescueUnit.Status.AVAILABLE
                    unit.save(update_fields=["status"])

            AuditLog.objects.create(
                actor=request.user,
                action="ASSIGNMENT_STATUS_CHANGED",
                object_type="Assignment",
                object_id=assignment.id,
                message=(
                    f"Assignment #{assignment.id} transitioned from {old_status} "
                    f"to {target_status} by {request.user.username}."
                ),
                metadata={
                    "sos_id": sos.id,
                    "unit_id": unit.id,
                    "from_status": old_status,
                    "to_status": target_status,
                    "note": note,
                    "cancellation_reason": note if target_status == Assignment.Status.CANCELLED else "",
                },
            )

    return api_success(
        data={
            "assignment": serialize_assignment(assignment),
            "sos_status": sos.status,
            "unit_status": unit.status,
            "safety_notice": SAFETY_NOTICE,
        },
        message=f"Assignment status updated to {assignment.status}.",
    )
