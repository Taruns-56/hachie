
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from dispatch.models import (
    SOSRequest,
    RoadNode,
    RoadEdge,
    Hazard,
    RescueUnit,
    Assignment,
    AuditLog,
)


class Command(BaseCommand):
    help = "Generate synthetic flood rescue demonstration data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing dispatch records before seeding.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        reset = options["reset"]

        models = [
            SOSRequest,
            RoadEdge,
            RoadNode,
            Hazard,
            RescueUnit,
            Assignment,
            AuditLog,
        ]

        existing_data = any(model.objects.exists() for model in models)

        if existing_data and not reset:
            raise CommandError(
                "Dispatch data already exists. "
                "Use --reset to replace it, if you are sure."
            )

        if reset:
            Assignment.objects.all().delete()
            AuditLog.objects.all().delete()
            SOSRequest.objects.all().delete()
            RoadEdge.objects.all().delete()
            RoadNode.objects.all().delete()
            Hazard.objects.all().delete()
            RescueUnit.objects.all().delete()

        self.stdout.write("Generating synthetic Hachie demo data...")

        # --------------------------------------------------
        # 1. CREATE 40 ROAD NODES (5 ROWS x 8 COLUMNS)
        # --------------------------------------------------

        nodes = {}

        base_lat = 13.0800
        base_lon = 80.2500

        for row in range(5):
            for col in range(8):
                number = row * 8 + col + 1

                node = RoadNode.objects.create(
                    name=f"DEMO-Junction-{number:02d}",
                    latitude=base_lat + row * 0.006,
                    longitude=base_lon + col * 0.006,
                )

                nodes[(row, col)] = node

        # --------------------------------------------------
        # 2. CREATE ROAD CONNECTIONS
        # --------------------------------------------------

        edge_count = 0

        for row in range(5):
            for col in range(8):
                current = nodes[(row, col)]

                neighbors = []

                if col < 7:
                    neighbors.append(nodes[(row, col + 1)])

                if row < 4:
                    neighbors.append(nodes[(row + 1, col)])

                for neighbor in neighbors:
                    # Synthetic road conditions.
                    blocked = (
                        (current.id + neighbor.id) % 17 == 0
                    )

                    water_depth = (
                        (current.id * 13 + neighbor.id * 7) % 65
                    )

                    road_type = (
                        RoadEdge.RoadType.BRIDGE
                        if (current.id + neighbor.id) % 9 == 0
                        else RoadEdge.RoadType.MAIN
                        if (current.id + neighbor.id) % 3 == 0
                        else RoadEdge.RoadType.LOCAL
                    )

                    distance = round(
                        0.4 + ((current.id + neighbor.id) % 5) * 0.2,
                        2,
                    )

                    for start, end in [
                        (current, neighbor),
                        (neighbor, current),
                    ]:
                        RoadEdge.objects.create(
                            from_node=start,
                            to_node=end,
                            distance_km=distance,
                            water_depth_cm=water_depth,
                            is_blocked=blocked,
                            is_active=True,
                            road_type=road_type,
                        )

                        edge_count += 1

        # --------------------------------------------------
        # 3. CREATE THREE FLOOD HAZARDS
        # --------------------------------------------------

        hazards = [
            {
                "name": "DEMO-Flood-Zone-A",
                "latitude": 13.086,
                "longitude": 80.268,
                "severity": SOSRequest.FloodSeverity.EXTREME,
                "depth": 85,
                "radius": 300,
            },
            {
                "name": "DEMO-Flood-Zone-B",
                "latitude": 13.098,
                "longitude": 80.274,
                "severity": SOSRequest.FloodSeverity.HIGH,
                "depth": 55,
                "radius": 220,
            },
            {
                "name": "DEMO-Flood-Zone-C",
                "latitude": 13.087,
                "longitude": 80.292,
                "severity": SOSRequest.FloodSeverity.MODERATE,
                "depth": 30,
                "radius": 150,
            },
        ]

        for item in hazards:
            Hazard.objects.create(
                name=item["name"],
                hazard_type=Hazard.HazardType.FLOOD,
                latitude=item["latitude"],
                longitude=item["longitude"],
                severity=item["severity"],
                water_depth_cm=item["depth"],
                radius_m=item["radius"],
                description="Synthetic flood hazard for Hachie demo.",
                is_active=True,
            )

        # --------------------------------------------------
        # 4. CREATE FOUR RESCUE UNITS
        # --------------------------------------------------

        rescue_units = [
            {
                "name": "DEMO-Boat-01",
                "unit_type": RescueUnit.UnitType.BOAT,
                "node": (0, 0),
                "capacity": 12,
                "max_depth_cm": None,
            },
            {
                "name": "DEMO-Boat-02",
                "unit_type": RescueUnit.UnitType.BOAT,
                "node": (4, 7),
                "capacity": 10,
                "max_depth_cm": None,
            },
            {
                "name": "DEMO-Truck-01",
                "unit_type": RescueUnit.UnitType.TRUCK,
                "node": (0, 7),
                "capacity": 6,
                "max_depth_cm": 30,
            },
            {
                "name": "DEMO-Truck-02",
                "unit_type": RescueUnit.UnitType.TRUCK,
                "node": (4, 0),
                "capacity": 8,
                "max_depth_cm": 30,
            },
        ]

        for item in rescue_units:
            node = nodes[item["node"]]

            RescueUnit.objects.create(
                name=item["name"],
                unit_type=item["unit_type"],
                latitude=node.latitude,
                longitude=node.longitude,
                capacity=item["capacity"],
                max_depth_cm=item["max_depth_cm"],
                status=RescueUnit.Status.AVAILABLE,
                is_active=True,
            )

        # --------------------------------------------------
        # 5. CREATE FOURTEEN SYNTHETIC SOS REQUESTS
        # --------------------------------------------------

        now = timezone.now()

        reports = [
            {
                "location": "DEMO-North Market",
                "node": (0, 2),
                "people": 8,
                "children": 2,
                "elderly": 1,
                "disabled": 0,
                "urgency": "CRITICAL",
                "medical": True,
                "severity": "EXTREME",
                "confidence": 0.95,
                "age_hours": 0.2,
            },
            {
                "location": "DEMO-River Street",
                "node": (1, 5),
                "people": 12,
                "children": 3,
                "elderly": 2,
                "disabled": 1,
                "urgency": "HIGH",
                "medical": True,
                "severity": "HIGH",
                "confidence": 0.90,
                "age_hours": 0.5,
            },
            {
                "location": "DEMO-School Road",
                "node": (2, 3),
                "people": 5,
                "children": 5,
                "elderly": 0,
                "disabled": 0,
                "urgency": "HIGH",
                "medical": False,
                "severity": "HIGH",
                "confidence": 0.88,
                "age_hours": 1,
            },
            {
                "location": "DEMO-Hospital Lane",
                "node": (3, 6),
                "people": 4,
                "children": 0,
                "elderly": 2,
                "disabled": 1,
                "urgency": "CRITICAL",
                "medical": True,
                "severity": "HIGH",
                "confidence": 0.98,
                "age_hours": 0.1,
            },
            {
                "location": "DEMO-East Colony",
                "node": (4, 4),
                "people": 7,
                "children": 1,
                "elderly": 1,
                "disabled": 0,
                "urgency": "MEDIUM",
                "medical": False,
                "severity": "MODERATE",
                "confidence": 0.85,
                "age_hours": 2,
            },
            {
                "location": "DEMO-Temple Street",
                "node": (1, 1),
                "people": 3,
                "children": 0,
                "elderly": 1,
                "disabled": 0,
                "urgency": "MEDIUM",
                "medical": False,
                "severity": "MODERATE",
                "confidence": 0.80,
                "age_hours": 3,
            },
            {
                "location": "DEMO-South Bridge",
                "node": (4, 6),
                "people": 9,
                "children": 2,
                "elderly": 1,
                "disabled": 1,
                "urgency": "HIGH",
                "medical": True,
                "severity": "EXTREME",
                "confidence": 0.92,
                "age_hours": 0.8,
            },
            {
                "location": "DEMO-West Avenue",
                "node": (2, 0),
                "people": 2,
                "children": 0,
                "elderly": 0,
                "disabled": 0,
                "urgency": "LOW",
                "medical": False,
                "severity": "LOW",
                "confidence": 0.75,
                "age_hours": 4,
            },
            {
                "location": "DEMO-Old Bus Stand",
                "node": (3, 2),
                "people": 6,
                "children": 1,
                "elderly": 2,
                "disabled": 0,
                "urgency": "HIGH",
                "medical": False,
                "severity": "HIGH",
                "confidence": 0.90,
                "age_hours": 12,
            },
            {
                "location": "DEMO-Lake View",
                "node": (0, 6),
                "people": 3,
                "children": 1,
                "elderly": 0,
                "disabled": 0,
                "urgency": "MEDIUM",
                "medical": False,
                "severity": "MODERATE",
                "confidence": 0.25,
                "age_hours": 1,
            },
            {
                "location": "DEMO-Industrial Road",
                "node": (3, 4),
                "people": 5,
                "children": 0,
                "elderly": 1,
                "disabled": 0,
                "urgency": "HIGH",
                "medical": True,
                "severity": "HIGH",
                "confidence": 0.93,
                "age_hours": 0.4,
            },
            {
                "location": "DEMO-Garden Street",
                "node": (2, 6),
                "people": 4,
                "children": 1,
                "elderly": 0,
                "disabled": 0,
                "urgency": "MEDIUM",
                "medical": False,
                "severity": "MODERATE",
                "confidence": 0.82,
                "age_hours": 2,
            },
            {
                "location": "DEMO-Central Junction",
                "node": (1, 4),
                "people": 0,
                "children": 0,
                "elderly": 0,
                "disabled": 0,
                "urgency": "HIGH",
                "medical": False,
                "severity": "HIGH",
                "confidence": 0.60,
                "age_hours": 0.5,
                "incomplete": True,
            },
        ]

        created_reports = []

        for item in reports:
            node = nodes[item["node"]]

            incomplete = item.get("incomplete", False)
            flags = ["incomplete"] if incomplete else []

            if item["confidence"] < 0.4:
                flags.append("low_confidence")

            if item["age_hours"] >= 10:
                flags.append("stale")

            report = SOSRequest.objects.create(
                reporter_name="DEMO-Citizen",
                reporter_phone="0000000000",
                location_name=item["location"],
                latitude=node.latitude,
                longitude=node.longitude,
                stranded_count=max(1, item["people"]),
                children_count=item["children"],
                elderly_count=item["elderly"],
                disabled_count=item["disabled"],
                urgency=item["urgency"],
                medical_urgency=item["medical"],
                flood_severity=item["severity"],
                status=SOSRequest.Status.FLAGGED if flags
                else SOSRequest.Status.PENDING,
                is_complete=not incomplete,
                is_verified=False,
                confidence_score=item["confidence"],
                validation_flags=flags,
                reported_at=now - timedelta(
                    hours=item["age_hours"]
                ),
            )

            created_reports.append(report)

        # --------------------------------------------------
        # 6. CREATE AN EXACT DUPLICATE REPORT
        # --------------------------------------------------

        original = created_reports[1]

        SOSRequest.objects.create(
            reporter_name="DEMO-Duplicate Reporter",
            reporter_phone="0000000000",
            location_name=original.location_name,
            latitude=original.latitude,
            longitude=original.longitude,
            stranded_count=original.stranded_count,
            children_count=original.children_count,
            elderly_count=original.elderly_count,
            disabled_count=original.disabled_count,
            urgency=original.urgency,
            medical_urgency=original.medical_urgency,
            flood_severity=original.flood_severity,
            status=SOSRequest.Status.FLAGGED,
            is_complete=True,
            is_verified=False,
            confidence_score=0.70,
            validation_flags=["possible_duplicate"],
            duplicate_of=original,
            reported_at=original.reported_at + timedelta(minutes=2),
        )

        self.stdout.write(
            self.style.SUCCESS(
                "Successfully generated synthetic demo data!"
            )
        )

        self.stdout.write(f"Road nodes: {RoadNode.objects.count()}")
        self.stdout.write(f"Road edges: {edge_count}")
        self.stdout.write(f"Hazards: {Hazard.objects.count()}")
        self.stdout.write(f"Rescue units: {RescueUnit.objects.count()}")
        self.stdout.write(f"SOS requests: {SOSRequest.objects.count()}")
