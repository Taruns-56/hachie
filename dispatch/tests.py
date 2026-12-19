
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