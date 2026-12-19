
from django.contrib import admin
from .models import (
    SOSRequest,
    RoadNode,
    RoadEdge,
    Hazard,
    RescueUnit,
    Assignment,
    FieldReport,
    AuditLog,
)


@admin.register(SOSRequest)
class SOSRequestAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "location_name",
        "urgency",
        "stranded_count",
        "flood_severity",
        "priority_score",
        "status",
    )
    list_filter = ("urgency", "flood_severity", "status")
    search_fields = ("location_name", "reporter_name", "reporter_phone")
    readonly_fields = ("created_at", "updated_at")


@admin.register(RoadNode)
class RoadNodeAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "latitude", "longitude")
    search_fields = ("name",)


@admin.register(RoadEdge)
class RoadEdgeAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "from_node",
        "to_node",
        "distance_km",
        "water_depth_cm",
        "is_blocked",
        "is_active",
    )
    list_filter = ("is_blocked", "is_active", "road_type")


@admin.register(Hazard)
class HazardAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "hazard_type",
        "severity",
        "water_depth_cm",
        "is_active",
    )
    list_filter = ("hazard_type", "severity", "is_active")
    search_fields = ("name",)


@admin.register(RescueUnit)
class RescueUnitAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "unit_type",
        "capacity",
        "max_depth_cm",
        "status",
        "is_active",
    )
    list_filter = ("unit_type", "status", "is_active")
    search_fields = ("name",)


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "sos_request",
        "rescue_unit",
        "recommended_unit",
        "status",
        "route_cost",
        "created_at",
    )
    list_filter = ("status",)


@admin.register(FieldReport)
class FieldReportAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "report_type",
        "location_name",
        "estimated_water_depth_cm",
        "road_blocked",
        "submitted_by",
        "created_at",
    )
    list_filter = ("report_type", "road_blocked")
    search_fields = ("location_name", "notes")
    readonly_fields = ("created_at",)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "actor",
        "action",
        "object_type",
        "object_id",
        "created_at",
    )
    list_filter = ("action", "object_type")
    search_fields = ("message", "action", "object_type")
    readonly_fields = (
        "actor",
        "action",
        "object_type",
        "object_id",
        "message",
        "metadata",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
