


import heapq
import math
from collections import defaultdict

from dispatch.models import RoadNode, RoadEdge, Hazard


def haversine_km(lat1, lon1, lat2, lon2):
    """Calculate the straight-line distance between two coordinates."""
    earth_radius_km = 6371.0

    lat1, lon1, lat2, lon2 = map(
        math.radians, [lat1, lon1, lat2, lon2]
    )

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = min(
        1.0,
        max(
            0.0,
            math.sin(dlat / 2) ** 2
            + math.cos(lat1)
            * math.cos(lat2)
            * math.sin(dlon / 2) ** 2,
        ),
    )

    return earth_radius_km * 2 * math.asin(math.sqrt(a))


def nearest_road_node(latitude, longitude, nodes=None):
    """Find the closest road node to a given coordinate."""
    if nodes is None:
        nodes = list(RoadNode.objects.all())

    if not nodes:
        return None

    return min(
        nodes,
        key=lambda node: haversine_km(
            latitude,
            longitude,
            node.latitude,
            node.longitude,
        ),
    )


def get_hazard_penalty(edge, hazards):
    """
    Calculate an additional route cost for nearby flood hazards.

    This is a synthetic planning penalty, not a real-world safety guarantee.
    """
    midpoint_lat = (
        edge.from_node.latitude + edge.to_node.latitude
    ) / 2

    midpoint_lon = (
        edge.from_node.longitude + edge.to_node.longitude
    ) / 2

    penalty = 0.0

    for hazard in hazards:
        distance_to_hazard = haversine_km(
            midpoint_lat,
            midpoint_lon,
            hazard.latitude,
            hazard.longitude,
        ) * 1000

        radius = max(float(hazard.radius_m), 1.0)

        if distance_to_hazard <= radius:
            severity_weights = {
                "LOW": 1.0,
                "MODERATE": 2.0,
                "HIGH": 3.0,
                "EXTREME": 4.0,
            }

            severity = severity_weights.get(hazard.severity, 1.0)
            proximity = 1.0 - (distance_to_hazard / radius)

            penalty += severity * proximity * 0.75

    return penalty


def build_road_graph(rescue_unit, edges=None, hazards=None):
    """
    Build a graph using active, unblocked roads that the rescue
    unit is permitted to traverse.
    """
    graph = defaultdict(list)

    if hazards is None:
        hazards = list(Hazard.objects.filter(is_active=True))

    if edges is None:
        edges = list(
            RoadEdge.objects.filter(
                is_active=True,
                is_blocked=False,
            ).select_related("from_node", "to_node")
        )

    for edge in edges:
        depth = float(edge.water_depth_cm)

        # A unit with max_depth_cm=None has no configured depth limit.
        if (
            rescue_unit.max_depth_cm is not None
            and depth > float(rescue_unit.max_depth_cm)
        ):
            continue

        distance = float(edge.distance_km)

        # Flood-depth penalty.
        depth_penalty = min(depth / 100.0, 2.0) * 0.8

        # Additional penalty for nearby active hazards.
        hazard_penalty = get_hazard_penalty(edge, hazards)

        # Risk-aware cost used by Dijkstra.
        risk_cost = distance * (
            1.0 + depth_penalty + hazard_penalty
        )

        graph[edge.from_node_id].append({
            "to": edge.to_node_id,
            "distance": distance,
            "depth": depth,
            "risk_cost": risk_cost,
        })

    return graph


def dijkstra(graph, start_id, end_id, use_risk_cost=True):
    """Find the lowest-cost path using Dijkstra's algorithm."""
    queue = [(0.0, start_id)]
    distances = {start_id: 0.0}
    previous = {}
    edge_details = {}

    while queue:
        current_cost, current_node = heapq.heappop(queue)

        if current_cost > distances.get(current_node, float("inf")):
            continue

        if current_node == end_id:
            break

        for edge in graph.get(current_node, []):
            next_node = edge["to"]

            weight = (
                edge["risk_cost"]
                if use_risk_cost
                else edge["distance"]
            )

            new_cost = current_cost + weight

            if new_cost < distances.get(next_node, float("inf")):
                distances[next_node] = new_cost
                previous[next_node] = current_node
                edge_details[(current_node, next_node)] = edge

                heapq.heappush(
                    queue,
                    (new_cost, next_node),
                )

    if end_id not in distances:
        return None

    # Reconstruct the path.
    path = []
    current = end_id

    while current != start_id:
        path.append(current)
        current = previous[current]

    path.append(start_id)
    path.reverse()

    route_edges = []

    for index in range(len(path) - 1):
        route_edges.append(
            edge_details[(path[index], path[index + 1])]
        )

    return {
        "path": path,
        "cost": distances[end_id],
        "edges": route_edges,
        "distance_km": sum(
            edge["distance"] for edge in route_edges
        ),
        "max_depth_cm": max(
            (edge["depth"] for edge in route_edges),
            default=0.0,
        ),
    }


def recommend_route(
    rescue_unit,
    sos_request,
    nodes=None,
    edges=None,
    hazards=None,
):
    """
    Recommend a risk-aware route from a rescue unit to an SOS location.

    Returns route details, baseline comparison, or a clear no-route result.
    """
    if nodes is None:
        nodes = list(RoadNode.objects.all())

    start_node = nearest_road_node(
        rescue_unit.latitude,
        rescue_unit.longitude,
        nodes=nodes,
    )

    end_node = nearest_road_node(
        sos_request.latitude,
        sos_request.longitude,
        nodes=nodes,
    )

    if start_node is None or end_node is None:
        return {
            "success": False,
            "reason": "No road network nodes are available.",
        }

    graph = build_road_graph(
        rescue_unit,
        edges=edges,
        hazards=hazards,
    )

    recommended = dijkstra(
        graph,
        start_node.id,
        end_node.id,
        use_risk_cost=True,
    )

    if recommended is None:
        limit_desc = (
            f"vehicle depth limit of {rescue_unit.max_depth_cm} cm"
            if rescue_unit.max_depth_cm is not None
            else "no configured water-depth limit"
        )
        explanation = (
            f"No traversable route found from {start_node.name} to {end_node.name} "
            f"for {rescue_unit.name} ({rescue_unit.unit_type}, {limit_desc}): "
            "blocked or inactive road segments and/or water depths exceeding the "
            "vehicle limit disconnect the destination."
        )
        return {
            "success": False,
            "reason": (
                "No traversable route was found for this rescue unit. "
                "Check blocked roads and vehicle water-depth limits."
            ),
            "route_explanation": explanation,
            "start_node": start_node.name,
            "destination_node": end_node.name,
            "start_coords": {
                "id": start_node.id,
                "name": start_node.name,
                "latitude": start_node.latitude,
                "longitude": start_node.longitude,
            },
            "destination_coords": {
                "id": end_node.id,
                "name": end_node.name,
                "latitude": end_node.latitude,
                "longitude": end_node.longitude,
            },
        }

    baseline = dijkstra(
        graph,
        start_node.id,
        end_node.id,
        use_risk_cost=False,
    )

    nodes_by_id = {node.id: node for node in nodes}

    route_coordinates = [
        {
            "id": node_id,
            "name": nodes_by_id[node_id].name,
            "latitude": nodes_by_id[node_id].latitude,
            "longitude": nodes_by_id[node_id].longitude,
        }
        for node_id in recommended["path"]
    ]

    baseline_coordinates = (
        [
            {
                "id": node_id,
                "name": nodes_by_id[node_id].name,
                "latitude": nodes_by_id[node_id].latitude,
                "longitude": nodes_by_id[node_id].longitude,
            }
            for node_id in baseline["path"]
        ]
        if baseline
        else []
    )

    baseline_distance = (
        baseline["distance_km"] if baseline else None
    )

    baseline_risk_cost = (
        sum(edge["risk_cost"] for edge in baseline["edges"])
        if baseline
        else None
    )

    baseline_max_depth = (
        baseline["max_depth_cm"] if baseline else None
    )

    detour_km = (
        recommended["distance_km"] - baseline_distance
        if baseline_distance is not None
        else None
    )

    limit_clause = (
        f" while respecting the {rescue_unit.max_depth_cm} cm truck depth limit"
        if rescue_unit.max_depth_cm is not None
        else ""
    )

    if baseline and recommended["path"] != baseline["path"]:
        depth_clause = (
            f" and lowered peak water depth from {baseline_max_depth:.1f} cm "
            f"to {recommended['max_depth_cm']:.1f} cm"
            if baseline_max_depth is not None
            and recommended["max_depth_cm"] < baseline_max_depth
            else " and reduced exposure to nearby flood hazards"
        )
        route_explanation = (
            f"Selected a +{detour_km:.3f} km detour over the shortest passable path "
            f"({baseline_distance:.3f} km -> {recommended['distance_km']:.3f} km), "
            f"lowering synthetic risk cost from {baseline_risk_cost:.2f} to "
            f"{recommended['cost']:.2f}{depth_clause}{limit_clause}. "
            "Blocked and inactive roads are excluded."
        )
    else:
        route_explanation = (
            f"Matches the shortest passable path ({recommended['distance_km']:.3f} km, "
            f"synthetic risk cost {recommended['cost']:.2f}, max water depth "
            f"{recommended['max_depth_cm']:.1f} cm){limit_clause}. "
            "Blocked and inactive roads are excluded, and no lower-risk detour was needed."
        )

    return {
        "success": True,
        "rescue_unit": rescue_unit.name,
        "sos_id": sos_request.id,
        "start_node": start_node.name,
        "destination_node": end_node.name,
        "start_coords": {
            "id": start_node.id,
            "name": start_node.name,
            "latitude": start_node.latitude,
            "longitude": start_node.longitude,
        },
        "destination_coords": {
            "id": end_node.id,
            "name": end_node.name,
            "latitude": end_node.latitude,
            "longitude": end_node.longitude,
        },
        "route_node_ids": recommended["path"],
        "route": route_coordinates,
        "baseline_route_node_ids": baseline["path"] if baseline else [],
        "baseline_route": baseline_coordinates,
        "distance_km": round(recommended["distance_km"], 3),
        "risk_cost": round(recommended["cost"], 3),
        "max_water_depth_cm": round(
            recommended["max_depth_cm"], 2
        ),
        "baseline_distance_km": (
            round(baseline_distance, 3)
            if baseline_distance is not None
            else None
        ),
        "baseline_risk_cost": (
            round(baseline_risk_cost, 3)
            if baseline_risk_cost is not None
            else None
        ),
        "baseline_max_depth_cm": (
            round(baseline_max_depth, 2)
            if baseline_max_depth is not None
            else None
        ),
        "detour_km": (
            round(detour_km, 3)
            if detour_km is not None
            else None
        ),
        "vehicle_depth_limit_cm": rescue_unit.max_depth_cm,
        "route_explanation": route_explanation,
        "message": (
            "Route calculated using synthetic road and flood data. "
            "A human dispatcher must review every recommendation."
        ),
    }
