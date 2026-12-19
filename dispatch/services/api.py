import json
from datetime import datetime, time

from django.core.paginator import Paginator
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime


SAFETY_NOTICE = (
    "Synthetic demonstration data only — not for real emergency dispatch. "
    "All rescue recommendations require human verification. Routes are not guaranteed safe."
)


def api_success(data=None, message="Operation completed successfully.", status=200):
    """Return a standardized success JSON response."""
    return JsonResponse(
        {
            "success": True,
            "data": {} if data is None else data,
            "message": message,
        },
        status=status,
    )


def api_error(error, status=400, details=None):
    """Return a standardized error JSON response."""
    payload = {
        "success": False,
        "error": error,
    }
    if details is not None:
        payload["details"] = details
    return JsonResponse(payload, status=status)


def parse_json_body(request):
    """Parse JSON request body safely. Returns (dict, error_response_or_None)."""
    if not request.body:
        return {}, None
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None, api_error("Invalid JSON request body.", status=400)
    if not isinstance(data, dict):
        return None, api_error("JSON request body must be an object.", status=400)
    return data, None


def require_methods(request, allowed_methods):
    """Return a 405 error response if request.method is not allowed."""
    if request.method not in allowed_methods:
        allowed = ", ".join(allowed_methods)
        return api_error(
            f"Method {request.method} not allowed. Allowed: {allowed}.",
            status=405,
        )
    return None


def paginate_queryset(queryset, request, default_limit=20, max_limit=100):
    """
    Paginate a Django queryset using ?page= and ?page_size= (or ?limit=).
    Returns (items_list, pagination_dict, error_response_or_None).
    """
    raw_limit = request.GET.get("page_size") or request.GET.get("limit") or str(default_limit)
    raw_page = request.GET.get("page", "1")

    try:
        page_size = int(raw_limit)
    except (TypeError, ValueError):
        return None, None, api_error("page_size/limit must be an integer.", status=400)

    if page_size < 1 or page_size > max_limit:
        return None, None, api_error(
            f"page_size/limit must be between 1 and {max_limit}.",
            status=400,
        )

    try:
        page_number = int(raw_page)
    except (TypeError, ValueError):
        return None, None, api_error("page must be an integer.", status=400)

    if page_number < 1:
        return None, None, api_error("page must be at least 1.", status=400)

    paginator = Paginator(queryset, page_size)
    if page_number > max(paginator.num_pages, 1):
        items = []
        has_next = False
        has_previous = paginator.num_pages > 0
    else:
        page_obj = paginator.get_page(page_number)
        items = list(page_obj.object_list)
        has_next = page_obj.has_next()
        has_previous = page_obj.has_previous()

    pagination = {
        "page": page_number,
        "page_size": page_size,
        "total_count": paginator.count,
        "total_pages": paginator.num_pages,
        "returned_count": len(items),
        "has_next": has_next,
        "has_previous": has_previous,
    }
    return items, pagination, None


def parse_date_param(value, end_of_day=False):
    """Parse YYYY-MM-DD or ISO datetime string into an aware datetime."""
    if not value:
        return None, None
    parsed_dt = parse_datetime(value)
    if parsed_dt is not None:
        if timezone.is_naive(parsed_dt):
            parsed_dt = timezone.make_aware(parsed_dt, timezone.get_current_timezone())
        return parsed_dt, None
    parsed_d = parse_date(value)
    if parsed_d is not None:
        boundary = time.max if end_of_day else time.min
        dt = datetime.combine(parsed_d, boundary)
        return timezone.make_aware(dt, timezone.get_current_timezone()), None
    return None, f"Invalid date value: '{value}'. Use YYYY-MM-DD or ISO 8601 format."


def parse_bool(value, field_name):
    """Parse a boolean value from JSON or query string."""
    if isinstance(value, bool):
        return value, None
    if isinstance(value, str):
        lower = value.strip().lower()
        if lower in ("true", "1", "yes"):
            return True, None
        if lower in ("false", "0", "no"):
            return False, None
    return None, f"{field_name} must be true or false."


def parse_int(value, field_name, minimum=None, maximum=None):
    """Parse and validate an integer value."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None, f"{field_name} must be an integer."
    if isinstance(value, bool):
        return None, f"{field_name} must be an integer."
    if minimum is not None and parsed < minimum:
        return None, f"{field_name} must be at least {minimum}."
    if maximum is not None and parsed > maximum:
        return None, f"{field_name} must be at most {maximum}."
    return parsed, None


def parse_float(value, field_name, minimum=None, maximum=None):
    """Parse and validate a float value."""
    if isinstance(value, bool):
        return None, f"{field_name} must be a number."
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None, f"{field_name} must be a number."
    if minimum is not None and parsed < minimum:
        return None, f"{field_name} must be at least {minimum}."
    if maximum is not None and parsed > maximum:
        return None, f"{field_name} must be at most {maximum}."
    return parsed, None
