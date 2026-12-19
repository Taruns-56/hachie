from django.urls import path

from dispatch import web_views

urlpatterns = [
    path("", web_views.root_redirect, name="home"),
    path("login/", web_views.login_page, name="login"),
    path("logout/", web_views.logout_action, name="logout"),
    path("dashboard/", web_views.dashboard_page, name="dashboard"),
    path("sos/", web_views.sos_page, name="sos-page"),
    path("sos/submit/", web_views.sos_submit_page, name="sos-submit-page"),
    path("sos/<int:sos_id>/", web_views.sos_detail_page, name="sos-detail-page"),
    path("map/", web_views.map_page, name="map-page"),
    path("units/", web_views.units_page, name="units-page"),
    path("units/<int:unit_id>/", web_views.unit_detail_page, name="unit-detail-page"),
    path("assignments/", web_views.assignments_page, name="assignments-page"),
    path("assignments/<int:assignment_id>/", web_views.assignment_detail_page, name="assignment-detail-page"),
    path("field-reports/", web_views.field_reports_page, name="field-reports-page"),
    path("analytics/", web_views.analytics_page, name="analytics-page"),
    path("audit-logs/", web_views.audit_logs_page, name="audit-logs-page"),
    path("admin-users/", web_views.admin_users_page, name="admin-users-page"),
]
