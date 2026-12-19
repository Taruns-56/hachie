from functools import wraps

from dispatch.services.api import api_error


ROLE_CITIZEN = "Citizen"
ROLE_VOLUNTEER = "Volunteer"
ROLE_COORDINATOR = "Rescue Coordinator"
ROLE_DISPATCHER = "Dispatcher"
ROLE_ADMIN = "Administrator"

ALL_ROLES = [
    ROLE_CITIZEN,
    ROLE_VOLUNTEER,
    ROLE_COORDINATOR,
    ROLE_DISPATCHER,
    ROLE_ADMIN,
]

ROLE_PRIORITY = [
    ROLE_ADMIN,
    ROLE_DISPATCHER,
    ROLE_COORDINATOR,
    ROLE_VOLUNTEER,
    ROLE_CITIZEN,
]

ROLE_REDIRECTS = {
    ROLE_ADMIN: "/dashboard/",
    ROLE_DISPATCHER: "/dashboard/",
    ROLE_COORDINATOR: "/dashboard/",
    ROLE_VOLUNTEER: "/field-reports/",
    ROLE_CITIZEN: "/sos/",
}


def get_user_roles(user):
    """Return list of role names assigned to a user."""
    if not user or not user.is_authenticated:
        return []

    roles = set(user.groups.filter(name__in=ALL_ROLES).values_list("name", flat=True))

    if user.is_superuser:
        roles.add(ROLE_ADMIN)
    elif user.is_staff and not roles.intersection({ROLE_DISPATCHER, ROLE_ADMIN}):
        # Preserve compatibility with Django staff accounts used as dispatchers.
        roles.add(ROLE_DISPATCHER)

    # Default authenticated users without an explicit group to Citizen (least privilege).
    if not roles:
        roles.add(ROLE_CITIZEN)

    return [role for role in ROLE_PRIORITY if role in roles]


def get_primary_role(user):
    roles = get_user_roles(user)
    return roles[0] if roles else None


def user_has_any_role(user, allowed_roles):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    user_roles = set(get_user_roles(user))
    return bool(user_roles.intersection(allowed_roles))


def is_admin_user(user):
    return user_has_any_role(user, {ROLE_ADMIN})


def is_dispatcher_user(user):
    return user_has_any_role(user, {ROLE_DISPATCHER, ROLE_ADMIN})


def is_coordinator_user(user):
    return user_has_any_role(user, {ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN})


def is_volunteer_user(user):
    return user_has_any_role(
        user,
        {ROLE_VOLUNTEER, ROLE_COORDINATOR, ROLE_DISPATCHER, ROLE_ADMIN},
    )


def can_view_reporter_phone(user, sos_request=None):
    """
    Only Rescue Coordinators, Dispatchers, Administrators, or the citizen who
    submitted the specific SOS request may see the reporter's phone number.
    """
    if not user or not user.is_authenticated:
        return False
    if is_coordinator_user(user):
        return True
    if sos_request is not None and sos_request.submitted_by_id == user.id:
        return True
    return False


def serialize_user_permissions(user):
    return {
        "can_submit_sos": user.is_authenticated,
        "can_view_all_sos": is_volunteer_user(user),
        "can_submit_field_report": is_volunteer_user(user),
        "can_view_routes": is_coordinator_user(user),
        "can_propose_assignment": is_coordinator_user(user),
        "can_confirm_assignment": is_dispatcher_user(user),
        "can_manage_assignment_status": is_dispatcher_user(user),
        "can_view_audit_logs": is_dispatcher_user(user),
        "can_view_analytics": is_coordinator_user(user),
        "can_view_reporter_phone": is_coordinator_user(user),
        "can_manage_units": is_admin_user(user),
        "can_manage_users": is_admin_user(user),
    }


def serialize_user(user):
    primary_role = get_primary_role(user)
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_active": user.is_active,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "roles": get_user_roles(user),
        "primary_role": primary_role,
        "redirect_url": ROLE_REDIRECTS.get(primary_role, "/dashboard/"),
        "permissions": serialize_user_permissions(user),
    }


def require_auth(view_func):
    """Require an authenticated session; returns HTTP 401 JSON otherwise."""
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return api_error("Authentication required.", status=401)
        return view_func(request, *args, **kwargs)
    return wrapped


def require_roles(*allowed_roles):
    """
    Require an authenticated user belonging to at least one of the allowed roles.
    Returns HTTP 401 if unauthenticated, HTTP 403 if unauthorized.
    """
    allowed_set = set(allowed_roles)

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return api_error("Authentication required.", status=401)
            if not user_has_any_role(request.user, allowed_set):
                return api_error(
                    "You do not have permission to perform this action.",
                    status=403,
                )
            return view_func(request, *args, **kwargs)
        return wrapped

    return decorator
