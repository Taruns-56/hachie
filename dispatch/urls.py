from django.urls import path

from dispatch import views, views_ops

urlpatterns = [
    # Authentication
    path("auth/csrf/", views_ops.auth_csrf, name="auth-csrf"),
    path("auth/login/", views_ops.auth_login, name="auth-login"),
    path("auth/logout/", views_ops.auth_logout, name="auth-logout"),
    path("auth/me/", views_ops.auth_me, name="auth-me"),

    # SOS requests
    path("sos/", views.sos_queue, name="sos-queue"),
    path("sos/<int:sos_id>/", views.sos_detail, name="sos-detail"),
    path(
        "sos/<int:sos_id>/routes/",
        views.sos_route_recommendations,
        name="sos-route-recommendations",
    ),
    path(
        "sos/<int:sos_id>/assign/",
        views.create_assignment,
        name="create-assignment",
    ),

    # Rescue units
    path("units/", views.rescue_units_list, name="rescue-units"),
    path("units/<int:unit_id>/", views.rescue_unit_detail, name="rescue-unit-detail"),

    # Assignments
    path("assignments/", views.assignments_list, name="assignments-list"),
    path(
        "assignments/<int:assignment_id>/",
        views.assignment_detail,
        name="assignment-detail",
    ),
    path(
        "assignments/<int:assignment_id>/confirm/",
        views.confirm_assignment,
        name="confirm-assignment",
    ),
    path(
        "assignments/<int:assignment_id>/status/",
        views.update_assignment_status,
        name="update-assignment-status",
    ),

    # Audit logs (read-only)
    path("audit-logs/", views_ops.audit_logs_list, name="audit-logs"),

    # Map / GIS data
    path("map/", views_ops.map_data, name="map-data"),

    # Field reports
    path("field-reports/", views_ops.field_reports, name="field-reports"),

    # Analytics
    path("analytics/", views_ops.analytics_summary, name="analytics-summary"),

    # Admin user management
    path("admin/users/", views_ops.admin_users, name="admin-users"),
    path(
        "admin/users/<int:user_id>/",
        views_ops.admin_user_detail,
        name="admin-user-detail",
    ),
]
