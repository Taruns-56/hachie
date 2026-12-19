
from django.conf import settings
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models import Q


class SOSRequest(models.Model):
    class Urgency(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class FloodSeverity(models.TextChoices):
        LOW = "LOW", "Low"
        MODERATE = "MODERATE", "Moderate"
        HIGH = "HIGH", "High"
        EXTREME = "EXTREME", "Extreme"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending review"
        VERIFIED = "VERIFIED", "Verified"
        FLAGGED = "FLAGGED", "Flagged for review"
        ASSIGNED = "ASSIGNED", "Assigned"
        RESOLVED = "RESOLVED", "Resolved"

    reporter_name = models.CharField(max_length=120, blank=True)
    reporter_phone = models.CharField(max_length=20, blank=True)

    location_name = models.CharField(max_length=255)
    latitude = models.FloatField()
    longitude = models.FloatField()

    stranded_count = models.PositiveIntegerField(
        validators=[MinValueValidator(1)]
    )
    children_count = models.PositiveIntegerField(default=0)
    elderly_count = models.PositiveIntegerField(default=0)
    disabled_count = models.PositiveIntegerField(default=0)

    urgency = models.CharField(
        max_length=10,
        choices=Urgency.choices,
        default=Urgency.MEDIUM,
    )

    medical_urgency = models.BooleanField(default=False)

    flood_severity = models.CharField(
        max_length=10,
        choices=FloodSeverity.choices,
        default=FloodSeverity.MODERATE,
    )

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PENDING,
    )

    is_complete = models.BooleanField(default=True)
    is_verified = models.BooleanField(default=False)

    confidence_score = models.FloatField(
        default=0.5,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
    )

    validation_flags = models.JSONField(default=list, blank=True)

    duplicate_of = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="possible_duplicates",
    )

    reported_at = models.DateTimeField()
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="submitted_sos_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    priority_score = models.FloatField(default=0)
    score_breakdown = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-priority_score", "reported_at"]
        indexes = [
            models.Index(fields=["status", "-priority_score"]),
            models.Index(fields=["reported_at"]),
        ]

    def __str__(self):
        return f"SOS #{self.pk} - {self.location_name}"


class RoadNode(models.Model):
    name = models.CharField(max_length=120)
    latitude = models.FloatField()
    longitude = models.FloatField()

    def __str__(self):
        return self.name


class RoadEdge(models.Model):
    class RoadType(models.TextChoices):
        MAIN = "MAIN", "Main road"
        SECONDARY = "SECONDARY", "Secondary road"
        BRIDGE = "BRIDGE", "Bridge"
        LOCAL = "LOCAL", "Local road"

    from_node = models.ForeignKey(
        RoadNode,
        on_delete=models.CASCADE,
        related_name="outgoing_edges",
    )

    to_node = models.ForeignKey(
        RoadNode,
        on_delete=models.CASCADE,
        related_name="incoming_edges",
    )

    distance_km = models.FloatField(
        validators=[MinValueValidator(0.001)]
    )

    water_depth_cm = models.FloatField(
        default=0,
        validators=[MinValueValidator(0)],
    )

    is_blocked = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)

    road_type = models.CharField(
        max_length=12,
        choices=RoadType.choices,
        default=RoadType.LOCAL,
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["from_node", "to_node"],
                name="unique_directed_road_edge",
            )
        ]

    def __str__(self):
        return f"{self.from_node} -> {self.to_node}"


class Hazard(models.Model):
    class HazardType(models.TextChoices):
        FLOOD = "FLOOD", "Flood"
        DEBRIS = "DEBRIS", "Debris"
        COLLAPSED_ROAD = "COLLAPSED_ROAD", "Collapsed road"
        OTHER = "OTHER", "Other"

    name = models.CharField(max_length=120)
    hazard_type = models.CharField(
        max_length=20,
        choices=HazardType.choices,
        default=HazardType.FLOOD,
    )

    latitude = models.FloatField()
    longitude = models.FloatField()

    severity = models.CharField(
        max_length=10,
        choices=SOSRequest.FloodSeverity.choices,
        default=SOSRequest.FloodSeverity.MODERATE,
    )

    water_depth_cm = models.FloatField(default=0)
    radius_m = models.FloatField(default=100)

    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.hazard_type})"


class RescueUnit(models.Model):
    class UnitType(models.TextChoices):
        BOAT = "BOAT", "Rescue boat"
        TRUCK = "TRUCK", "Rescue truck"

    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        BUSY = "BUSY", "Busy"
        OFFLINE = "OFFLINE", "Offline"

    name = models.CharField(max_length=120)

    unit_type = models.CharField(
        max_length=10,
        choices=UnitType.choices,
    )

    latitude = models.FloatField()
    longitude = models.FloatField()

    capacity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)]
    )

    # None means no configured water-depth limit.
    max_depth_cm = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.AVAILABLE,
    )

    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.name} ({self.unit_type})"


class Assignment(models.Model):
    class Status(models.TextChoices):
        PROPOSED = "PROPOSED", "Proposed"
        CONFIRMED = "CONFIRMED", "Confirmed"
        IN_PROGRESS = "IN_PROGRESS", "In progress"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    sos_request = models.ForeignKey(
        SOSRequest,
        on_delete=models.PROTECT,
        related_name="assignments",
    )

    rescue_unit = models.ForeignKey(
        RescueUnit,
        on_delete=models.PROTECT,
        related_name="assignments",
    )

    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PROPOSED,
    )

    route_nodes = models.JSONField(default=list, blank=True)

    route_cost = models.FloatField(null=True, blank=True)
    baseline_cost = models.FloatField(null=True, blank=True)
    max_route_depth_cm = models.FloatField(null=True, blank=True)

    recommended_unit = models.ForeignKey(
        RescueUnit,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recommended_assignments",
    )
    override_note = models.TextField(blank=True)
    override_reason = models.TextField(blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["sos_request"],
                condition=Q(status__in=["CONFIRMED", "IN_PROGRESS"]),
                name="unique_active_assignment_per_sos",
            ),
            models.UniqueConstraint(
                fields=["rescue_unit"],
                condition=Q(status__in=["CONFIRMED", "IN_PROGRESS"]),
                name="unique_active_assignment_per_unit",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "-created_at"]),
        ]

    def __str__(self):
        return f"Assignment #{self.pk} - SOS #{self.sos_request_id}"


class FieldReport(models.Model):
    class ReportType(models.TextChoices):
        FLOOD_DEPTH = "FLOOD_DEPTH", "Flood depth estimate"
        ROAD_OBSTRUCTION = "ROAD_OBSTRUCTION", "Road obstruction"
        CASUALTY_UPDATE = "CASUALTY_UPDATE", "Casualty or headcount update"
        LOCATION_UPDATE = "LOCATION_UPDATE", "Location update"
        GENERAL = "GENERAL", "General observation"

    sos_request = models.ForeignKey(
        SOSRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="field_reports",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="field_reports",
    )
    report_type = models.CharField(
        max_length=20,
        choices=ReportType.choices,
        default=ReportType.GENERAL,
    )
    location_name = models.CharField(max_length=255)
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    estimated_water_depth_cm = models.FloatField(
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    stranded_count_update = models.PositiveIntegerField(null=True, blank=True)
    road_blocked = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["report_type", "-created_at"]),
        ]

    def __str__(self):
        return f"FieldReport #{self.pk} ({self.report_type}) - {self.location_name}"


class AuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.PositiveIntegerField(null=True, blank=True)

    message = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action", "-created_at"]),
            models.Index(fields=["object_type", "object_id"]),
        ]

    def __str__(self):
        return f"{self.action} - {self.created_at}"
