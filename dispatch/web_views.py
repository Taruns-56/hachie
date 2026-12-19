from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_POST

from dispatch.models import Assignment, AuditLog, RescueUnit, SOSRequest
from dispatch.services.api import SAFETY_NOTICE
from dispatch.services.authz import (
    ROLE_ADMIN,
    ROLE_CITIZEN,
    ROLE_COORDINATOR,
    ROLE_DISPATCHER,
    ROLE_VOLUNTEER,
    get_primary_role,
    get_user_roles,
    is_admin_user,
    is_volunteer_user,
    serialize_user_permissions,
    user_has_any_role,
)


NAV_SPEC = [
    {
        "key": "dashboard",
        "label": "Overview",
        "url": "/dashboard/",
        "icon": "grid",
        "section": "Operations",
        "roles": {ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 4",
        "description": "Operational overview, priority distribution, and recent activity.",
    },
    {
        "key": "sos",
        "label": "SOS Requests",
        "url": "/sos/",
        "icon": "alert",
        "section": "Operations",
        "roles": {ROLE_CITIZEN, ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 4",
        "description": "Submit, search, validate, and review ranked SOS reports.",
    },
    {
        "key": "map",
        "label": "Live Flood Map",
        "url": "/map/",
        "icon": "map",
        "section": "Operations",
        "roles": {ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 5",
        "description": "Interactive Leaflet map showing roads, hazards, units, and routes.",
    },
    {
        "key": "units",
        "label": "Rescue Units",
        "url": "/units/",
        "icon": "boat",
        "section": "Dispatch",
        "roles": {ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 6",
        "description": "Active boats and trucks, depth limits, capacity, and availability.",
    },
    {
        "key": "assignments",
        "label": "Assignments",
        "url": "/assignments/",
        "icon": "route",
        "section": "Dispatch",
        "roles": {ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 6",
        "description": "Proposal review, dispatcher confirmation, overrides, and status tracking.",
    },
    {
        "key": "field-reports",
        "label": "Field Reports",
        "url": "/field-reports/",
        "icon": "clipboard",
        "section": "Field",
        "roles": {ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 7",
        "description": "Submit and review flood-depth, road obstruction, and headcount updates.",
    },
    {
        "key": "analytics",
        "label": "Analytics",
        "url": "/analytics/",
        "icon": "chart",
        "section": "Oversight",
        "roles": {ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 7",
        "description": "Live metrics computed from synthetic demonstration records.",
    },
    {
        "key": "audit-logs",
        "label": "Audit Logs",
        "url": "/audit-logs/",
        "icon": "shield",
        "section": "Oversight",
        "roles": {ROLE_DISPATCHER, ROLE_ADMIN},
        "phase": "Phase 7",
        "description": "Immutable record of dispatcher decisions and operational events.",
    },
    {
        "key": "admin-users",
        "label": "User Management",
        "url": "/admin-users/",
        "icon": "users",
        "section": "Administration",
        "roles": {ROLE_ADMIN},
        "phase": "Phase 7",
        "description": "Manage user accounts, role groups, and activation status.",
    },
]


def _build_nav_groups(user):
    groups = []
    seen = {}
    for item in NAV_SPEC:
        if user_has_any_role(user, item["roles"]):
            section = item["section"]
            if section not in seen:
                seen[section] = {"label": section, "items": []}
                groups.append(seen[section])
            seen[section]["items"].append(item)
    return groups


def _base_context(request, active_key, page_title, page_subtitle=""):
    user = request.user
    primary_role = get_primary_role(user)
    return {
        "active_nav": active_key,
        "page_title": page_title,
        "page_subtitle": page_subtitle,
        "safety_notice": SAFETY_NOTICE,
        "nav_groups": _build_nav_groups(user),
        "primary_role": primary_role,
        "user_roles": get_user_roles(user),
        "user_permissions": serialize_user_permissions(user),
        "user_initials": (
            "".join(part[0] for part in (user.first_name, user.last_name) if part)
            or user.username[:2]
        ).upper(),
    }


def _default_url_for_user(user):
    if user_has_any_role(user, {ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN}):
        return "/dashboard/"
    if user_has_any_role(user, {ROLE_VOLUNTEER}):
        return "/field-reports/"
    return "/sos/"


def root_redirect(request):
    if request.user.is_authenticated:
        return redirect(_default_url_for_user(request.user))
    return redirect("/login/")


@ensure_csrf_cookie
def login_page(request):
    if request.user.is_authenticated:
        return redirect(_default_url_for_user(request.user))
    return render(
        request,
        "dispatch/login.html",
        {
            "safety_notice": SAFETY_NOTICE,
            "next_url": request.GET.get("next", ""),
        },
    )


@require_POST
def logout_action(request):
    if request.user.is_authenticated:
        AuditLog.objects.create(
            actor=request.user,
            action="USER_LOGOUT",
            object_type="User",
            object_id=request.user.id,
            message=f"User '{request.user.username}' signed out via web form.",
        )
    logout(request)
    return redirect("/login/")


def _render_shell(request, key):
    spec = next(item for item in NAV_SPEC if item["key"] == key)
    if not user_has_any_role(request.user, spec["roles"]):
        context = _base_context(
            request,
            active_key=key,
            page_title="Access Restricted",
            page_subtitle=f"Your role does not permit access to {spec['label']}.",
        )
        context["required_roles"] = sorted(spec["roles"])
        return render(request, "dispatch/forbidden.html", context, status=403)

    context = _base_context(
        request,
        active_key=key,
        page_title=spec["label"],
        page_subtitle=spec["description"],
    )
    context["current_module"] = spec
    context["authorized_modules"] = [
        item for item in NAV_SPEC if user_has_any_role(request.user, item["roles"])
    ]
    return render(request, "dispatch/shell.html", context)


@login_required
def dashboard_page(request):
    spec = next(item for item in NAV_SPEC if item["key"] == "dashboard")
    if not user_has_any_role(request.user, spec["roles"]):
        context = _base_context(
            request,
            active_key="dashboard",
            page_title="Access Restricted",
            page_subtitle=f"Your role does not permit access to {spec['label']}.",
        )
        context["required_roles"] = sorted(spec["roles"])
        return render(request, "dispatch/forbidden.html", context, status=403)

    context = _base_context(
        request,
        active_key="dashboard",
        page_title="Overview Dashboard",
        page_subtitle="Live synthetic operations metrics, priority distribution, and recent activity.",
    )
    return render(request, "dispatch/dashboard.html", context)


@login_required
def sos_page(request):
    context = _base_context(
        request,
        active_key="sos",
        page_title="SOS Management",
        page_subtitle=(
            "Review, filter, and prioritize flood SOS requests."
            if is_volunteer_user(request.user)
            else "Submit new SOS reports and track your submitted requests."
        ),
    )
    context["is_citizen_only"] = not is_volunteer_user(request.user)
    return render(request, "dispatch/sos_list.html", context)


@login_required
def sos_submit_page(request):
    context = _base_context(
        request,
        active_key="sos",
        page_title="Submit SOS Request",
        page_subtitle="Structured flood emergency report form — validated and scored on submission.",
    )
    return render(request, "dispatch/sos_submit.html", context)


@login_required
def sos_detail_page(request, sos_id):
    sos = get_object_or_404(SOSRequest, pk=sos_id)
    if not is_volunteer_user(request.user) and sos.submitted_by_id != request.user.id:
        context = _base_context(
            request,
            active_key="sos",
            page_title="Access Restricted",
            page_subtitle="You may only view your own submitted SOS reports.",
        )
        context["required_roles"] = ["Owner", ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN]
        return render(request, "dispatch/forbidden.html", context, status=403)

    context = _base_context(
        request,
        active_key="sos",
        page_title=f"SOS #{sos.id} Details",
        page_subtitle=sos.location_name,
    )
    context["sos_id"] = sos.id
    return render(request, "dispatch/sos_detail.html", context)


@login_required
def map_page(request):
    spec = next(item for item in NAV_SPEC if item["key"] == "map")
    if not user_has_any_role(request.user, spec["roles"]):
        context = _base_context(
            request,
            active_key="map",
            page_title="Access Restricted",
            page_subtitle=f"Your role does not permit access to {spec['label']}.",
        )
        context["required_roles"] = sorted(spec["roles"])
        return render(request, "dispatch/forbidden.html", context, status=403)

    context = _base_context(
        request,
        active_key="map",
        page_title="Live Flood Map & Routing",
        page_subtitle="Synthetic GIS view of road segments, flood hazards, SOS reports, rescue units, and risk-aware routes.",
    )
    raw_sos_id = request.GET.get("sos_id", "").strip()
    context["initial_sos_id"] = raw_sos_id if raw_sos_id.isdigit() else ""
    return render(request, "dispatch/map.html", context)


def _require_nav_role(request, key):
    spec = next(item for item in NAV_SPEC if item["key"] == key)
    if not user_has_any_role(request.user, spec["roles"]):
        context = _base_context(
            request,
            active_key=key,
            page_title="Access Restricted",
            page_subtitle=f"Your role does not permit access to {spec['label']}.",
        )
        context["required_roles"] = sorted(spec["roles"])
        return None, render(request, "dispatch/forbidden.html", context, status=403)
    return spec, None


@login_required
def units_page(request):
    _, denied = _require_nav_role(request, "units")
    if denied:
        return denied

    context = _base_context(
        request,
        active_key="units",
        page_title="Rescue Units",
        page_subtitle="Active boats and trucks, water-depth limits, capacity, availability, and fleet controls.",
    )
    return render(request, "dispatch/units_list.html", context)


@login_required
def unit_detail_page(request, unit_id):
    _, denied = _require_nav_role(request, "units")
    if denied:
        return denied

    unit = get_object_or_404(RescueUnit, pk=unit_id)
    if not unit.is_active and not is_admin_user(request.user):
        context = _base_context(
            request,
            active_key="units",
            page_title="Access Restricted",
            page_subtitle="Only Administrators may inspect inactive rescue units.",
        )
        context["required_roles"] = [ROLE_ADMIN]
        return render(request, "dispatch/forbidden.html", context, status=403)

    context = _base_context(
        request,
        active_key="units",
        page_title=unit.name,
        page_subtitle=f"{unit.get_unit_type_display()} · Unit #{unit.id}",
    )
    context["unit_id"] = unit.id
    return render(request, "dispatch/unit_detail.html", context)


@login_required
def assignments_page(request):
    _, denied = _require_nav_role(request, "assignments")
    if denied:
        return denied

    context = _base_context(
        request,
        active_key="assignments",
        page_title="Assignments & Dispatch Control",
        page_subtitle="Proposal review, dispatcher confirmation, mission lifecycle, and audit history.",
    )
    return render(request, "dispatch/assignments_list.html", context)


@login_required
def assignment_detail_page(request, assignment_id):
    _, denied = _require_nav_role(request, "assignments")
    if denied:
        return denied

    assignment = get_object_or_404(Assignment.objects.select_related("sos_request", "rescue_unit"), pk=assignment_id)
    context = _base_context(
        request,
        active_key="assignments",
        page_title=f"Assignment #{assignment.id}",
        page_subtitle=f"SOS #{assignment.sos_request_id} ({assignment.sos_request.location_name}) · {assignment.rescue_unit.name}",
    )
    context["assignment_id"] = assignment.id
    return render(request, "dispatch/assignment_detail.html", context)


@login_required
def field_reports_page(request):
    _, denied = _require_nav_role(request, "field-reports")
    if denied:
        return denied

    context = _base_context(
        request,
        active_key="field-reports",
        page_title="Field Reports",
        page_subtitle="Volunteer field observations: flood depth estimates, road obstructions, and casualty updates.",
    )
    return render(request, "dispatch/field_reports.html", context)


@login_required
def analytics_page(request):
    _, denied = _require_nav_role(request, "analytics")
    if denied:
        return denied

    context = _base_context(
        request,
        active_key="analytics",
        page_title="Operational Analytics",
        page_subtitle="Live database statistics computed from synthetic demonstration records.",
    )
    return render(request, "dispatch/analytics.html", context)


@login_required
def audit_logs_page(request):
    _, denied = _require_nav_role(request, "audit-logs")
    if denied:
        return denied

    context = _base_context(
        request,
        active_key="audit-logs",
        page_title="Immutable Audit Logs",
        page_subtitle="Read-only record of dispatcher confirmations, overrides, field reports, and admin actions.",
    )
    return render(request, "dispatch/audit_logs.html", context)


@login_required
def admin_users_page(request):
    _, denied = _require_nav_role(request, "admin-users")
    if denied:
        return denied

    context = _base_context(
        request,
        active_key="admin-users",
        page_title="User & Role Management",
        page_subtitle="Administrator-only account provisioning, RBAC role assignments, and account status.",
    )
    return render(request, "dispatch/admin_users.html", context)
