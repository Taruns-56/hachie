
from django.test import TestCase

from dispatch.models import (
    Hazard,
    RescueUnit,
    RoadEdge,
    RoadNode,
)
from dispatch.services.routing import (
    build_road_graph,
    dijkstra,
    recommend_route,
)


class RoutingServiceTests(TestCase):
    

    def setUp(self):
        # Create a small synthetic road network.
        self.node_a = RoadNode.objects.create(
            name="Node A",
            latitude=13.080,
            longitude=80.250,
        )

        self.node_b = RoadNode.objects.create(
            name="Node B",
            latitude=13.081,
            longitude=80.251,
        )

        self.node_c = RoadNode.objects.create(
            name="Node C",
            latitude=13.082,
            longitude=80.252,
        )

        self.node_d = RoadNode.objects.create(
            name="Node D",
            latitude=13.083,
            longitude=80.253,
        )

        self.truck = RescueUnit.objects.create(
            name="Test Truck",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.node_a.latitude,
            longitude=self.node_a.longitude,
            capacity=8,
            max_depth_cm=30,
        )

        self.boat = RescueUnit.objects.create(
            name="Test Boat",
            unit_type=RescueUnit.UnitType.BOAT,
            latitude=self.node_a.latitude,
            longitude=self.node_a.longitude,
            capacity=10,
            max_depth_cm=None,
        )

    def add_edge(
        self,
        start,
        end,
        distance=1.0,
        depth=0,
        blocked=False,
    ):
        return RoadEdge.objects.create(
            from_node=start,
            to_node=end,
            distance_km=distance,
            water_depth_cm=depth,
            is_blocked=blocked,
            is_active=True,
        )

    def test_dijkstra_finds_shortest_distance_path(self):
        self.add_edge(self.node_a, self.node_b, distance=2)
        self.add_edge(self.node_b, self.node_d, distance=2)
        self.add_edge(self.node_a, self.node_c, distance=1)
        self.add_edge(self.node_c, self.node_d, distance=1)

        graph = build_road_graph(self.boat)

        result = dijkstra(
            graph,
            self.node_a.id,
            self.node_d.id,
            use_risk_cost=False,
        )

        self.assertIsNotNone(result)
        self.assertEqual(
            result["path"],
            [
                self.node_a.id,
                self.node_c.id,
                self.node_d.id,
            ],
        )
        self.assertAlmostEqual(result["distance_km"], 2.0)

    def test_blocked_road_is_excluded(self):
        blocked_edge = self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            blocked=True,
        )

        self.add_edge(
            self.node_a,
            self.node_c,
            distance=2,
        )

        graph = build_road_graph(self.boat)

        graph_edges = [
            (source, edge["to"])
            for source, edges in graph.items()
            for edge in edges
        ]

        self.assertNotIn(
            (
                blocked_edge.from_node_id,
                blocked_edge.to_node_id,
            ),
            graph_edges,
        )

    def test_inactive_road_is_excluded(self):
        edge = self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
        )

        edge.is_active = False
        edge.save()

        graph = build_road_graph(self.boat)

        graph_edges = [
            (source, item["to"])
            for source, edges in graph.items()
            for item in edges
        ]

        self.assertNotIn(
            (self.node_a.id, self.node_b.id),
            graph_edges,
        )

    def test_truck_cannot_use_road_above_depth_limit(self):
        self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            depth=45,
        )

        graph = build_road_graph(self.truck)

        self.assertEqual(len(graph[self.node_a.id]), 0)

    def test_truck_can_use_road_within_depth_limit(self):
        self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            depth=25,
        )

        graph = build_road_graph(self.truck)

        self.assertEqual(len(graph[self.node_a.id]), 1)
        self.assertEqual(graph[self.node_a.id][0]["depth"], 25)

    def test_boat_can_use_deep_water_road(self):
        self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            depth=80,
        )

        graph = build_road_graph(self.boat)

        self.assertEqual(len(graph[self.node_a.id]), 1)

    def test_unreachable_destination_returns_none(self):
        self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
        )

        result = dijkstra(
            build_road_graph(self.boat),
            self.node_a.id,
            self.node_d.id,
        )

        self.assertIsNone(result)

    def test_risk_aware_route_can_avoid_deep_water(self):
        # Direct path is shorter but has deeper water.
        self.add_edge(
            self.node_a,
            self.node_d,
            distance=1.5,
            depth=200,
    )

        # Alternative path is longer but has shallow water.
        self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            depth=0,
        )

        self.add_edge(
            self.node_b,
            self.node_d,
            distance=1,
            depth=0,
        )

        graph = build_road_graph(self.boat)

        shortest = dijkstra(
            graph,
            self.node_a.id,
            self.node_d.id,
            use_risk_cost=False,
        )

        risk_aware = dijkstra(
            graph,
            self.node_a.id,
            self.node_d.id,
            use_risk_cost=True,
        )

        self.assertEqual(
            shortest["path"],
            [self.node_a.id, self.node_d.id],
        )

        self.assertEqual(
            risk_aware["path"],
            [
                self.node_a.id,
                self.node_b.id,
                self.node_d.id,
            ],
        )


        
    def test_recommend_route_returns_successful_result(self):
            
        self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            depth=10,
        )

        self.add_edge(
            self.node_b,
            self.node_c,
            distance=1,
            depth=15,
        )

        from dispatch.models import SOSRequest
        from django.utils import timezone

        sos = SOSRequest.objects.create(
            location_name="Test SOS",
            latitude=self.node_c.latitude,
            longitude=self.node_c.longitude,
            stranded_count=3,
            reported_at=timezone.now(),
        )

        result = recommend_route(self.boat, sos)

        self.assertTrue(result["success"])
        self.assertEqual(result["sos_id"], sos.id)
        self.assertAlmostEqual(result["distance_km"], 2.0)
        self.assertEqual(result["max_water_depth_cm"], 15)
        
    def test_hazard_severity_increases_route_penalty(self):
        from dispatch.services.routing import get_hazard_penalty

        edge = self.add_edge(
            self.node_a,
            self.node_b,
            distance=1,
            depth=0,
        )

        hazard = Hazard.objects.create(
            name="Test Flood",
            hazard_type="FLOOD",
            latitude=(self.node_a.latitude + self.node_b.latitude) / 2,
            longitude=(self.node_a.longitude + self.node_b.longitude) / 2,
            severity="HIGH",
            water_depth_cm=80,
            radius_m=500,
            description="Synthetic test hazard",
            is_active=True,
        )

        penalty = get_hazard_penalty(edge, [hazard])

        self.assertGreater(penalty, 0)

    def test_recommend_route_includes_baseline_coordinates(self):
        self.add_edge(self.node_a, self.node_d, distance=1.5, depth=200)
        self.add_edge(self.node_a, self.node_b, distance=1.0, depth=0)
        self.add_edge(self.node_b, self.node_d, distance=1.0, depth=0)

        from dispatch.models import SOSRequest
        from django.utils import timezone

        sos = SOSRequest.objects.create(
            location_name="Baseline Test SOS",
            latitude=self.node_d.latitude,
            longitude=self.node_d.longitude,
            stranded_count=2,
            reported_at=timezone.now(),
        )

        result = recommend_route(self.boat, sos)
        self.assertTrue(result["success"])
        self.assertEqual(
            result["baseline_route_node_ids"],
            [self.node_a.id, self.node_d.id],
        )
        self.assertEqual(
            result["route_node_ids"],
            [self.node_a.id, self.node_b.id, self.node_d.id],
        )
        self.assertEqual(len(result["baseline_route"]), 2)
        self.assertGreater(result["detour_km"], 0)


class ValidationServiceTests(TestCase):
    def _make_sos(self, **overrides):
        from datetime import timedelta
        from django.utils import timezone
        from dispatch.models import SOSRequest

        defaults = dict(
            reporter_name="Alice",
            reporter_phone="9999999999",
            location_name="Zone 1",
            latitude=13.080,
            longitude=80.250,
            stranded_count=4,
            children_count=1,
            elderly_count=1,
            disabled_count=0,
            urgency=SOSRequest.Urgency.HIGH,
            medical_urgency=False,
            flood_severity=SOSRequest.FloodSeverity.HIGH,
            is_complete=True,
            is_verified=True,
            confidence_score=0.9,
            reported_at=timezone.now() - timedelta(minutes=30),
        )
        defaults.update(overrides)
        return SOSRequest.objects.create(**defaults)

    def test_valid_verified_report_has_no_flags(self):
        from dispatch.services.validation import validate_sos_request

        sos = self._make_sos()
        result = validate_sos_request(sos)
        self.assertEqual(result["flags"], [])
        self.assertFalse(result["is_flagged"])
        self.assertEqual(sos.status, "PENDING")

    def test_incomplete_report_is_flagged_not_discarded(self):
        from dispatch.models import SOSRequest
        from dispatch.services.validation import validate_sos_request

        sos = self._make_sos(reporter_phone="", is_complete=False)
        result = validate_sos_request(sos)
        self.assertIn("incomplete", result["flags"])
        self.assertEqual(sos.status, "FLAGGED")
        self.assertTrue(SOSRequest.objects.filter(pk=sos.pk).exists())

    def test_duplicate_detection_flags_second_report(self):
        from datetime import timedelta
        from django.utils import timezone
        from dispatch.services.validation import validate_sos_request

        now = timezone.now()
        first = self._make_sos(reported_at=now - timedelta(minutes=20))
        second = self._make_sos(
            reporter_name="Bob",
            reported_at=now - timedelta(minutes=5),
        )
        result = validate_sos_request(second, now=now)
        self.assertIn("possible_duplicate", result["flags"])
        self.assertEqual(result["possible_duplicate"].pk, first.pk)
        self.assertEqual(second.status, "FLAGGED")

    def test_stale_and_low_confidence_detection(self):
        from datetime import timedelta
        from django.utils import timezone
        from dispatch.services.validation import validate_sos_request

        now = timezone.now()
        sos = self._make_sos(
            reported_at=now - timedelta(hours=8),
            confidence_score=0.3,
            is_verified=False,
        )
        result = validate_sos_request(sos, now=now)
        self.assertIn("stale", result["flags"])
        self.assertIn("low_confidence", result["flags"])
        self.assertIn("unverified", result["flags"])
        self.assertEqual(sos.status, "FLAGGED")


class PriorityScoringTests(TestCase):
    def _make_sos(self, **overrides):
        from django.utils import timezone
        from dispatch.models import SOSRequest

        defaults = dict(
            reporter_name="Tester",
            reporter_phone="9999999999",
            location_name="Test Area",
            latitude=13.08,
            longitude=80.25,
            stranded_count=5,
            children_count=1,
            elderly_count=1,
            disabled_count=0,
            urgency=SOSRequest.Urgency.LOW,
            medical_urgency=False,
            flood_severity=SOSRequest.FloodSeverity.MODERATE,
            confidence_score=0.8,
            reported_at=timezone.now(),
        )
        defaults.update(overrides)
        return SOSRequest.objects.create(**defaults)

    def test_combined_urgency_non_medical_critical(self):
        from dispatch.services.scoring import calculate_priority_score

        sos = self._make_sos(urgency="CRITICAL", medical_urgency=False)
        result = calculate_priority_score(sos, save=False)
        self.assertEqual(result["breakdown"]["urgency"]["normalized_value"], 1.0)
        self.assertEqual(result["breakdown"]["urgency"]["contribution"], 30.0)
        self.assertTrue(0 <= result["score"] <= 100)

    def test_combined_urgency_non_medical_high(self):
        from dispatch.services.scoring import calculate_priority_score

        sos = self._make_sos(urgency="HIGH", medical_urgency=False)
        result = calculate_priority_score(sos, save=False)
        self.assertEqual(result["breakdown"]["urgency"]["normalized_value"], 0.75)
        self.assertEqual(result["breakdown"]["urgency"]["contribution"], 22.5)

    def test_combined_urgency_non_medical_medium_and_low(self):
        from dispatch.services.scoring import calculate_priority_score

        med = self._make_sos(urgency="MEDIUM", medical_urgency=False)
        low = self._make_sos(urgency="LOW", medical_urgency=False)
        med_res = calculate_priority_score(med, save=False)
        low_res = calculate_priority_score(low, save=False)
        self.assertEqual(med_res["breakdown"]["urgency"]["normalized_value"], 0.5)
        self.assertEqual(low_res["breakdown"]["urgency"]["normalized_value"], 0.25)
        self.assertGreater(med_res["score"], low_res["score"])

    def test_medical_urgency_overrides_low_declared_urgency(self):
        from dispatch.services.scoring import calculate_priority_score

        sos = self._make_sos(urgency="LOW", medical_urgency=True)
        result = calculate_priority_score(sos, save=False)
        self.assertEqual(result["breakdown"]["urgency"]["normalized_value"], 1.0)
        self.assertEqual(result["breakdown"]["urgency"]["contribution"], 30.0)

    def test_weights_and_bounds_and_explanation(self):
        from datetime import timedelta
        from django.utils import timezone
        from dispatch.services.scoring import (
            PRIORITY_WEIGHTS,
            calculate_priority_score,
            explain_priority_score,
        )

        self.assertAlmostEqual(sum(PRIORITY_WEIGHTS.values()), 1.0)
        sos = self._make_sos(
            urgency="CRITICAL",
            medical_urgency=True,
            stranded_count=20,
            children_count=10,
            elderly_count=10,
            flood_severity="EXTREME",
            confidence_score=1.0,
            reported_at=timezone.now() - timedelta(hours=12),
            validation_flags=["stale", "unverified"],
        )
        result = calculate_priority_score(sos, save=True)
        self.assertEqual(result["score"], 100.0)
        explanation = explain_priority_score(sos)
        self.assertEqual(explanation["tier"], "CRITICAL")
        self.assertTrue(explanation["summary"])
        self.assertTrue(any("Medical emergency" in r for r in explanation["reasons"]))
        self.assertTrue(any("stale" in w.lower() for w in explanation["warnings"]))


class Phase2APITests(TestCase):
    def setUp(self):
        import json
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from dispatch.models import SOSRequest
        from dispatch.services.authz import (
            ROLE_ADMIN,
            ROLE_CITIZEN,
            ROLE_COORDINATOR,
            ROLE_DISPATCHER,
            ROLE_VOLUNTEER,
        )
        from dispatch.services.scoring import calculate_priority_score

        self._json = json
        call_command("setup_roles", verbosity=0)

        User = get_user_model()
        self.citizen = User.objects.create_user("citizen1", "c1@example.com", "SafePass#123")
        self.citizen.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.citizen2 = User.objects.create_user("citizen2", "c2@example.com", "SafePass#123")
        self.citizen2.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.volunteer = User.objects.create_user("volunteer1", "v1@example.com", "SafePass#123")
        self.volunteer.groups.add(Group.objects.get(name=ROLE_VOLUNTEER))

        self.coordinator = User.objects.create_user("coord1", "co1@example.com", "SafePass#123")
        self.coordinator.groups.add(Group.objects.get(name=ROLE_COORDINATOR))

        self.dispatcher = User.objects.create_user(
            "dispatch1", "d1@example.com", "SafePass#123", is_staff=True
        )
        self.dispatcher.groups.add(Group.objects.get(name=ROLE_DISPATCHER))

        self.admin_user = User.objects.create_superuser("admin1", "a1@example.com", "SafePass#123")
        self.admin_user.groups.add(Group.objects.get(name=ROLE_ADMIN))

        # Road graph
        self.n1 = RoadNode.objects.create(name="J1", latitude=13.080, longitude=80.250)
        self.n2 = RoadNode.objects.create(name="J2", latitude=13.085, longitude=80.255)
        self.n3 = RoadNode.objects.create(name="J3", latitude=13.090, longitude=80.260)

        RoadEdge.objects.create(
            from_node=self.n1, to_node=self.n2, distance_km=1.0, water_depth_cm=15, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.n2, to_node=self.n3, distance_km=1.0, water_depth_cm=50, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.n1, to_node=self.n3, distance_km=2.5, water_depth_cm=10, is_blocked=False, is_active=True
        )

        self.hazard = Hazard.objects.create(
            name="Zone Flood",
            hazard_type="FLOOD",
            latitude=13.085,
            longitude=80.255,
            severity="HIGH",
            water_depth_cm=50,
            radius_m=300,
            is_active=True,
        )

        self.boat = RescueUnit.objects.create(
            name="Boat-A",
            unit_type=RescueUnit.UnitType.BOAT,
            latitude=self.n1.latitude,
            longitude=self.n1.longitude,
            capacity=10,
            max_depth_cm=None,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.small_truck = RescueUnit.objects.create(
            name="Truck-Small",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.n1.latitude,
            longitude=self.n1.longitude,
            capacity=4,
            max_depth_cm=30,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.big_truck = RescueUnit.objects.create(
            name="Truck-Big",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.n1.latitude,
            longitude=self.n1.longitude,
            capacity=8,
            max_depth_cm=30,
            status=RescueUnit.Status.AVAILABLE,
        )

        self.sos = SOSRequest.objects.create(
            reporter_name="Citizen One",
            reporter_phone="9876543210",
            location_name="River Colony",
            latitude=self.n3.latitude,
            longitude=self.n3.longitude,
            stranded_count=6,
            children_count=2,
            elderly_count=1,
            urgency=SOSRequest.Urgency.CRITICAL,
            medical_urgency=True,
            flood_severity=SOSRequest.FloodSeverity.HIGH,
            status=SOSRequest.Status.PENDING,
            is_complete=True,
            is_verified=True,
            confidence_score=0.95,
            reported_at=timezone.now(),
            submitted_by=self.citizen,
        )
        calculate_priority_score(self.sos, save=True)

        self.flagged_sos = SOSRequest.objects.create(
            reporter_name="Unknown",
            reporter_phone="",
            location_name="Incomplete Spot",
            latitude=self.n2.latitude,
            longitude=self.n2.longitude,
            stranded_count=3,
            status=SOSRequest.Status.FLAGGED,
            is_complete=False,
            is_verified=False,
            validation_flags=["incomplete", "unverified"],
            reported_at=timezone.now(),
            submitted_by=self.citizen2,
        )

        self.client = Client()

    def _post_json(self, client, url, payload):
        return client.post(
            url,
            data=self._json.dumps(payload),
            content_type="application/json",
        )

    def test_auth_login_email_me_and_logout(self):
        res = self.client.get("/api/auth/me/")
        self.assertEqual(res.status_code, 401)
        body = res.json()
        self.assertFalse(body["success"])
        self.assertIn("error", body)

        bad = self._post_json(self.client, "/api/auth/login/", {"username": "citizen1", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)
        self.assertFalse(bad.json()["success"])

        ok = self._post_json(self.client, "/api/auth/login/", {"email": "d1@example.com", "password": "SafePass#123"})
        self.assertEqual(ok.status_code, 200)
        data = ok.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["data"]["user"]["primary_role"], "Dispatcher")

        me = self.client.get("/api/auth/me/")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["data"]["user"]["username"], "dispatch1")

        out = self._post_json(self.client, "/api/auth/logout/", {})
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_csrf_is_enforced_on_assign_and_confirm(self):
        from django.test import Client

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.dispatcher)
        res = self._post_json(csrf_client, f"/api/sos/{self.sos.id}/assign/", {"unit_id": self.boat.id})
        self.assertEqual(res.status_code, 403)

    def test_citizen_scoping_and_phone_redaction(self):
        self.client.force_login(self.citizen)
        q = self.client.get("/api/sos/")
        self.assertEqual(q.status_code, 200)
        ids = [r["id"] for r in q.json()["data"]["results"]]
        self.assertEqual(ids, [self.sos.id])

        # Own report includes phone
        own = self.client.get(f"/api/sos/{self.sos.id}/")
        self.assertEqual(own.status_code, 200)
        self.assertEqual(own.json()["data"]["report"]["reporter_phone"], "9876543210")

        # Cannot read another citizen's report
        other = self.client.get(f"/api/sos/{self.flagged_sos.id}/")
        self.assertEqual(other.status_code, 403)

        # Citizen can submit SOS and it is validated + scored
        created = self._post_json(
            self.client,
            "/api/sos/",
            {
                "location_name": "New Bridge",
                "latitude": 13.081,
                "longitude": 80.251,
                "stranded_count": 4,
                "children_count": 1,
                "urgency": "HIGH",
                "medical_urgency": False,
                "flood_severity": "HIGH",
                "reporter_phone": "9123456789",
            },
        )
        self.assertEqual(created.status_code, 201)
        report = created.json()["data"]["report"]
        self.assertGreater(report["priority_score"], 0)
        self.assertIn("priority_explanation", report)

        # Volunteer sees all SOS but phone is redacted
        self.client.force_login(self.volunteer)
        v_detail = self.client.get(f"/api/sos/{self.sos.id}/")
        self.assertEqual(v_detail.status_code, 200)
        v_report = v_detail.json()["data"]["report"]
        self.assertTrue(v_report["phone_redacted"])
        self.assertNotIn("reporter_phone", v_report)

    def test_full_assignment_workflow_override_and_transitions(self):
        from dispatch.models import Assignment, AuditLog

        # Anonymous cannot confirm or propose
        self.assertEqual(self._post_json(self.client, f"/api/sos/{self.sos.id}/assign/", {"unit_id": self.boat.id}).status_code, 401)

        # Coordinator checks routes and sees baseline_route + eligibility
        self.client.force_login(self.coordinator)
        routes_res = self.client.get(f"/api/sos/{self.sos.id}/routes/")
        self.assertEqual(routes_res.status_code, 200)
        recs = routes_res.json()["data"]["recommendations"]
        self.assertEqual(len(recs), 3)
        by_name = {r["unit_name"]: r for r in recs}
        self.assertTrue(by_name["Boat-A"]["overall_eligible"])
        self.assertFalse(by_name["Truck-Small"]["can_accommodate"])
        self.assertFalse(by_name["Truck-Small"]["overall_eligible"])
        self.assertTrue(by_name["Truck-Big"]["overall_eligible"])
        self.assertIn("baseline_route", by_name["Boat-A"])

        # Flagged SOS cannot be proposed
        flagged_res = self._post_json(self.client, f"/api/sos/{self.flagged_sos.id}/assign/", {"unit_id": self.boat.id})
        self.assertEqual(flagged_res.status_code, 400)

        # Insufficient capacity rejected
        cap_res = self._post_json(self.client, f"/api/sos/{self.sos.id}/assign/", {"unit_id": self.small_truck.id})
        self.assertEqual(cap_res.status_code, 400)

        # Override without reason rejected
        top_unit_id = recs[0]["unit_id"]
        other_unit = self.big_truck if top_unit_id == self.boat.id else self.boat
        no_reason = self._post_json(self.client, f"/api/sos/{self.sos.id}/assign/", {"unit_id": other_unit.id})
        self.assertEqual(no_reason.status_code, 400)

        # Override WITH reason succeeds
        prop_res = self._post_json(
            self.client,
            f"/api/sos/{self.sos.id}/assign/",
            {"unit_id": other_unit.id, "override_reason": "Road access safer for demo check"},
        )
        self.assertEqual(prop_res.status_code, 201)
        assignment_id = prop_res.json()["data"]["assignment"]["id"]
        self.assertTrue(prop_res.json()["data"]["assignment"]["is_override"])

        # Duplicate proposal prevented
        dup_prop = self._post_json(self.client, f"/api/sos/{self.sos.id}/assign/", {"unit_id": self.boat.id})
        self.assertEqual(dup_prop.status_code, 409)

        # Coordinator cannot confirm (403)
        self.assertEqual(self._post_json(self.client, f"/api/assignments/{assignment_id}/confirm/", {}).status_code, 403)

        # Invalid transition PROPOSED -> COMPLETED rejected
        self.client.force_login(self.dispatcher)
        bad_trans = self._post_json(
            self.client,
            f"/api/assignments/{assignment_id}/status/",
            {"status": "COMPLETED"},
        )
        self.assertEqual(bad_trans.status_code, 400)

        # Dispatcher confirms
        conf = self._post_json(
            self.client,
            f"/api/assignments/{assignment_id}/confirm/",
            {"override_note": "Approved by dispatcher"},
        )
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["data"]["sos_status"], "ASSIGNED")
        self.assertEqual(conf.json()["data"]["unit_status"], "BUSY")

        # Assignments list & detail
        lst = self.client.get(f"/api/assignments/?status=CONFIRMED&sos_id={self.sos.id}")
        self.assertEqual(lst.status_code, 200)
        self.assertEqual(lst.json()["data"]["total_count"], 1)

        det = self.client.get(f"/api/assignments/{assignment_id}/")
        self.assertEqual(det.status_code, 200)
        self.assertTrue(len(det.json()["data"]["assignment"]["route"]) >= 2)
        self.assertTrue(len(det.json()["data"]["assignment"]["history"]) >= 2)

        # Transition CONFIRMED -> IN_PROGRESS -> COMPLETED
        in_prog = self._post_json(
            self.client,
            f"/api/assignments/{assignment_id}/status/",
            {"status": "IN_PROGRESS"},
        )
        self.assertEqual(in_prog.status_code, 200)
        self.assertEqual(in_prog.json()["data"]["unit_status"], "BUSY")

        done = self._post_json(
            self.client,
            f"/api/assignments/{assignment_id}/status/",
            {"status": "COMPLETED"},
        )
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.json()["data"]["sos_status"], "RESOLVED")
        self.assertEqual(done.json()["data"]["unit_status"], "AVAILABLE")

        # Completed -> IN_PROGRESS rejected
        reopen = self._post_json(
            self.client,
            f"/api/assignments/{assignment_id}/status/",
            {"status": "IN_PROGRESS"},
        )
        self.assertEqual(reopen.status_code, 400)

        # Audit logs exist and are read-only
        self.assertTrue(AuditLog.objects.filter(object_id=assignment_id, action="ASSIGNMENT_CONFIRMED").exists())
        self.assertEqual(self.client.post("/api/audit-logs/").status_code, 405)
        logs = self.client.get("/api/audit-logs/?object_type=Assignment&action=ASSIGNMENT_CONFIRMED")
        self.assertEqual(logs.status_code, 200)
        self.assertGreaterEqual(logs.json()["data"]["total_count"], 1)

        # DB-level partial unique constraint blocks duplicate active assignments
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Assignment.objects.create(
                    sos_request=self.flagged_sos,
                    rescue_unit=self.boat,
                    status=Assignment.Status.CONFIRMED,
                )
                Assignment.objects.create(
                    sos_request=self.sos,
                    rescue_unit=self.boat,
                    status=Assignment.Status.IN_PROGRESS,
                )

    def test_cancelled_assignment_releases_unit_and_allows_history(self):
        from dispatch.models import Assignment

        self.client.force_login(self.coordinator)
        p = self._post_json(self.client, f"/api/sos/{self.sos.id}/assign/", {"unit_id": self.boat.id})
        if p.status_code == 400:
            p = self._post_json(
                self.client,
                f"/api/sos/{self.sos.id}/assign/",
                {"unit_id": self.boat.id, "override_reason": "Testing cancel flow"},
            )
        self.assertEqual(p.status_code, 201)
        aid = p.json()["data"]["assignment"]["id"]

        self.client.force_login(self.dispatcher)
        c = self._post_json(self.client, f"/api/assignments/{aid}/status/", {"status": "CONFIRMED"})
        self.assertEqual(c.status_code, 200)
        cancel = self._post_json(self.client, f"/api/assignments/{aid}/status/", {"status": "CANCELLED"})
        self.assertEqual(cancel.status_code, 200)
        self.assertEqual(cancel.json()["data"]["unit_status"], "AVAILABLE")
        self.assertEqual(cancel.json()["data"]["sos_status"], "VERIFIED")

        # Cancelled rows don't violate partial unique constraint
        Assignment.objects.create(
            sos_request=self.sos,
            rescue_unit=self.boat,
            status=Assignment.Status.CANCELLED,
        )

    def test_map_field_reports_analytics_and_admin_users(self):
        # Volunteer submits field report & reads map
        self.client.force_login(self.volunteer)
        fr = self._post_json(
            self.client,
            "/api/field-reports/",
            {
                "sos_id": self.sos.id,
                "report_type": "FLOOD_DEPTH",
                "location_name": "Bridge Point",
                "estimated_water_depth_cm": 55,
                "road_blocked": True,
                "notes": "Water rising fast",
            },
        )
        self.assertEqual(fr.status_code, 201)
        fr_list = self.client.get("/api/field-reports/?road_blocked=true")
        self.assertEqual(fr_list.status_code, 200)
        self.assertEqual(fr_list.json()["data"]["total_count"], 1)

        m = self.client.get("/api/map/")
        self.assertEqual(m.status_code, 200)
        self.assertTrue(m.json()["data"]["is_synthetic_demo"])
        self.assertEqual(len(m.json()["data"]["nodes"]), 3)
        self.assertNotIn("reporter_phone", m.json()["data"]["sos_requests"][0])

        # Volunteer blocked from analytics & admin users
        self.assertEqual(self.client.get("/api/analytics/").status_code, 403)
        self.assertEqual(self.client.get("/api/admin/users/").status_code, 403)

        # Coordinator reads analytics
        self.client.force_login(self.coordinator)
        an = self.client.get("/api/analytics/")
        self.assertEqual(an.status_code, 200)
        self.assertTrue(an.json()["data"]["is_synthetic_demo"])
        self.assertEqual(an.json()["data"]["summary"]["total_sos"], 2)

        # Admin manages users
        self.client.force_login(self.admin_user)
        new_u = self._post_json(
            self.client,
            "/api/admin/users/",
            {
                "username": "new_coord",
                "email": "nc@example.com",
                "password": "ComplexPassword!987",
                "role": "Rescue Coordinator",
            },
        )
        self.assertEqual(new_u.status_code, 201)
        uid = new_u.json()["data"]["user"]["id"]
        upd = self._post_json(self.client, f"/api/admin/users/{uid}/", {"role": "Dispatcher", "is_active": False})
        self.assertEqual(upd.status_code, 200)
        self.assertFalse(upd.json()["data"]["user"]["is_active"])
        self.assertEqual(upd.json()["data"]["user"]["primary_role"], "Dispatcher")

        # Admin cannot deactivate self
        self_deact = self._post_json(self.client, f"/api/admin/users/{self.admin_user.id}/", {"is_active": False})
        self.assertEqual(self_deact.status_code, 400)


class Phase3FrontendTests(TestCase):
    def setUp(self):
        import json
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from django.test import Client
        from dispatch.services.authz import (
            ROLE_ADMIN,
            ROLE_CITIZEN,
            ROLE_COORDINATOR,
            ROLE_DISPATCHER,
            ROLE_VOLUNTEER,
        )

        self._json = json
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.citizen = User.objects.create_user("fe_citizen", "fc@example.com", "SafePass#123")
        self.citizen.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.volunteer = User.objects.create_user("fe_volunteer", "fv@example.com", "SafePass#123")
        self.volunteer.groups.add(Group.objects.get(name=ROLE_VOLUNTEER))

        self.coordinator = User.objects.create_user("fe_coord", "fco@example.com", "SafePass#123")
        self.coordinator.groups.add(Group.objects.get(name=ROLE_COORDINATOR))

        self.dispatcher = User.objects.create_user(
            "fe_dispatch", "fd@example.com", "SafePass#123", is_staff=True
        )
        self.dispatcher.groups.add(Group.objects.get(name=ROLE_DISPATCHER))

        self.admin_user = User.objects.create_superuser("fe_admin", "fa@example.com", "SafePass#123")
        self.admin_user.groups.add(Group.objects.get(name=ROLE_ADMIN))

        self.client = Client()

    def test_root_and_login_page_render(self):
        res = self.client.get("/")
        self.assertRedirects(res, "/login/")

        login_res = self.client.get("/login/")
        self.assertEqual(login_res.status_code, 200)
        html = login_res.content.decode("utf-8")
        self.assertIn("SYNTHETIC DEMONSTRATION DATA", html)
        self.assertIn('id="login-form"', html)
        self.assertIn('id="toggle-password"', html)
        self.assertIn('name="csrf-token"', html)
        self.assertIn("csrftoken", login_res.cookies)

    def test_csrf_protected_login_and_logout_flow(self):
        from django.test import Client

        client = Client(enforce_csrf_checks=True)
        login_page = client.get("/login/")
        csrf = login_page.cookies["csrftoken"].value

        # Missing CSRF token rejected
        no_csrf = client.post(
            "/api/auth/login/",
            data=self._json.dumps({"username": "fe_admin", "password": "SafePass#123"}),
            content_type="application/json",
        )
        self.assertEqual(no_csrf.status_code, 403)

        # Valid CSRF token succeeds
        login_ok = client.post(
            "/api/auth/login/",
            data=self._json.dumps({"username": "fe_admin", "password": "SafePass#123"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(login_ok.status_code, 200)
        self.assertEqual(login_ok.json()["data"]["user"]["redirect_url"], "/dashboard/")

        # Authenticated dashboard renders
        dash = client.get("/dashboard/")
        self.assertEqual(dash.status_code, 200)
        self.assertIn("fe_admin", dash.content.decode("utf-8"))
        self.assertIn("Administrator", dash.content.decode("utf-8"))

        # Logout rotates session and blocks dashboard afterward
        csrf_after_login = dash.cookies["csrftoken"].value if "csrftoken" in dash.cookies else csrf
        out = client.post(
            "/api/auth/logout/",
            data=self._json.dumps({}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_after_login,
        )
        self.assertEqual(out.status_code, 200)
        self.assertRedirects(client.get("/dashboard/"), "/login/?next=/dashboard/")

    def test_role_based_navigation_and_route_authorization(self):
        # Citizen sees only SOS Requests
        self.client.force_login(self.citizen)
        self.assertRedirects(self.client.get("/"), "/sos/")
        sos_page = self.client.get("/sos/")
        self.assertEqual(sos_page.status_code, 200)
        html = sos_page.content.decode("utf-8")
        self.assertIn('href="/sos/"', html)
        self.assertNotIn('href="/audit-logs/"', html)
        self.assertNotIn('href="/admin-users/"', html)
        self.assertEqual(self.client.get("/assignments/").status_code, 403)
        self.assertEqual(self.client.get("/audit-logs/").status_code, 403)
        self.assertEqual(self.client.get("/admin-users/").status_code, 403)

        # Volunteer sees field reports, map, units, SOS; blocked from assignments/audit/admin
        self.client.force_login(self.volunteer)
        self.assertRedirects(self.client.get("/"), "/field-reports/")
        fr_html = self.client.get("/field-reports/").content.decode("utf-8")
        self.assertIn('href="/map/"', fr_html)
        self.assertIn('href="/units/"', fr_html)
        self.assertNotIn('href="/assignments/"', fr_html)
        self.assertNotIn('href="/audit-logs/"', fr_html)
        self.assertEqual(self.client.get("/assignments/").status_code, 403)

        # Coordinator sees dashboard, assignments, analytics; blocked from audit/admin
        self.client.force_login(self.coordinator)
        co_html = self.client.get("/dashboard/").content.decode("utf-8")
        self.assertIn('href="/assignments/"', co_html)
        self.assertIn('href="/analytics/"', co_html)
        self.assertNotIn('href="/audit-logs/"', co_html)
        self.assertEqual(self.client.get("/audit-logs/").status_code, 403)
        self.assertEqual(self.client.get("/admin-users/").status_code, 403)

        # Dispatcher sees audit logs; blocked from admin-users
        self.client.force_login(self.dispatcher)
        di_html = self.client.get("/dashboard/").content.decode("utf-8")
        self.assertIn('href="/audit-logs/"', di_html)
        self.assertNotIn('href="/admin-users/"', di_html)
        self.assertEqual(self.client.get("/audit-logs/").status_code, 200)
        self.assertEqual(self.client.get("/admin-users/").status_code, 403)

        # Administrator accesses all routes including dispatcher & admin functionality
        self.client.force_login(self.admin_user)
        ad_html = self.client.get("/dashboard/").content.decode("utf-8")
        for url in [
            "/dashboard/",
            "/sos/",
            "/map/",
            "/units/",
            "/assignments/",
            "/field-reports/",
            "/analytics/",
            "/audit-logs/",
            "/admin-users/",
        ]:
            self.assertIn(f'href="{url}"', ad_html)
            self.assertEqual(self.client.get(url).status_code, 200)


class Phase4Tests(TestCase):
    def setUp(self):
        import json
        from datetime import timedelta
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from dispatch.models import Assignment, SOSRequest
        from dispatch.services.authz import (
            ROLE_ADMIN,
            ROLE_CITIZEN,
            ROLE_COORDINATOR,
            ROLE_DISPATCHER,
            ROLE_VOLUNTEER,
        )
        from dispatch.services.scoring import calculate_priority_score

        self._json = json
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.citizen = User.objects.create_user("p4_citizen", "p4c@example.com", "SafePass#123")
        self.citizen.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.volunteer = User.objects.create_user("p4_volunteer", "p4v@example.com", "SafePass#123")
        self.volunteer.groups.add(Group.objects.get(name=ROLE_VOLUNTEER))

        self.coordinator = User.objects.create_user("p4_coord", "p4co@example.com", "SafePass#123")
        self.coordinator.groups.add(Group.objects.get(name=ROLE_COORDINATOR))

        self.dispatcher = User.objects.create_user(
            "p4_dispatch", "p4d@example.com", "SafePass#123", is_staff=True
        )
        self.dispatcher.groups.add(Group.objects.get(name=ROLE_DISPATCHER))

        self.admin_user = User.objects.create_superuser("p4_admin", "p4a@example.com", "SafePass#123")
        self.admin_user.groups.add(Group.objects.get(name=ROLE_ADMIN))

        now = timezone.now()
        self.sos_crit = SOSRequest.objects.create(
            reporter_name="Meera",
            reporter_phone="9876500001",
            location_name="Harbor Street",
            latitude=13.081,
            longitude=80.251,
            stranded_count=10,
            children_count=4,
            elderly_count=2,
            urgency=SOSRequest.Urgency.CRITICAL,
            medical_urgency=True,
            flood_severity=SOSRequest.FloodSeverity.EXTREME,
            status=SOSRequest.Status.PENDING,
            is_complete=True,
            is_verified=True,
            confidence_score=0.95,
            reported_at=now - timedelta(hours=3),
            submitted_by=self.citizen,
        )
        calculate_priority_score(self.sos_crit, now=now, save=True)

        self.sos_dup = SOSRequest.objects.create(
            reporter_name="Ravi",
            reporter_phone="9876500002",
            location_name="Harbor Street",
            latitude=13.081,
            longitude=80.251,
            stranded_count=10,
            urgency=SOSRequest.Urgency.HIGH,
            medical_urgency=False,
            flood_severity=SOSRequest.FloodSeverity.HIGH,
            status=SOSRequest.Status.FLAGGED,
            is_complete=True,
            is_verified=False,
            validation_flags=["possible_duplicate", "unverified"],
            duplicate_of=self.sos_crit,
            confidence_score=0.70,
            reported_at=now - timedelta(hours=2),
        )
        calculate_priority_score(self.sos_dup, now=now, save=True)

        self.sos_low = SOSRequest.objects.create(
            reporter_name="Kiran",
            reporter_phone="9876500003",
            location_name="Hill Park",
            latitude=13.095,
            longitude=80.285,
            stranded_count=2,
            urgency=SOSRequest.Urgency.LOW,
            medical_urgency=False,
            flood_severity=SOSRequest.FloodSeverity.LOW,
            status=SOSRequest.Status.VERIFIED,
            is_complete=True,
            is_verified=True,
            confidence_score=0.80,
            reported_at=now - timedelta(minutes=10),
        )
        calculate_priority_score(self.sos_low, now=now, save=True)

        self.unit_avail = RescueUnit.objects.create(
            name="P4-Boat-1",
            unit_type=RescueUnit.UnitType.BOAT,
            latitude=13.080,
            longitude=80.250,
            capacity=12,
            max_depth_cm=None,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.unit_busy = RescueUnit.objects.create(
            name="P4-Truck-1",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=13.082,
            longitude=80.252,
            capacity=8,
            max_depth_cm=30,
            status=RescueUnit.Status.BUSY,
        )
        self.unit_offline = RescueUnit.objects.create(
            name="P4-Truck-2",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=13.084,
            longitude=80.254,
            capacity=6,
            max_depth_cm=30,
            status=RescueUnit.Status.OFFLINE,
        )

        self.assignment = Assignment.objects.create(
            sos_request=self.sos_crit,
            rescue_unit=self.unit_busy,
            assigned_by=self.dispatcher,
            status=Assignment.Status.IN_PROGRESS,
            route_cost=2.4,
            baseline_cost=2.0,
            max_route_depth_cm=25.0,
        )

        self.client = Client()

    def _post_json(self, client, url, payload):
        return client.post(
            url,
            data=self._json.dumps(payload),
            content_type="application/json",
        )

    def test_dashboard_page_and_live_analytics_metrics(self):
        # Citizen blocked from dashboard HTML and analytics API
        self.client.force_login(self.citizen)
        self.assertEqual(self.client.get("/dashboard/").status_code, 403)
        self.assertEqual(self.client.get("/api/analytics/").status_code, 403)

        # Coordinator sees dashboard and exact live metrics
        self.client.force_login(self.coordinator)
        page = self.client.get("/dashboard/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("dashboard.js", page.content.decode("utf-8"))

        res = self.client.get("/api/analytics/")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        summary = data["summary"]
        self.assertEqual(summary["total_sos"], 3)
        self.assertEqual(summary["pending_sos"], 1)
        self.assertEqual(summary["verified_sos"], 1)
        self.assertEqual(summary["flagged_sos"], 1)
        self.assertEqual(summary["available_units"], 1)
        self.assertEqual(summary["busy_units"], 1)
        self.assertEqual(summary["offline_units"], 1)
        self.assertEqual(summary["active_assignments"], 1)
        self.assertTrue(len(data["high_priority_sos"]) >= 2)
        self.assertEqual(data["high_priority_sos"][0]["id"], self.sos_crit.id)

    def test_sos_list_pagination_search_filters_and_sorting(self):
        self.client.force_login(self.coordinator)
        page = self.client.get("/sos/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("sos_list.js", page.content.decode("utf-8"))

        # Pagination
        p1 = self.client.get("/api/sos/?page=1&page_size=2&sort=priority").json()["data"]
        self.assertEqual(p1["total_count"], 3)
        self.assertEqual(p1["returned_count"], 2)
        self.assertTrue(p1["has_next"])
        self.assertFalse(p1["has_previous"])
        self.assertEqual(p1["results"][0]["id"], self.sos_crit.id)

        p2 = self.client.get("/api/sos/?page=2&page_size=2&sort=priority").json()["data"]
        self.assertEqual(p2["returned_count"], 1)
        self.assertFalse(p2["has_next"])
        self.assertTrue(p2["has_previous"])

        # Search and filters
        by_q = self.client.get("/api/sos/?q=Hill").json()["data"]
        self.assertEqual([r["id"] for r in by_q["results"]], [self.sos_low.id])

        by_status = self.client.get("/api/sos/?status=FLAGGED").json()["data"]
        self.assertEqual([r["id"] for r in by_status["results"]], [self.sos_dup.id])

        by_med = self.client.get("/api/sos/?medical_urgency=true").json()["data"]
        self.assertEqual([r["id"] for r in by_med["results"]], [self.sos_crit.id])

        by_sev = self.client.get("/api/sos/?flood_severity=LOW").json()["data"]
        self.assertEqual([r["id"] for r in by_sev["results"]], [self.sos_low.id])

        by_sort = self.client.get("/api/sos/?sort=priority_asc").json()["data"]
        self.assertEqual(by_sort["results"][0]["id"], self.sos_low.id)

    def test_sos_submission_validation_and_csrf(self):
        from datetime import timedelta
        from django.test import Client
        from django.utils import timezone

        csrf_client = Client(enforce_csrf_checks=True)
        login_page = csrf_client.get("/login/")
        csrf = login_page.cookies["csrftoken"].value
        csrf_client.post(
            "/api/auth/login/",
            data=self._json.dumps({"username": "p4_citizen", "password": "SafePass#123"}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        form_page = csrf_client.get("/sos/submit/")
        self.assertEqual(form_page.status_code, 200)
        self.assertIn("sos_submit.js", form_page.content.decode("utf-8"))
        active_csrf = form_page.cookies.get("csrftoken").value if "csrftoken" in form_page.cookies else csrf

        # Missing CSRF rejected
        self.assertEqual(
            self._post_json(csrf_client, "/api/sos/", {"location_name": "X"}).status_code,
            403,
        )

        # Validation failures
        def post_csrf(payload):
            return csrf_client.post(
                "/api/sos/",
                data=self._json.dumps(payload),
                content_type="application/json",
                HTTP_X_CSRFTOKEN=active_csrf,
            )

        self.assertEqual(post_csrf({"latitude": 13.08, "longitude": 80.25, "stranded_count": 2}).status_code, 400)
        self.assertEqual(
            post_csrf({"location_name": "BadLat", "latitude": 99, "longitude": 80.25, "stranded_count": 2}).status_code,
            400,
        )
        self.assertEqual(
            post_csrf({
                "location_name": "BadVuln",
                "latitude": 13.08,
                "longitude": 80.25,
                "stranded_count": 2,
                "children_count": 2,
                "elderly_count": 1,
            }).status_code,
            400,
        )
        self.assertEqual(
            post_csrf({
                "location_name": "Future",
                "latitude": 13.08,
                "longitude": 80.25,
                "stranded_count": 2,
                "reported_at": (timezone.now() + timedelta(hours=2)).isoformat(),
            }).status_code,
            400,
        )

        # Incomplete phone is saved & flagged, NEVER discarded
        incomplete = post_csrf({
            "location_name": "No Phone Spot",
            "latitude": 13.089,
            "longitude": 80.269,
            "stranded_count": 3,
            "urgency": "HIGH",
            "medical_urgency": False,
            "flood_severity": "HIGH",
            "reporter_phone": "",
        })
        self.assertEqual(incomplete.status_code, 201)
        inc_report = incomplete.json()["data"]["report"]
        self.assertEqual(inc_report["status"], "FLAGGED")
        self.assertIn("incomplete", inc_report["validation_flags"])
        self.assertGreater(inc_report["priority_score"], 0)

    def test_sos_detail_score_explanation_duplicates_and_assignments(self):
        # Citizen cannot open someone else's SOS detail page
        self.client.force_login(self.citizen)
        self.assertEqual(self.client.get(f"/sos/{self.sos_crit.id}/").status_code, 200)
        self.assertEqual(self.client.get(f"/sos/{self.sos_low.id}/").status_code, 403)

        # Coordinator gets full explanation, all 6 factors, duplicate link, and assignment
        self.client.force_login(self.coordinator)
        detail_page = self.client.get(f"/sos/{self.sos_crit.id}/")
        self.assertEqual(detail_page.status_code, 200)
        self.assertIn("sos_detail.js", detail_page.content.decode("utf-8"))

        crit_data = self.client.get(f"/api/sos/{self.sos_crit.id}/").json()["data"]["report"]
        breakdown = crit_data["score_breakdown"]
        expected_factors = {"urgency", "vulnerability", "headcount", "severity", "wait_time", "confidence"}
        self.assertEqual(set(breakdown.keys()), expected_factors)
        summed = round(sum(v["contribution"] for v in breakdown.values()), 2)
        self.assertAlmostEqual(summed, crit_data["priority_score"], delta=0.05)
        self.assertIn("summary", crit_data["priority_explanation"])
        self.assertEqual(len(crit_data["possible_duplicates"]), 1)
        self.assertEqual(crit_data["possible_duplicates"][0]["id"], self.sos_dup.id)
        self.assertEqual(len(crit_data["assignments"]), 1)
        self.assertEqual(crit_data["assignments"][0]["id"], self.assignment.id)

        # Duplicate report links back to original
        dup_data = self.client.get(f"/api/sos/{self.sos_dup.id}/").json()["data"]["report"]
        self.assertEqual(dup_data["duplicate_of"]["id"], self.sos_crit.id)

        # Volunteer sees redacted phone and no assignments array
        self.client.force_login(self.volunteer)
        vol_data = self.client.get(f"/api/sos/{self.sos_crit.id}/").json()["data"]["report"]
        self.assertTrue(vol_data["phone_redacted"])
        self.assertNotIn("reporter_phone", vol_data)
        self.assertNotIn("assignments", vol_data)


class Phase5MapAndRoutingTests(TestCase):
    def setUp(self):
        import json
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from dispatch.models import SOSRequest
        from dispatch.services.authz import (
            ROLE_ADMIN,
            ROLE_CITIZEN,
            ROLE_COORDINATOR,
            ROLE_DISPATCHER,
            ROLE_VOLUNTEER,
        )
        from dispatch.services.scoring import calculate_priority_score

        self._json = json
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.citizen = User.objects.create_user("p5_citizen", "p5c@example.com", "SafePass#123")
        self.citizen.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.volunteer = User.objects.create_user("p5_volunteer", "p5v@example.com", "SafePass#123")
        self.volunteer.groups.add(Group.objects.get(name=ROLE_VOLUNTEER))

        self.coordinator = User.objects.create_user("p5_coord", "p5co@example.com", "SafePass#123")
        self.coordinator.groups.add(Group.objects.get(name=ROLE_COORDINATOR))

        self.dispatcher = User.objects.create_user(
            "p5_dispatch", "p5d@example.com", "SafePass#123", is_staff=True
        )
        self.dispatcher.groups.add(Group.objects.get(name=ROLE_DISPATCHER))

        self.admin_user = User.objects.create_superuser("p5_admin", "p5a@example.com", "SafePass#123")
        self.admin_user.groups.add(Group.objects.get(name=ROLE_ADMIN))

        # Road network:
        # J1 -> J2 (1.0 km, 55 cm deep, inside Flood Hazard) -> J4 (1.0 km, 5 cm) [shortest = 2.0 km, deep & hazardous]
        # J1 -> J3 (1.4 km, 10 cm) -> J4 (1.4 km, 10 cm) [risk-aware detour = 2.8 km, shallow & safe for trucks]
        # J1 -> J4 (0.8 km, BLOCKED) [must always be excluded]
        # J5 isolated node (unreachable)
        self.j1 = RoadNode.objects.create(name="P5-J1", latitude=13.080, longitude=80.250)
        self.j2 = RoadNode.objects.create(name="P5-J2", latitude=13.085, longitude=80.255)
        self.j3 = RoadNode.objects.create(name="P5-J3", latitude=13.080, longitude=80.262)
        self.j4 = RoadNode.objects.create(name="P5-J4", latitude=13.090, longitude=80.265)
        self.j5 = RoadNode.objects.create(name="P5-J5-Isolated", latitude=13.110, longitude=80.295)

        RoadEdge.objects.create(
            from_node=self.j1, to_node=self.j2, distance_km=1.0, water_depth_cm=55, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.j2, to_node=self.j4, distance_km=1.0, water_depth_cm=5, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.j1, to_node=self.j3, distance_km=1.4, water_depth_cm=10, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.j3, to_node=self.j4, distance_km=1.4, water_depth_cm=10, is_blocked=False, is_active=True
        )
        self.blocked_edge = RoadEdge.objects.create(
            from_node=self.j1, to_node=self.j4, distance_km=0.8, water_depth_cm=0, is_blocked=True, is_active=True
        )

        self.hazard = Hazard.objects.create(
            name="P5-Extreme-Flood",
            hazard_type=Hazard.HazardType.FLOOD,
            latitude=13.0825,
            longitude=80.2525,
            severity=SOSRequest.FloodSeverity.EXTREME,
            water_depth_cm=85,
            radius_m=500,
            description="Synthetic extreme flood zone",
            is_active=True,
        )

        self.boat_avail = RescueUnit.objects.create(
            name="P5-Boat-Avail",
            unit_type=RescueUnit.UnitType.BOAT,
            latitude=self.j1.latitude,
            longitude=self.j1.longitude,
            capacity=10,
            max_depth_cm=None,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.truck_avail = RescueUnit.objects.create(
            name="P5-Truck-Avail",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.j1.latitude,
            longitude=self.j1.longitude,
            capacity=6,
            max_depth_cm=30,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.truck_small = RescueUnit.objects.create(
            name="P5-Truck-Small",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.j1.latitude,
            longitude=self.j1.longitude,
            capacity=2,
            max_depth_cm=30,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.boat_busy = RescueUnit.objects.create(
            name="P5-Boat-Busy",
            unit_type=RescueUnit.UnitType.BOAT,
            latitude=self.j1.latitude,
            longitude=self.j1.longitude,
            capacity=12,
            max_depth_cm=None,
            status=RescueUnit.Status.BUSY,
        )

        self.sos_reachable = SOSRequest.objects.create(
            reporter_name="Caller A",
            reporter_phone="9900011122",
            location_name="P5 Reachable Sector",
            latitude=self.j4.latitude,
            longitude=self.j4.longitude,
            stranded_count=5,
            urgency=SOSRequest.Urgency.CRITICAL,
            medical_urgency=True,
            flood_severity=SOSRequest.FloodSeverity.HIGH,
            status=SOSRequest.Status.PENDING,
            is_complete=True,
            is_verified=True,
            confidence_score=0.95,
            reported_at=timezone.now(),
        )
        calculate_priority_score(self.sos_reachable, save=True)

        self.sos_isolated = SOSRequest.objects.create(
            reporter_name="Caller B",
            reporter_phone="9900011133",
            location_name="P5 Cut-Off Island",
            latitude=self.j5.latitude,
            longitude=self.j5.longitude,
            stranded_count=4,
            urgency=SOSRequest.Urgency.HIGH,
            medical_urgency=False,
            flood_severity=SOSRequest.FloodSeverity.EXTREME,
            status=SOSRequest.Status.PENDING,
            is_complete=True,
            is_verified=True,
            confidence_score=0.9,
            reported_at=timezone.now(),
        )
        calculate_priority_score(self.sos_isolated, save=True)

        self.client = Client()

    def test_map_page_and_api_permissions_and_data_structure(self):
        # Anonymous rejected
        self.assertEqual(self.client.get("/api/map/").status_code, 401)
        self.assertRedirects(self.client.get("/map/"), "/login/?next=/map/")

        # Citizen blocked from /map/ and /api/map/ and /routes/
        self.client.force_login(self.citizen)
        self.assertEqual(self.client.get("/map/").status_code, 403)
        self.assertEqual(self.client.get("/api/map/").status_code, 403)
        self.assertEqual(self.client.get(f"/api/sos/{self.sos_reachable.id}/routes/").status_code, 403)

        # Volunteer can inspect read-only map & API, WITHOUT route generation controls or phone PII
        self.client.force_login(self.volunteer)
        vol_page = self.client.get("/map/")
        self.assertEqual(vol_page.status_code, 200)
        vol_html = vol_page.content.decode("utf-8")
        self.assertIn("leaflet", vol_html.lower())
        self.assertIn('data-can-view-routes="false"', vol_html)
        self.assertNotIn('id="generate-routes-btn"', vol_html)
        self.assertNotIn('id="propose-from-map-btn"', vol_html)
        self.assertEqual(self.client.get(f"/api/sos/{self.sos_reachable.id}/routes/").status_code, 403)
        self.assertEqual(
            self.client.post(
                f"/api/sos/{self.sos_reachable.id}/assign/",
                data=self._json.dumps({"unit_id": self.boat_avail.id}),
                content_type="application/json",
            ).status_code,
            403,
        )

        vol_map = self.client.get("/api/map/")
        self.assertEqual(vol_map.status_code, 200)
        mdata = vol_map.json()["data"]
        self.assertTrue(mdata["is_synthetic_demo"])
        self.assertFalse(mdata["can_generate_routes"])
        self.assertEqual(len(mdata["nodes"]), 5)
        self.assertEqual(len(mdata["edges"]), 5)
        self.assertEqual(sum(1 for e in mdata["edges"] if e["is_blocked"]), 1)
        self.assertEqual(len(mdata["hazards"]), 1)
        self.assertEqual(mdata["hazards"][0]["severity"], "EXTREME")
        self.assertEqual(mdata["hazards"][0]["water_depth_cm"], 85)
        self.assertEqual(len(mdata["units"]), 4)
        self.assertNotIn("reporter_phone", mdata["sos_requests"][0])

        # Dispatcher accesses map with route controls enabled
        self.client.force_login(self.dispatcher)
        disp_page = self.client.get(f"/map/?sos_id={self.sos_reachable.id}")
        self.assertEqual(disp_page.status_code, 200)
        disp_html = disp_page.content.decode("utf-8")
        self.assertIn('data-can-view-routes="true"', disp_html)
        self.assertIn('id="generate-routes-btn"', disp_html)
        self.assertIn(f'data-initial-sos-id="{self.sos_reachable.id}"', disp_html)

    def test_route_recommendations_comparison_depth_limits_and_unavailable_units(self):
        from dispatch.models import Assignment

        self.client.force_login(self.dispatcher)

        # Default mode excludes BUSY unit from recommendations and lists it in unavailable_units
        res = self.client.get(f"/api/sos/{self.sos_reachable.id}/routes/")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertTrue(data["has_eligible_unit"])
        self.assertTrue(data["has_valid_route"])
        self.assertIsNone(data["no_safe_route_notice"])
        self.assertEqual(data["available_units_checked"], 3)
        self.assertEqual(len(data["unavailable_units"]), 1)
        self.assertEqual(data["unavailable_units"][0]["unit_name"], "P5-Boat-Busy")
        self.assertFalse(data["unavailable_units"][0]["is_recommended"])

        # Route generation never auto-creates or auto-confirms an assignment
        self.assertEqual(Assignment.objects.count(), 0)

        # include_unavailable=true returns all 4 units with explicit rejection reasons
        full_res = self.client.get(
            f"/api/sos/{self.sos_reachable.id}/routes/?include_unavailable=true"
        ).json()["data"]
        recs = {r["unit_name"]: r for r in full_res["recommendations"]}
        self.assertEqual(len(recs), 4)

        # Boat-Avail takes the risk-aware detour (J1 -> J3 -> J4) instead of shorter J1 -> J2 -> J4 (55 cm + EXTREME hazard)
        boat = recs["P5-Boat-Avail"]
        self.assertTrue(boat["overall_eligible"])
        self.assertTrue(boat["is_recommended"])
        self.assertEqual(boat["route_node_ids"], [self.j1.id, self.j3.id, self.j4.id])
        self.assertEqual(boat["baseline_route_node_ids"], [self.j1.id, self.j2.id, self.j4.id])
        self.assertGreater(boat["detour_km"], 0)
        self.assertLess(boat["risk_cost"], boat["baseline_risk_cost"])
        self.assertIn("detour", boat["route_explanation"].lower())
        self.assertIn("start_coords", boat)
        self.assertIn("destination_coords", boat)
        self.assertNotIn(self.blocked_edge.to_node_id, [boat["route_node_ids"][1]])

        # Truck-Avail cannot use J1->J2 (55 cm > 30 cm depth limit), so both paths use J1->J3->J4 (10 cm)
        truck = recs["P5-Truck-Avail"]
        self.assertTrue(truck["overall_eligible"])
        self.assertEqual(truck["route_node_ids"], [self.j1.id, self.j3.id, self.j4.id])
        self.assertLessEqual(truck["max_water_depth_cm"], 30)

        # Truck-Small has a passable route, but insufficient capacity (2 < 5) -> rejected
        small = recs["P5-Truck-Small"]
        self.assertTrue(small["route_available"])
        self.assertFalse(small["can_accommodate"])
        self.assertFalse(small["overall_eligible"])
        self.assertFalse(small["is_recommended"])
        self.assertTrue(any("capacity" in msg.lower() for msg in small["eligibility_reasons"]))

        # Boat-Busy is unavailable -> rejected & never given a valid route
        busy = recs["P5-Boat-Busy"]
        self.assertFalse(busy["unit_available"])
        self.assertFalse(busy["route_available"])
        self.assertFalse(busy["overall_eligible"])
        self.assertFalse(busy["is_recommended"])
        self.assertTrue(any("busy" in msg.lower() for msg in busy["eligibility_reasons"]))

    def test_no_safe_route_and_csrf_protection(self):
        from django.test import Client

        self.client.force_login(self.dispatcher)
        res = self.client.get(f"/api/sos/{self.sos_isolated.id}/routes/?include_unavailable=true")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertFalse(data["has_valid_route"])
        self.assertFalse(data["has_eligible_unit"])
        self.assertTrue(data["no_safe_route_notice"])
        for rec in data["recommendations"]:
            self.assertFalse(rec["route_available"])
            self.assertFalse(rec["overall_eligible"])
            self.assertFalse(rec["is_recommended"])
            self.assertTrue(rec["route_explanation"])

        # CSRF check on proposal from map
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.dispatcher)
        no_csrf = csrf_client.post(
            f"/api/sos/{self.sos_reachable.id}/assign/",
            data=self._json.dumps({"unit_id": self.boat_avail.id}),
            content_type="application/json",
        )
        self.assertEqual(no_csrf.status_code, 403)

        map_page = csrf_client.get("/map/")
        csrf = map_page.cookies["csrftoken"].value
        ok_prop = csrf_client.post(
            f"/api/sos/{self.sos_reachable.id}/assign/",
            data=self._json.dumps({"unit_id": self.boat_avail.id}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(ok_prop.status_code, 201)
        self.assertEqual(ok_prop.json()["data"]["assignment"]["status"], "PROPOSED")


class Phase6UnitsAndAssignmentsTests(TestCase):
    def setUp(self):
        import json
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from dispatch.models import SOSRequest
        from dispatch.services.authz import (
            ROLE_ADMIN,
            ROLE_CITIZEN,
            ROLE_COORDINATOR,
            ROLE_DISPATCHER,
            ROLE_VOLUNTEER,
        )
        from dispatch.services.scoring import calculate_priority_score

        self._json = json
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.citizen = User.objects.create_user("p6_citizen", "p6c@example.com", "SafePass#123")
        self.citizen.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.volunteer = User.objects.create_user("p6_volunteer", "p6v@example.com", "SafePass#123")
        self.volunteer.groups.add(Group.objects.get(name=ROLE_VOLUNTEER))

        self.coordinator = User.objects.create_user("p6_coord", "p6co@example.com", "SafePass#123")
        self.coordinator.groups.add(Group.objects.get(name=ROLE_COORDINATOR))

        self.dispatcher = User.objects.create_user(
            "p6_dispatch", "p6d@example.com", "SafePass#123", is_staff=True
        )
        self.dispatcher.groups.add(Group.objects.get(name=ROLE_DISPATCHER))

        self.admin_user = User.objects.create_superuser("p6_admin", "p6a@example.com", "SafePass#123")
        self.admin_user.groups.add(Group.objects.get(name=ROLE_ADMIN))

        self.n1 = RoadNode.objects.create(name="P6-N1", latitude=13.080, longitude=80.250)
        self.n2 = RoadNode.objects.create(name="P6-N2", latitude=13.085, longitude=80.255)
        self.n3 = RoadNode.objects.create(name="P6-N3", latitude=13.090, longitude=80.260)

        RoadEdge.objects.create(
            from_node=self.n1, to_node=self.n2, distance_km=1.0, water_depth_cm=25, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.n2, to_node=self.n3, distance_km=1.0, water_depth_cm=25, is_blocked=False, is_active=True
        )
        RoadEdge.objects.create(
            from_node=self.n1, to_node=self.n3, distance_km=2.6, water_depth_cm=10, is_blocked=False, is_active=True
        )

        self.boat = RescueUnit.objects.create(
            name="P6-Boat-1",
            unit_type=RescueUnit.UnitType.BOAT,
            latitude=self.n1.latitude,
            longitude=self.n1.longitude,
            capacity=10,
            max_depth_cm=None,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.truck = RescueUnit.objects.create(
            name="P6-Truck-1",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.n1.latitude,
            longitude=self.n1.longitude,
            capacity=6,
            max_depth_cm=30,
            status=RescueUnit.Status.AVAILABLE,
        )
        self.offline_unit = RescueUnit.objects.create(
            name="P6-Truck-Offline",
            unit_type=RescueUnit.UnitType.TRUCK,
            latitude=self.n1.latitude,
            longitude=self.n1.longitude,
            capacity=8,
            max_depth_cm=30,
            status=RescueUnit.Status.OFFLINE,
        )

        self.sos_verified = SOSRequest.objects.create(
            reporter_name="Priya",
            reporter_phone="9800000001",
            location_name="P6 Verified Zone",
            latitude=self.n3.latitude,
            longitude=self.n3.longitude,
            stranded_count=5,
            urgency=SOSRequest.Urgency.CRITICAL,
            medical_urgency=True,
            flood_severity=SOSRequest.FloodSeverity.HIGH,
            status=SOSRequest.Status.VERIFIED,
            is_complete=True,
            is_verified=True,
            confidence_score=0.95,
            reported_at=timezone.now(),
        )
        calculate_priority_score(self.sos_verified, save=True)

        self.sos_pending = SOSRequest.objects.create(
            reporter_name="Arjun",
            reporter_phone="9800000002",
            location_name="P6 Pending Zone",
            latitude=self.n3.latitude,
            longitude=self.n3.longitude,
            stranded_count=4,
            urgency=SOSRequest.Urgency.HIGH,
            medical_urgency=False,
            flood_severity=SOSRequest.FloodSeverity.MODERATE,
            status=SOSRequest.Status.PENDING,
            is_complete=True,
            is_verified=False,
            confidence_score=0.85,
            reported_at=timezone.now(),
        )
        calculate_priority_score(self.sos_pending, save=True)

        self.client = Client()

    def _post_json(self, client, url, payload, headers=None):
        extra = headers or {}
        return client.post(
            url,
            data=self._json.dumps(payload),
            content_type="application/json",
            **extra,
        )

    def test_rescue_unit_listing_filtering_and_permissions(self):
        # Anonymous rejected
        self.assertEqual(self.client.get("/api/units/").status_code, 401)
        self.assertRedirects(self.client.get("/units/"), "/login/?next=/units/")

        # Citizen blocked from /units/ and /api/units/
        self.client.force_login(self.citizen)
        self.assertEqual(self.client.get("/units/").status_code, 403)
        self.assertEqual(self.client.get("/api/units/").status_code, 403)

        # Volunteer can list and inspect active units read-only, cannot include_inactive or mutate
        self.client.force_login(self.volunteer)
        v_page = self.client.get("/units/")
        self.assertEqual(v_page.status_code, 200)
        self.assertIn('data-can-manage-units="false"', v_page.content.decode("utf-8"))
        self.assertNotIn('id="open-create-unit-btn"', v_page.content.decode("utf-8"))

        self.assertEqual(self.client.get("/api/units/?include_inactive=true").status_code, 403)
        v_list = self.client.get("/api/units/?unit_type=TRUCK&status=AVAILABLE&min_capacity=5")
        self.assertEqual(v_list.status_code, 200)
        self.assertEqual(v_list.json()["data"]["total_count"], 1)
        self.assertEqual(v_list.json()["data"]["units"][0]["name"], "P6-Truck-1")

        v_detail = self.client.get(f"/api/units/{self.boat.id}/")
        self.assertEqual(v_detail.status_code, 200)
        self.assertNotIn("recent_assignments", v_detail.json()["data"]["unit"])
        self.assertEqual(self.client.get(f"/units/{self.boat.id}/").status_code, 200)

        # Coordinator & Dispatcher blocked from creating/editing units
        for user in (self.volunteer, self.coordinator, self.dispatcher):
            self.client.force_login(user)
            self.assertEqual(
                self._post_json(
                    self.client,
                    "/api/units/",
                    {
                        "name": "Unauthorized Unit",
                        "unit_type": "BOAT",
                        "latitude": 13.08,
                        "longitude": 80.25,
                        "capacity": 4,
                    },
                ).status_code,
                403,
            )
            self.assertEqual(
                self._post_json(self.client, f"/api/units/{self.boat.id}/", {"status": "OFFLINE"}).status_code,
                403,
            )

    def test_admin_unit_create_edit_deactivate_and_active_mission_safety(self):
        from dispatch.models import Assignment, AuditLog

        self.client.force_login(self.admin_user)
        u_page = self.client.get("/units/")
        self.assertEqual(u_page.status_code, 200)
        self.assertIn('data-can-manage-units="true"', u_page.content.decode("utf-8"))
        self.assertIn('id="open-create-unit-btn"', u_page.content.decode("utf-8"))

        # Cannot create unit directly as BUSY
        bad_busy = self._post_json(
            self.client,
            "/api/units/",
            {
                "name": "Bad Busy",
                "unit_type": "BOAT",
                "latitude": 13.08,
                "longitude": 80.25,
                "capacity": 5,
                "status": "BUSY",
            },
        )
        self.assertEqual(bad_busy.status_code, 400)

        # Valid create
        created = self._post_json(
            self.client,
            "/api/units/",
            {
                "name": "P6-Admin-Boat",
                "unit_type": "BOAT",
                "latitude": 13.081,
                "longitude": 80.251,
                "capacity": 14,
                "status": "AVAILABLE",
            },
        )
        self.assertEqual(created.status_code, 201)
        new_id = created.json()["data"]["unit"]["id"]
        self.assertTrue(AuditLog.objects.filter(object_type="RescueUnit", object_id=new_id, action="UNIT_CREATED").exists())

        # Deactivate and query with include_inactive=true
        deact = self._post_json(self.client, f"/api/units/{new_id}/", {"is_active": False})
        self.assertEqual(deact.status_code, 200)
        self.assertFalse(deact.json()["data"]["unit"]["is_active"])
        self.assertEqual(self.client.get("/api/units/?q=P6-Admin-Boat").json()["data"]["total_count"], 0)
        self.assertEqual(
            self.client.get("/api/units/?q=P6-Admin-Boat&include_inactive=true").json()["data"]["total_count"],
            1,
        )

        # Non-admin cannot view inactive unit detail
        self.client.force_login(self.coordinator)
        self.assertEqual(self.client.get(f"/api/units/{new_id}/").status_code, 404)
        self.assertEqual(self.client.get(f"/units/{new_id}/").status_code, 403)

        # Create active assignment on self.boat and verify unsafe edits are blocked
        self.client.force_login(self.admin_user)
        Assignment.objects.create(
            sos_request=self.sos_verified,
            rescue_unit=self.boat,
            assigned_by=self.admin_user,
            status=Assignment.Status.CONFIRMED,
            route_nodes=[self.n1.id, self.n3.id],
            route_cost=3.0,
            baseline_cost=2.6,
            max_route_depth_cm=25.0,
        )
        self.boat.status = RescueUnit.Status.BUSY
        self.boat.save()

        self.assertEqual(
            self._post_json(self.client, f"/api/units/{self.boat.id}/", {"status": "AVAILABLE"}).status_code,
            409,
        )
        self.assertEqual(
            self._post_json(self.client, f"/api/units/{self.boat.id}/", {"is_active": False}).status_code,
            409,
        )
        self.assertEqual(
            self._post_json(self.client, f"/api/units/{self.boat.id}/", {"unit_type": "TRUCK"}).status_code,
            409,
        )
        # Capacity below SOS stranded_count (5) rejected
        self.assertEqual(
            self._post_json(self.client, f"/api/units/{self.boat.id}/", {"capacity": 3}).status_code,
            400,
        )
        # Depth below active route max_route_depth_cm (25) rejected
        self.assertEqual(
            self._post_json(self.client, f"/api/units/{self.boat.id}/", {"max_depth_cm": 15}).status_code,
            400,
        )

    def test_assignment_pages_rbac_conflicting_confirmation_and_lifecycle(self):
        from dispatch.models import Assignment, AuditLog, SOSRequest

        # Coordinator proposes an assignment (does NOT confirm it)
        self.client.force_login(self.coordinator)
        prop = self._post_json(self.client, f"/api/sos/{self.sos_verified.id}/assign/", {"unit_id": self.boat.id})
        if prop.status_code == 400:
            prop = self._post_json(
                self.client,
                f"/api/sos/{self.sos_verified.id}/assign/",
                {"unit_id": self.boat.id, "override_reason": "Phase 6 verification"},
            )
        self.assertEqual(prop.status_code, 201)
        aid = prop.json()["data"]["assignment"]["id"]

        # Verify unit and SOS remain uncommitted after proposal
        self.boat.refresh_from_db()
        self.sos_verified.refresh_from_db()
        self.assertEqual(self.boat.status, RescueUnit.Status.AVAILABLE)
        self.assertEqual(self.sos_verified.status, SOSRequest.Status.VERIFIED)

        # Citizen & Volunteer blocked from assignment pages and APIs
        for user in (self.citizen, self.volunteer):
            self.client.force_login(user)
            self.assertEqual(self.client.get("/assignments/").status_code, 403)
            self.assertEqual(self.client.get(f"/assignments/{aid}/").status_code, 403)
            self.assertEqual(self.client.get("/api/assignments/").status_code, 403)
            self.assertEqual(self.client.get(f"/api/assignments/{aid}/").status_code, 403)
            self.assertEqual(self._post_json(self.client, f"/api/assignments/{aid}/confirm/", {}).status_code, 403)

        # Coordinator can read pages/detail (without dispatcher confirm buttons) but cannot confirm/transition
        self.client.force_login(self.coordinator)
        c_list = self.client.get("/assignments/")
        self.assertEqual(c_list.status_code, 200)
        self.assertIn('data-can-manage="false"', c_list.content.decode("utf-8"))
        c_det_page = self.client.get(f"/assignments/{aid}/")
        self.assertEqual(c_det_page.status_code, 200)
        self.assertIn('data-can-manage="false"', c_det_page.content.decode("utf-8"))
        c_det_api = self.client.get(f"/api/assignments/{aid}/").json()["data"]["assignment"]
        self.assertIn("route_explanation", c_det_api)
        self.assertIn("route_disclaimer", c_det_api)
        self.assertIn("baseline_route", c_det_api)
        self.assertEqual(self._post_json(self.client, f"/api/assignments/{aid}/confirm/", {}).status_code, 403)
        self.assertEqual(
            self._post_json(self.client, f"/api/assignments/{aid}/status/", {"status": "IN_PROGRESS"}).status_code,
            403,
        )

        # Conflicting second proposal created directly in DB for same unit/SOS
        competing = Assignment.objects.create(
            sos_request=self.sos_pending,
            rescue_unit=self.boat,
            assigned_by=self.coordinator,
            status=Assignment.Status.PROPOSED,
        )

        # Dispatcher confirms first assignment -> SOS=ASSIGNED, Unit=BUSY
        self.client.force_login(self.dispatcher)
        d_list = self.client.get("/assignments/")
        self.assertEqual(d_list.status_code, 200)
        self.assertIn('data-can-manage="true"', d_list.content.decode("utf-8"))

        conf = self._post_json(self.client, f"/api/assignments/{aid}/confirm/", {})
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.json()["data"]["sos_status"], "ASSIGNED")
        self.assertEqual(conf.json()["data"]["unit_status"], "BUSY")

        # Confirming competing proposal when boat is BUSY fails cleanly
        comp_conf = self._post_json(self.client, f"/api/assignments/{competing.id}/confirm/", {})
        self.assertIn(comp_conf.status_code, (400, 409))

        # Cannot confirm offline unit
        off_prop = Assignment.objects.create(
            sos_request=self.sos_pending,
            rescue_unit=self.offline_unit,
            status=Assignment.Status.PROPOSED,
        )
        self.assertEqual(
            self._post_json(self.client, f"/api/assignments/{off_prop.id}/confirm/", {}).status_code,
            400,
        )

        # Invalid transition CONFIRMED -> COMPLETED rejected
        self.assertEqual(
            self._post_json(self.client, f"/api/assignments/{aid}/status/", {"status": "COMPLETED"}).status_code,
            400,
        )

        # Valid CONFIRMED -> IN_PROGRESS
        in_prog = self._post_json(self.client, f"/api/assignments/{aid}/status/", {"status": "IN_PROGRESS"})
        self.assertEqual(in_prog.status_code, 200)

        # IN_PROGRESS -> CANCELLED requires a reason (400 when blank)
        no_reason_cancel = self._post_json(
            self.client,
            f"/api/assignments/{aid}/status/",
            {"status": "CANCELLED"},
        )
        self.assertEqual(no_reason_cancel.status_code, 400)

        # IN_PROGRESS -> CANCELLED with reason resets SOS to VERIFIED and Unit to AVAILABLE + writes AuditLog
        with_reason_cancel = self._post_json(
            self.client,
            f"/api/assignments/{aid}/status/",
            {"status": "CANCELLED", "cancellation_reason": "Route flooded unexpectedly during mission"},
        )
        self.assertEqual(with_reason_cancel.status_code, 200)
        self.assertEqual(with_reason_cancel.json()["data"]["sos_status"], "VERIFIED")
        self.assertEqual(with_reason_cancel.json()["data"]["unit_status"], "AVAILABLE")
        log = AuditLog.objects.filter(object_type="Assignment", object_id=aid, action="ASSIGNMENT_STATUS_CHANGED").first()
        self.assertIsNotNone(log)
        self.assertEqual(log.metadata["cancellation_reason"], "Route flooded unexpectedly during mission")

        # Duplicate proposal rejected while existing PROPOSED assignments remain open on sos_pending
        dup_blocked = self._post_json(
            self.client,
            f"/api/sos/{self.sos_pending.id}/assign/",
            {"unit_id": self.truck.id, "override_reason": "Should be blocked by open proposals"},
        )
        self.assertEqual(dup_blocked.status_code, 409)

        # Cancel superseded proposals cleanly
        for stale_id in (competing.id, off_prop.id):
            c_res = self._post_json(
                self.client,
                f"/api/assignments/{stale_id}/status/",
                {"status": "CANCELLED", "cancellation_reason": "Superseded test proposal"},
            )
            self.assertEqual(c_res.status_code, 200)

        # Complete full lifecycle on pending SOS (is_verified=False -> ASSIGNED -> RESOLVED)
        p2 = self._post_json(
            self.client,
            f"/api/sos/{self.sos_pending.id}/assign/",
            {"unit_id": self.truck.id, "override_reason": "Assigning truck for pending SOS"},
        )
        if p2.status_code == 400:
            p2 = self._post_json(self.client, f"/api/sos/{self.sos_pending.id}/assign/", {"unit_id": self.truck.id})
        self.assertEqual(p2.status_code, 201)
        aid2 = p2.json()["data"]["assignment"]["id"]

        self.assertEqual(self._post_json(self.client, f"/api/assignments/{aid2}/confirm/", {}).status_code, 200)
        self.assertEqual(
            self._post_json(self.client, f"/api/assignments/{aid2}/status/", {"status": "IN_PROGRESS"}).status_code,
            200,
        )
        comp = self._post_json(self.client, f"/api/assignments/{aid2}/status/", {"status": "COMPLETED"})
        self.assertEqual(comp.status_code, 200)
        self.assertEqual(comp.json()["data"]["sos_status"], "RESOLVED")
        self.assertEqual(comp.json()["data"]["unit_status"], "AVAILABLE")

    def test_csrf_protection_on_phase6_mutations(self):
        from django.test import Client
        from dispatch.models import Assignment

        prop = Assignment.objects.create(
            sos_request=self.sos_verified,
            rescue_unit=self.boat,
            status=Assignment.Status.PROPOSED,
        )

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin_user)

        # Missing CSRF rejected on unit create/edit and assignment confirm/status
        self.assertEqual(
            self._post_json(
                csrf_client,
                "/api/units/",
                {"name": "CSRF Boat", "unit_type": "BOAT", "latitude": 13.08, "longitude": 80.25, "capacity": 5},
            ).status_code,
            403,
        )
        self.assertEqual(
            self._post_json(csrf_client, f"/api/units/{self.boat.id}/", {"status": "OFFLINE"}).status_code,
            403,
        )
        self.assertEqual(
            self._post_json(csrf_client, f"/api/assignments/{prop.id}/confirm/", {}).status_code,
            403,
        )
        self.assertEqual(
            self._post_json(csrf_client, f"/api/assignments/{prop.id}/status/", {"status": "CANCELLED"}).status_code,
            403,
        )

        # Valid CSRF token succeeds
        page = csrf_client.get("/assignments/")
        csrf = page.cookies["csrftoken"].value
        ok = self._post_json(
            csrf_client,
            f"/api/assignments/{prop.id}/confirm/",
            {},
            headers={"HTTP_X_CSRFTOKEN": csrf},
        )
        self.assertEqual(ok.status_code, 200)


class Phase7OpsPagesTests(TestCase):
    def setUp(self):
        import json
        from datetime import timedelta
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group
        from django.core.management import call_command
        from django.test import Client
        from django.utils import timezone
        from dispatch.models import AuditLog, SOSRequest
        from dispatch.services.authz import (
            ROLE_ADMIN,
            ROLE_CITIZEN,
            ROLE_COORDINATOR,
            ROLE_DISPATCHER,
            ROLE_VOLUNTEER,
        )
        from dispatch.services.scoring import calculate_priority_score

        self._json = json
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.citizen = User.objects.create_user("p7_citizen", "p7c@example.com", "SafePass#123")
        self.citizen.groups.add(Group.objects.get(name=ROLE_CITIZEN))

        self.volunteer = User.objects.create_user("p7_volunteer", "p7v@example.com", "SafePass#123")
        self.volunteer.groups.add(Group.objects.get(name=ROLE_VOLUNTEER))

        self.coordinator = User.objects.create_user("p7_coord", "p7co@example.com", "SafePass#123")
        self.coordinator.groups.add(Group.objects.get(name=ROLE_COORDINATOR))

        self.dispatcher = User.objects.create_user(
            "p7_dispatch", "p7d@example.com", "SafePass#123", is_staff=True
        )
        self.dispatcher.groups.add(Group.objects.get(name=ROLE_DISPATCHER))

        self.admin_user = User.objects.create_superuser("p7_admin", "p7a@example.com", "SafePass#123")
        self.admin_user.groups.add(Group.objects.get(name=ROLE_ADMIN))

        now = timezone.now()
        self.sos = SOSRequest.objects.create(
            reporter_name="Caller P7",
            reporter_phone="9000000007",
            location_name="P7 Canal Road",
            latitude=13.084,
            longitude=80.264,
            stranded_count=4,
            urgency=SOSRequest.Urgency.HIGH,
            medical_urgency=True,
            flood_severity=SOSRequest.FloodSeverity.HIGH,
            status=SOSRequest.Status.PENDING,
            is_complete=True,
            is_verified=False,
            confidence_score=0.85,
            validation_flags=["unverified"],
            reported_at=now - timedelta(hours=2),
        )
        calculate_priority_score(self.sos, now=now, save=True)

        AuditLog.objects.create(
            actor=self.dispatcher,
            action="TEST_EVENT",
            object_type="SOSRequest",
            object_id=self.sos.id,
            message="Seeded Phase 7 audit event",
            metadata={"note": "ok"},
        )

        self.client = Client()

    def _post_json(self, client, url, payload, headers=None):
        return client.post(
            url,
            data=self._json.dumps(payload),
            content_type="application/json",
            **(headers or {}),
        )

    def test_field_reports_page_submission_search_and_rbac(self):
        # Citizen blocked from field reports
        self.client.force_login(self.citizen)
        self.assertEqual(self.client.get("/field-reports/").status_code, 403)
        self.assertEqual(self.client.get("/api/field-reports/").status_code, 403)

        # Volunteer can open page, submit, filter, and search
        self.client.force_login(self.volunteer)
        page = self.client.get("/field-reports/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("field_reports.js", page.content.decode("utf-8"))

        bad = self._post_json(
            self.client,
            "/api/field-reports/",
            {"report_type": "FLOOD_DEPTH", "location_name": ""},
        )
        self.assertEqual(bad.status_code, 400)

        ok = self._post_json(
            self.client,
            "/api/field-reports/",
            {
                "sos_id": self.sos.id,
                "report_type": "ROAD_OBSTRUCTION",
                "location_name": "Canal Bridge Approach",
                "estimated_water_depth_cm": 65,
                "road_blocked": True,
                "notes": "Fallen tree blocking lane",
            },
        )
        self.assertEqual(ok.status_code, 201)

        searched = self.client.get("/api/field-reports/?q=Fallen&road_blocked=true")
        self.assertEqual(searched.status_code, 200)
        self.assertEqual(searched.json()["data"]["total_count"], 1)

    def test_analytics_page_and_trends_payload(self):
        # Volunteer blocked from analytics
        self.client.force_login(self.volunteer)
        self.assertEqual(self.client.get("/analytics/").status_code, 403)
        self.assertEqual(self.client.get("/api/analytics/").status_code, 403)

        # Coordinator sees page + trends data
        self.client.force_login(self.coordinator)
        page = self.client.get("/analytics/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("analytics.js", page.content.decode("utf-8"))

        res = self.client.get("/api/analytics/")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertTrue(data["is_synthetic_demo"])
        self.assertIn("sos_trends", data)
        self.assertEqual(len(data["sos_trends"]["by_age_bucket"]), 5)
        self.assertTrue(len(data["sos_trends"]["by_date"]) >= 1)
        self.assertEqual(data["summary"]["total_sos"], 1)

    def test_audit_logs_page_read_only_and_filters(self):
        # Coordinator blocked from audit logs
        self.client.force_login(self.coordinator)
        self.assertEqual(self.client.get("/audit-logs/").status_code, 403)
        self.assertEqual(self.client.get("/api/audit-logs/").status_code, 403)

        # Dispatcher sees read-only audit logs with filter metadata
        self.client.force_login(self.dispatcher)
        page = self.client.get("/audit-logs/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("audit_logs.js", page.content.decode("utf-8"))

        res = self.client.get("/api/audit-logs/?action=TEST_EVENT&object_type=SOSRequest")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertEqual(data["total_count"], 1)
        self.assertIn("TEST_EVENT", data["available_actions"])
        self.assertIn("SOSRequest", data["available_object_types"])
        self.assertEqual(self._post_json(self.client, "/api/audit-logs/", {}).status_code, 405)

    def test_admin_users_page_filters_role_change_and_protections(self):
        # Non-admins blocked
        for user in (self.citizen, self.volunteer, self.coordinator, self.dispatcher):
            self.client.force_login(user)
            self.assertEqual(self.client.get("/admin-users/").status_code, 403)
            self.assertEqual(self.client.get("/api/admin/users/").status_code, 403)

        self.client.force_login(self.admin_user)
        page = self.client.get("/admin-users/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("admin_users.js", page.content.decode("utf-8"))

        # Filter by role & active status
        filtered = self.client.get("/api/admin/users/?role=Dispatcher&is_active=true")
        self.assertEqual(filtered.status_code, 200)
        usernames = [u["username"] for u in filtered.json()["data"]["results"]]
        self.assertIn("p7_dispatch", usernames)
        self.assertIn("role_descriptions", filtered.json()["data"])

        # Cannot downgrade self or deactivate self
        self.assertEqual(
            self._post_json(self.client, f"/api/admin/users/{self.admin_user.id}/", {"role": "Citizen"}).status_code,
            400,
        )
        self.assertEqual(
            self._post_json(self.client, f"/api/admin/users/{self.admin_user.id}/", {"is_active": False}).status_code,
            400,
        )

        # Create and update another user
        created = self._post_json(
            self.client,
            "/api/admin/users/",
            {
                "username": "p7_new_vol",
                "email": "p7new@example.com",
                "password": "StrongPassword!789",
                "role": "Volunteer",
            },
        )
        self.assertEqual(created.status_code, 201)
        new_id = created.json()["data"]["user"]["id"]
        upd = self._post_json(
            self.client,
            f"/api/admin/users/{new_id}/",
            {"role": "Rescue Coordinator", "is_active": True},
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json()["data"]["user"]["primary_role"], "Rescue Coordinator")