from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Avg, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie

from dispatch.models import (
    Assignment,
    AuditLog,
    FieldReport,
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
    ALL_ROLES,
    ROLE_ADMIN,
    ROLE_COORDINATOR,
    ROLE_DISPATCHER,
    ROLE_VOLUNTEER,
    is_coordinator_user,
    require_auth,
    require_roles,
    serialize_user,
)


User = get_user_model()


# ---------------------------------------------------------------------------
# AUTHENTICATION
# ---------------------------------------------------------------------------

@ensure_csrf_cookie
def auth_csrf(request):
    """GET /api/auth/csrf/ - Ensure CSRF cookie is issued."""
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err
    return api_success(data={"csrf_ready": True}, message="CSRF cookie set.")


def auth_login(request):
    """POST /api/auth/login/ - Authenticate using username or email + password."""
    method_err = require_methods(request, ["POST"])
    if method_err:
        return method_err

    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    identifier = str(data.get("username") or data.get("email") or "").strip()
    password = data.get("password") or ""

    if not identifier or not password:
        return api_error("Username/email and password are required.", status=400)

    username = identifier
    if "@" in identifier:
        matched = User.objects.filter(email__iexact=identifier).first()
        if matched:
            username = matched.username

    user = authenticate(request, username=username, password=password)
    if user is None:
        return api_error("Invalid credentials.", status=401)
    if not user.is_active:
        return api_error("This account is inactive.", status=403)

    login(request, user)

    AuditLog.objects.create(
        actor=user,
        action="USER_LOGIN",
        object_type="User",
        object_id=user.id,
        message=f"User '{user.username}' signed in.",
    )

    return api_success(
        data={"user": serialize_user(user)},
        message="Login successful.",
    )


def auth_logout(request):
    """POST /api/auth/logout/ - Sign out current session."""
    method_err = require_methods(request, ["POST"])
    if method_err:
        return method_err

    if request.user.is_authenticated:
        AuditLog.objects.create(
            actor=request.user,
            action="USER_LOGOUT",
            object_type="User",
            object_id=request.user.id,
            message=f"User '{request.user.username}' signed out.",
        )
    logout(request)
    return api_success(data={"logged_out": True}, message="Logged out successfully.")


@require_auth
def auth_me(request):
    """GET /api/auth/me/ - Return the authenticated user profile and roles."""
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    return api_success(
        data={"user": serialize_user(request.user)},
        message="Current user retrieved successfully.",
    )


# ---------------------------------------------------------------------------
# AUDIT LOGS (READ-ONLY)
# ---------------------------------------------------------------------------

@require_roles(ROLE_DISPATCHER, ROLE_ADMIN)
def audit_logs_list(request):
    """
    GET /api/audit-logs/
    Read-only, paginated audit log stream with filters.
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    queryset = AuditLog.objects.select_related("actor").order_by("-created_at", "-id")

    action = request.GET.get("action", "").strip()
    if action:
        queryset = queryset.filter(action__iexact=action)

    actor = request.GET.get("actor", "").strip()
    if actor:
        if actor.isdigit():
            queryset = queryset.filter(actor_id=int(actor))
        else:
            queryset = queryset.filter(actor__username__icontains=actor)

    object_type = request.GET.get("object_type", "").strip()
    if object_type:
        queryset = queryset.filter(object_type__iexact=object_type)

    object_id = request.GET.get("object_id", "").strip()
    if object_id:
        parsed_oid, err = parse_int(object_id, "object_id", minimum=1)
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(object_id=parsed_oid)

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
            Q(message__icontains=search)
            | Q(action__icontains=search)
            | Q(object_type__icontains=search)
        )

    items, pagination, err_resp = paginate_queryset(queryset, request, default_limit=25)
    if err_resp:
        return err_resp

    distinct_actions = list(
        AuditLog.objects.order_by("action").values_list("action", flat=True).distinct()
    )
    distinct_object_types = list(
        AuditLog.objects.order_by("object_type").values_list("object_type", flat=True).distinct()
    )

    results = [
        {
            "id": log.id,
            "actor_id": log.actor_id,
            "actor": log.actor.username if log.actor else "System",
            "action": log.action,
            "object_type": log.object_type,
            "object_id": log.object_id,
            "message": log.message,
            "metadata": log.metadata,
            "created_at": log.created_at.isoformat(),
        }
        for log in items
    ]

    return api_success(
        data={
            **pagination,
            "available_actions": distinct_actions,
            "available_object_types": distinct_object_types,
            "results": results,
        },
        message="Audit logs retrieved successfully.",
    )


# ---------------------------------------------------------------------------
# MAP DATA (SYNTHETIC GIS LAYER)
# ---------------------------------------------------------------------------

@require_roles(ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def map_data(request):
    """
    GET /api/map/
    Returns synthetic road nodes, edges, active hazards, rescue units,
    and SOS marker summaries (without reporter phone numbers).
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    nodes = [
        {
            "id": node.id,
            "name": node.name,
            "latitude": node.latitude,
            "longitude": node.longitude,
        }
        for node in RoadNode.objects.all().order_by("id")
    ]

    edges = [
        {
            "id": edge.id,
            "from_node_id": edge.from_node_id,
            "to_node_id": edge.to_node_id,
            "from_lat": edge.from_node.latitude,
            "from_lon": edge.from_node.longitude,
            "to_lat": edge.to_node.latitude,
            "to_lon": edge.to_node.longitude,
            "distance_km": edge.distance_km,
            "water_depth_cm": edge.water_depth_cm,
            "is_blocked": edge.is_blocked,
            "is_active": edge.is_active,
            "road_type": edge.road_type,
        }
        for edge in RoadEdge.objects.select_related("from_node", "to_node").order_by("id")
    ]

    hazards = [
        {
            "id": h.id,
            "name": h.name,
            "hazard_type": h.hazard_type,
            "latitude": h.latitude,
            "longitude": h.longitude,
            "severity": h.severity,
            "water_depth_cm": h.water_depth_cm,
            "radius_m": h.radius_m,
            "description": h.description,
            "is_active": h.is_active,
        }
        for h in Hazard.objects.filter(is_active=True).order_by("id")
    ]

    active_assignments_prefetch = Prefetch(
        "assignments",
        queryset=Assignment.objects.filter(
            status__in=[Assignment.Status.CONFIRMED, Assignment.Status.IN_PROGRESS]
        ).select_related("sos_request"),
        to_attr="current_active_assignments",
    )

    units = []
    for u in RescueUnit.objects.filter(is_active=True).prefetch_related(
        active_assignments_prefetch
    ).order_by("id"):
        active_list = getattr(u, "current_active_assignments", [])
        active_assignment = active_list[0] if active_list else None
        units.append({
            "id": u.id,
            "name": u.name,
            "unit_type": u.unit_type,
            "latitude": u.latitude,
            "longitude": u.longitude,
            "capacity": u.capacity,
            "max_depth_cm": u.max_depth_cm,
            "status": u.status,
            "is_available": u.status == RescueUnit.Status.AVAILABLE,
            "current_assignment": (
                {
                    "id": active_assignment.id,
                    "status": active_assignment.status,
                    "sos_id": active_assignment.sos_request_id,
                    "sos_location": active_assignment.sos_request.location_name,
                }
                if active_assignment
                else None
            ),
        })

    sos_markers = [
        {
            "id": s.id,
            "location_name": s.location_name,
            "latitude": s.latitude,
            "longitude": s.longitude,
            "stranded_count": s.stranded_count,
            "children_count": s.children_count,
            "elderly_count": s.elderly_count,
            "disabled_count": s.disabled_count,
            "urgency": s.urgency,
            "medical_urgency": s.medical_urgency,
            "flood_severity": s.flood_severity,
            "status": s.status,
            "is_verified": s.is_verified,
            "confidence_score": s.confidence_score,
            "priority_score": s.priority_score,
            "validation_flags": s.validation_flags,
            "reported_at": s.reported_at.isoformat() if s.reported_at else None,
        }
        for s in SOSRequest.objects.all().order_by("-priority_score", "id")
    ]

    return api_success(
        data={
            "is_synthetic_demo": True,
            "can_generate_routes": is_coordinator_user(request.user),
            "nodes": nodes,
            "edges": edges,
            "hazards": hazards,
            "units": units,
            "sos_requests": sos_markers,
            "safety_notice": SAFETY_NOTICE,
        },
        message="Map data retrieved successfully.",
    )


# ---------------------------------------------------------------------------
# VOLUNTEER FIELD REPORTS
# ---------------------------------------------------------------------------

@require_roles(ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def field_reports(request):
    """
    GET  /api/field-reports/ - List historical field reports.
    POST /api/field-reports/ - Submit a new field observation.
    """
    method_err = require_methods(request, ["GET", "POST"])
    if method_err:
        return method_err

    if request.method == "POST":
        data, err_resp = parse_json_body(request)
        if err_resp:
            return err_resp

        location_name = str(data.get("location_name", "")).strip()
        if not location_name:
            return api_error("location_name is required.", status=400)

        report_type = str(
            data.get("report_type", FieldReport.ReportType.GENERAL)
        ).strip().upper()
        if report_type not in FieldReport.ReportType.values:
            return api_error(
                "Invalid report_type.",
                status=400,
                details={"valid_values": list(FieldReport.ReportType.values)},
            )

        sos_obj = None
        if data.get("sos_id") not in (None, ""):
            sos_id, err = parse_int(data.get("sos_id"), "sos_id", minimum=1)
            if err:
                return api_error(err, status=400)
            sos_obj = get_object_or_404(SOSRequest, pk=sos_id)

        latitude = None
        if data.get("latitude") not in (None, ""):
            latitude, err = parse_float(data.get("latitude"), "latitude", minimum=-90, maximum=90)
            if err:
                return api_error(err, status=400)

        longitude = None
        if data.get("longitude") not in (None, ""):
            longitude, err = parse_float(data.get("longitude"), "longitude", minimum=-180, maximum=180)
            if err:
                return api_error(err, status=400)

        estimated_depth = None
        if data.get("estimated_water_depth_cm") not in (None, ""):
            estimated_depth, err = parse_float(
                data.get("estimated_water_depth_cm"),
                "estimated_water_depth_cm",
                minimum=0,
                maximum=1000,
            )
            if err:
                return api_error(err, status=400)

        stranded_update = None
        if data.get("stranded_count_update") not in (None, ""):
            stranded_update, err = parse_int(
                data.get("stranded_count_update"),
                "stranded_count_update",
                minimum=0,
                maximum=10000,
            )
            if err:
                return api_error(err, status=400)

        road_blocked = False
        if "road_blocked" in data and data.get("road_blocked") not in (None, ""):
            road_blocked, err = parse_bool(data.get("road_blocked"), "road_blocked")
            if err:
                return api_error(err, status=400)

        notes = str(data.get("notes", "")).strip()

        report = FieldReport.objects.create(
            sos_request=sos_obj,
            submitted_by=request.user,
            report_type=report_type,
            location_name=location_name[:255],
            latitude=latitude,
            longitude=longitude,
            estimated_water_depth_cm=estimated_depth,
            stranded_count_update=stranded_update,
            road_blocked=road_blocked,
            notes=notes,
        )

        AuditLog.objects.create(
            actor=request.user,
            action="FIELD_REPORT_SUBMITTED",
            object_type="FieldReport",
            object_id=report.id,
            message=f"Field report ({report.report_type}) submitted for {report.location_name}.",
            metadata={
                "sos_id": report.sos_request_id,
                "road_blocked": report.road_blocked,
                "estimated_water_depth_cm": report.estimated_water_depth_cm,
            },
        )

        return api_success(
            data={
                "field_report": {
                    "id": report.id,
                    "sos_id": report.sos_request_id,
                    "report_type": report.report_type,
                    "location_name": report.location_name,
                    "latitude": report.latitude,
                    "longitude": report.longitude,
                    "estimated_water_depth_cm": report.estimated_water_depth_cm,
                    "stranded_count_update": report.stranded_count_update,
                    "road_blocked": report.road_blocked,
                    "notes": report.notes,
                    "submitted_by": request.user.username,
                    "created_at": report.created_at.isoformat(),
                }
            },
            message="Field report submitted successfully.",
            status=201,
        )

    queryset = FieldReport.objects.select_related("sos_request", "submitted_by").order_by(
        "-created_at", "-id"
    )

    report_type = request.GET.get("report_type", "").strip().upper()
    if report_type:
        if report_type not in FieldReport.ReportType.values:
            return api_error(
                "Invalid report_type.",
                status=400,
                details={"valid_values": list(FieldReport.ReportType.values)},
            )
        queryset = queryset.filter(report_type=report_type)

    sos_id = request.GET.get("sos_id", "").strip()
    if sos_id:
        parsed_sos_id, err = parse_int(sos_id, "sos_id", minimum=1)
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(sos_request_id=parsed_sos_id)

    road_blocked = request.GET.get("road_blocked", "").strip()
    if road_blocked:
        parsed, err = parse_bool(road_blocked, "road_blocked")
        if err:
            return api_error(err, status=400)
        queryset = queryset.filter(road_blocked=parsed)

    search = request.GET.get("q", "").strip()
    if search:
        queryset = queryset.filter(
            Q(location_name__icontains=search)
            | Q(notes__icontains=search)
            | Q(submitted_by__username__icontains=search)
        )

    items, pagination, err_resp = paginate_queryset(queryset, request, default_limit=20)
    if err_resp:
        return err_resp

    results = [
        {
            "id": fr.id,
            "sos_id": fr.sos_request_id,
            "sos_location": fr.sos_request.location_name if fr.sos_request else None,
            "report_type": fr.report_type,
            "location_name": fr.location_name,
            "latitude": fr.latitude,
            "longitude": fr.longitude,
            "estimated_water_depth_cm": fr.estimated_water_depth_cm,
            "stranded_count_update": fr.stranded_count_update,
            "road_blocked": fr.road_blocked,
            "notes": fr.notes,
            "submitted_by": fr.submitted_by.username if fr.submitted_by else None,
            "created_at": fr.created_at.isoformat(),
        }
        for fr in items
    ]

    return api_success(
        data={**pagination, "results": results},
        message="Field reports retrieved successfully.",
    )


# ---------------------------------------------------------------------------
# ANALYTICS SUMMARY (LIVE DB DATA)
# ---------------------------------------------------------------------------

@require_roles(ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN)
def analytics_summary(request):
    """
    GET /api/analytics/
    Live aggregated metrics computed from the database (marked synthetic demo).
    """
    method_err = require_methods(request, ["GET"])
    if method_err:
        return method_err

    sos_qs = SOSRequest.objects.all()
    units_qs = RescueUnit.objects.filter(is_active=True)
    assignments_qs = Assignment.objects.all()

    total_sos = sos_qs.count()
    critical_sos = sos_qs.filter(
        Q(priority_score__gte=75) | Q(urgency=SOSRequest.Urgency.CRITICAL)
    ).count()

    status_counts = {
        status: sos_qs.filter(status=status).count()
        for status in SOSRequest.Status.values
    }
    severity_counts = {
        sev: sos_qs.filter(flood_severity=sev).count()
        for sev in SOSRequest.FloodSeverity.values
    }

    priority_distribution = {
        "critical_75_100": sos_qs.filter(priority_score__gte=75).count(),
        "high_55_74": sos_qs.filter(priority_score__gte=55, priority_score__lt=75).count(),
        "medium_35_54": sos_qs.filter(priority_score__gte=35, priority_score__lt=55).count(),
        "low_0_34": sos_qs.filter(priority_score__lt=35).count(),
    }

    flag_counts = {}
    now = timezone.now()
    wait_hours_samples = []
    age_buckets = {
        "under_1h": 0,
        "1h_to_3h": 0,
        "3h_to_6h": 0,
        "6h_to_12h": 0,
        "over_12h": 0,
    }
    daily_counts = {}
    for sos in sos_qs.only("validation_flags", "reported_at", "status"):
        for flag in (sos.validation_flags or []):
            flag_counts[flag] = flag_counts.get(flag, 0) + 1
        if sos.reported_at:
            age_hours = max((now - sos.reported_at).total_seconds() / 3600.0, 0.0)
            if sos.status != SOSRequest.Status.RESOLVED:
                wait_hours_samples.append(age_hours)
            if age_hours < 1:
                age_buckets["under_1h"] += 1
            elif age_hours < 3:
                age_buckets["1h_to_3h"] += 1
            elif age_hours < 6:
                age_buckets["3h_to_6h"] += 1
            elif age_hours <= 12:
                age_buckets["6h_to_12h"] += 1
            else:
                age_buckets["over_12h"] += 1
            local_day = timezone.localtime(sos.reported_at).date().isoformat()
            daily_counts[local_day] = daily_counts.get(local_day, 0) + 1

    sos_trends = {
        "by_age_bucket": [
            {"key": "under_1h", "label": "< 1 hour ago", "count": age_buckets["under_1h"]},
            {"key": "1h_to_3h", "label": "1–3 hours ago", "count": age_buckets["1h_to_3h"]},
            {"key": "3h_to_6h", "label": "3–6 hours ago", "count": age_buckets["3h_to_6h"]},
            {"key": "6h_to_12h", "label": "6–12 hours ago", "count": age_buckets["6h_to_12h"]},
            {"key": "over_12h", "label": "> 12 hours ago", "count": age_buckets["over_12h"]},
        ],
        "by_date": [
            {"date": day, "count": daily_counts[day]}
            for day in sorted(daily_counts.keys())
        ],
    }

    avg_wait_hours = (
        round(sum(wait_hours_samples) / len(wait_hours_samples), 2)
        if wait_hours_samples
        else 0.0
    )

    total_units = units_qs.count()
    available_units = units_qs.filter(status=RescueUnit.Status.AVAILABLE).count()
    busy_units = units_qs.filter(status=RescueUnit.Status.BUSY).count()
    offline_units = units_qs.filter(status=RescueUnit.Status.OFFLINE).count()
    unit_utilization_pct = (
        round((busy_units / total_units) * 100.0, 1) if total_units else 0.0
    )

    assignment_counts = {
        st: assignments_qs.filter(status=st).count()
        for st in Assignment.Status.values
    }
    active_assignments = (
        assignment_counts[Assignment.Status.CONFIRMED]
        + assignment_counts[Assignment.Status.IN_PROGRESS]
    )
    completed_assignments = assignment_counts[Assignment.Status.COMPLETED]
    finalized_total = completed_assignments + assignment_counts[Assignment.Status.CANCELLED]
    completion_rate_pct = (
        round((completed_assignments / finalized_total) * 100.0, 1)
        if finalized_total
        else 0.0
    )

    recent_sos = [
        {
            "id": s.id,
            "location_name": s.location_name,
            "priority_score": s.priority_score,
            "status": s.status,
            "urgency": s.urgency,
            "flood_severity": s.flood_severity,
            "stranded_count": s.stranded_count,
            "reported_at": s.reported_at.isoformat() if s.reported_at else None,
        }
        for s in sos_qs.order_by("-reported_at", "-id")[:6]
    ]

    high_priority_sos = [
        {
            "id": s.id,
            "location_name": s.location_name,
            "priority_score": s.priority_score,
            "status": s.status,
            "urgency": s.urgency,
            "medical_urgency": s.medical_urgency,
            "stranded_count": s.stranded_count,
        }
        for s in sos_qs.exclude(status=SOSRequest.Status.RESOLVED).order_by(
            "-priority_score", "reported_at"
        )[:5]
    ]

    recent_activity = [
        {
            "id": log.id,
            "actor": log.actor.username if log.actor else "System",
            "action": log.action,
            "object_type": log.object_type,
            "object_id": log.object_id,
            "message": log.message,
            "created_at": log.created_at.isoformat(),
        }
        for log in AuditLog.objects.select_related("actor").order_by("-created_at")[:8]
    ]

    avg_priority = sos_qs.aggregate(avg=Avg("priority_score"))["avg"] or 0.0

    return api_success(
        data={
            "is_synthetic_demo": True,
            "summary": {
                "total_sos": total_sos,
                "critical_sos": critical_sos,
                "pending_sos": status_counts[SOSRequest.Status.PENDING],
                "verified_sos": status_counts[SOSRequest.Status.VERIFIED],
                "flagged_sos": status_counts[SOSRequest.Status.FLAGGED],
                "assigned_sos": status_counts[SOSRequest.Status.ASSIGNED],
                "resolved_sos": status_counts[SOSRequest.Status.RESOLVED],
                "average_priority_score": round(avg_priority, 2),
                "average_wait_hours": avg_wait_hours,
                "total_units": total_units,
                "available_units": available_units,
                "busy_units": busy_units,
                "offline_units": offline_units,
                "unit_utilization_pct": unit_utilization_pct,
                "active_assignments": active_assignments,
                "completed_assignments": completed_assignments,
                "completion_rate_pct": completion_rate_pct,
                "blocked_roads": RoadEdge.objects.filter(is_blocked=True, is_active=True).count(),
                "active_hazards": Hazard.objects.filter(is_active=True).count(),
                "field_reports_count": FieldReport.objects.count(),
            },
            "sos_status_distribution": status_counts,
            "priority_distribution": priority_distribution,
            "flood_severity_distribution": severity_counts,
            "flagged_distribution": flag_counts,
            "assignment_status_distribution": assignment_counts,
            "sos_trends": sos_trends,
            "high_priority_sos": high_priority_sos,
            "recent_sos": recent_sos,
            "recent_activity": recent_activity,
            "safety_notice": SAFETY_NOTICE,
        },
        message="Analytics summary retrieved successfully.",
    )


# ---------------------------------------------------------------------------
# ADMIN USER MANAGEMENT
# ---------------------------------------------------------------------------

@require_roles(ROLE_ADMIN)
def admin_users(request):
    """
    GET  /api/admin/users/ - List users and roles.
    POST /api/admin/users/ - Create a new user with role assignment.
    """
    method_err = require_methods(request, ["GET", "POST"])
    if method_err:
        return method_err

    if request.method == "GET":
        queryset = User.objects.prefetch_related("groups").order_by("id")

        role_filter = request.GET.get("role", "").strip()
        if role_filter:
            if role_filter not in ALL_ROLES:
                return api_error(
                    "Invalid role filter.",
                    status=400,
                    details={"valid_values": ALL_ROLES},
                )
            if role_filter == ROLE_ADMIN:
                queryset = queryset.filter(
                    Q(groups__name=ROLE_ADMIN) | Q(is_superuser=True)
                ).distinct()
            else:
                queryset = queryset.filter(groups__name=role_filter).distinct()

        active_filter = request.GET.get("is_active", "").strip()
        if active_filter:
            parsed_active, err = parse_bool(active_filter, "is_active")
            if err:
                return api_error(err, status=400)
            queryset = queryset.filter(is_active=parsed_active)

        search = request.GET.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search)
                | Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )
        items, pagination, err_resp = paginate_queryset(queryset, request, default_limit=25)
        if err_resp:
            return err_resp

        role_descriptions = {
            "Citizen": "Submit SOS reports and view own submitted reports (including own phone).",
            "Volunteer": "View SOS queue (phone redacted), read-only flood map & rescue units, submit/view field reports.",
            "Rescue Coordinator": "Review SOS & explanations, generate routes, view analytics, prepare assignment proposals.",
            "Dispatcher": "Confirm assignment proposals, manage mission transitions, view immutable audit logs.",
            "Administrator": "Full dispatcher capabilities plus user/role management and rescue unit configuration.",
        }

        return api_success(
            data={
                **pagination,
                "available_roles": ALL_ROLES,
                "role_descriptions": role_descriptions,
                "results": [serialize_user(u) for u in items],
            },
            message="Users retrieved successfully.",
        )

    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    username = str(data.get("username", "")).strip()
    email = str(data.get("email", "")).strip()
    password = data.get("password") or ""
    role_name = str(data.get("role", "")).strip()

    if not username or not password:
        return api_error("username and password are required.", status=400)
    if User.objects.filter(username__iexact=username).exists():
        return api_error("A user with this username already exists.", status=409)
    if role_name not in ALL_ROLES:
        return api_error(
            "Invalid role.",
            status=400,
            details={"valid_values": ALL_ROLES},
        )

    temp_user = User(username=username, email=email)
    try:
        validate_password(password, user=temp_user)
    except ValidationError as exc:
        return api_error(" ".join(exc.messages), status=400)

    with transaction.atomic():
        is_staff = role_name in (ROLE_DISPATCHER, ROLE_ADMIN)
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name=str(data.get("first_name", "")).strip(),
            last_name=str(data.get("last_name", "")).strip(),
            is_staff=is_staff,
            is_active=True,
        )
        group, _ = Group.objects.get_or_create(name=role_name)
        user.groups.set([group])

        AuditLog.objects.create(
            actor=request.user,
            action="USER_CREATED",
            object_type="User",
            object_id=user.id,
            message=f"Administrator created user '{user.username}' with role '{role_name}'.",
            metadata={"role": role_name},
        )

    return api_success(
        data={"user": serialize_user(user)},
        message="User created successfully.",
        status=201,
    )


@require_roles(ROLE_ADMIN)
def admin_user_detail(request, user_id):
    """
    POST /api/admin/users/<id>/ - Update role or active status of a user.
    """
    method_err = require_methods(request, ["POST"])
    if method_err:
        return method_err

    data, err_resp = parse_json_body(request)
    if err_resp:
        return err_resp

    target = get_object_or_404(User, pk=user_id)
    changes = {}

    with transaction.atomic():
        if "is_active" in data:
            parsed_active, err = parse_bool(data["is_active"], "is_active")
            if err:
                return api_error(err, status=400)
            if target.pk == request.user.pk and not parsed_active:
                return api_error("You cannot deactivate your own account.", status=400)
            target.is_active = parsed_active
            changes["is_active"] = parsed_active

        if "role" in data and data["role"] not in (None, ""):
            role_name = str(data["role"]).strip()
            if role_name not in ALL_ROLES:
                return api_error(
                    "Invalid role.",
                    status=400,
                    details={"valid_values": ALL_ROLES},
                )
            if target.pk == request.user.pk and role_name != ROLE_ADMIN:
                return api_error("You cannot remove your own Administrator role.", status=400)
            if target.is_superuser and role_name != ROLE_ADMIN:
                return api_error(
                    "Cannot downgrade a Django superuser from Administrator role.",
                    status=400,
                )
            group, _ = Group.objects.get_or_create(name=role_name)
            target.groups.set([group])
            target.is_staff = role_name in (ROLE_DISPATCHER, ROLE_ADMIN) or target.is_superuser
            changes["role"] = role_name

        if "email" in data and data["email"] is not None:
            target.email = str(data["email"]).strip()
            changes["email"] = target.email
        if "first_name" in data and data["first_name"] is not None:
            target.first_name = str(data["first_name"]).strip()
            changes["first_name"] = target.first_name
        if "last_name" in data and data["last_name"] is not None:
            target.last_name = str(data["last_name"]).strip()
            changes["last_name"] = target.last_name

        target.save()

        AuditLog.objects.create(
            actor=request.user,
            action="USER_UPDATED",
            object_type="User",
            object_id=target.id,
            message=f"Administrator updated user '{target.username}'.",
            metadata=changes,
        )

    return api_success(
        data={"user": serialize_user(target)},
        message="User updated successfully.",
    )
