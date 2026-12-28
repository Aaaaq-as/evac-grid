"""加州圣巴巴拉（Santa Barbara）沿海山火疏散场景的真实地理路网底座。"""

from __future__ import annotations

from .models import EvacuationZone, GeoPoint, RoadEdge, RoadNode, Shelter

SCENARIO_ID = "sb-coastal-wildfire-01"
SCENARIO_NAME = "Santa Barbara Coastal Wildfire Corridor (Montecito -> Goleta)"

# 北东侧山麓起火点（Mission Canyon / Montecito 山麓交界处）
FIRE_ORIGIN = GeoPoint(lat=34.4580, lng=-119.6650)

NODES: list[RoadNode] = [
    # 受威胁社区与高危设施
    RoadNode(
        id="n_mission_care",
        name="Mission Canyon Care Facility (Ventilator Ward)",
        kind="zone",
        coord=GeoPoint(lat=34.4442, lng=-119.7085),
    ),
    RoadNode(
        id="n_montecito_hills",
        name="Montecito Foothills Residential",
        kind="zone",
        coord=GeoPoint(lat=34.4425, lng=-119.6350),
    ),
    RoadNode(
        id="n_riviera_east",
        name="Riviera & Eastside Community",
        kind="zone",
        coord=GeoPoint(lat=34.4328, lng=-119.6850),
    ),
    # 核心主干道与分流节点
    RoadNode(
        id="n_ca192_mid",
        name="CA-192 Foothill Corridor",
        kind="junction",
        coord=GeoPoint(lat=34.4395, lng=-119.6950),
    ),
    RoadNode(
        id="n_us101_east",
        name="US-101 Eastbound Interchange",
        kind="junction",
        coord=GeoPoint(lat=34.4215, lng=-119.6540),
    ),
    RoadNode(
        id="n_us101_bridge",
        name="US-101 Downtown Viaduct (Primary Bottleneck)",
        kind="junction",
        coord=GeoPoint(lat=34.4152, lng=-119.6945),
    ),
    RoadNode(
        id="n_state_st",
        name="State St Downtown Arterial",
        kind="junction",
        coord=GeoPoint(lat=34.4265, lng=-119.7055),
    ),
    RoadNode(
        id="n_las_positas",
        name="Las Positas Westbound Split",
        kind="junction",
        coord=GeoPoint(lat=34.4285, lng=-119.7345),
    ),
    # 真实避难所终点
    RoadNode(
        id="n_shelter_earl_warren",
        name="Earl Warren Showgrounds Shelter",
        kind="shelter",
        coord=GeoPoint(lat=34.4335, lng=-119.7405),
    ),
    RoadNode(
        id="n_shelter_sbcc",
        name="Santa Barbara City College West Campus",
        kind="shelter",
        coord=GeoPoint(lat=34.4070, lng=-119.6990),
    ),
    RoadNode(
        id="n_shelter_goleta",
        name="Goleta Valley Community Center",
        kind="shelter",
        coord=GeoPoint(lat=34.4358, lng=-119.8260),
    ),
]

EDGES: list[RoadEdge] = [
    # Montecito 山麓出山两条路：CA-192 山麓通道（易受山火/倒树封锁）与 US-101 东入口
    RoadEdge(
        id="e_192_foothill",
        name="CA-192 Foothill Rd (East)",
        source="n_montecito_hills",
        target="n_ca192_mid",
        distance_km=5.8,
        base_minutes=9.0,
        capacity_per_min=52,
    ),
    RoadEdge(
        id="e_montecito_101",
        name="San Ysidro -> US-101 South Ramp",
        source="n_montecito_hills",
        target="n_us101_east",
        distance_km=3.4,
        base_minutes=6.0,
        capacity_per_min=64,
    ),
    # Riviera 与 CA-192 交汇
    RoadEdge(
        id="e_riviera_192",
        name="Alameda Padre Serra -> CA-192",
        source="n_riviera_east",
        target="n_ca192_mid",
        distance_km=1.6,
        base_minutes=4.0,
        capacity_per_min=48,
    ),
    RoadEdge(
        id="e_riviera_101",
        name="Milpas St -> US-101 Bridge",
        source="n_riviera_east",
        target="n_us101_bridge",
        distance_km=2.5,
        base_minutes=5.0,
        capacity_per_min=58,
    ),
    RoadEdge(
        id="e_riviera_state",
        name="Mission St -> State St Arterial",
        source="n_riviera_east",
        target="n_state_st",
        distance_km=2.2,
        base_minutes=5.5,
        capacity_per_min=44,
    ),
    # Mission Canyon 养老院下山接入 State St 或 US-101 高架
    RoadEdge(
        id="e_mission_state",
        name="Mission Canyon Rd -> State St",
        source="n_mission_care",
        target="n_state_st",
        distance_km=2.4,
        base_minutes=5.0,
        capacity_per_min=36,
    ),
    RoadEdge(
        id="e_mission_bridge",
        name="Mission St -> US-101 Viaduct",
        source="n_mission_care",
        target="n_us101_bridge",
        distance_km=3.6,
        base_minutes=6.5,
        capacity_per_min=40,
    ),
    # CA-192 向西进入市区主干
    RoadEdge(
        id="e_192_west",
        name="CA-192 Westbound -> State St",
        source="n_ca192_mid",
        target="n_state_st",
        distance_km=1.9,
        base_minutes=4.5,
        capacity_per_min=50,
    ),
    # 核心沿海主干道与高架瓶颈
    RoadEdge(
        id="e_101_east_bridge",
        name="US-101 Coastal Corridor -> Downtown Viaduct",
        source="n_us101_east",
        target="n_us101_bridge",
        distance_km=4.2,
        base_minutes=6.0,
        capacity_per_min=75,
    ),
    RoadEdge(
        id="e_101_bridge_west",
        name="US-101 Downtown Viaduct -> Las Positas (Primary Bottleneck)",
        source="n_us101_bridge",
        target="n_las_positas",
        distance_km=4.1,
        base_minutes=6.0,
        capacity_per_min=68,
        is_bottleneck=True,
    ),
    RoadEdge(
        id="e_state_las_positas",
        name="State St -> Las Positas Arterial",
        source="n_state_st",
        target="n_las_positas",
        distance_km=3.1,
        base_minutes=7.5,
        capacity_per_min=46,
    ),
    # 通往三大真实避难所的末段
    RoadEdge(
        id="e_bridge_sbcc",
        name="Castillo St -> SBCC West Campus",
        source="n_us101_bridge",
        target="n_shelter_sbcc",
        distance_km=1.4,
        base_minutes=3.5,
        capacity_per_min=60,
    ),
    RoadEdge(
        id="e_las_positas_earl",
        name="Las Positas -> Earl Warren Showgrounds",
        source="n_las_positas",
        target="n_shelter_earl_warren",
        distance_km=0.9,
        base_minutes=2.5,
        capacity_per_min=75,
    ),
    RoadEdge(
        id="e_las_positas_goleta",
        name="US-101 Westbound -> Goleta Valley Center",
        source="n_las_positas",
        target="n_shelter_goleta",
        distance_km=8.6,
        base_minutes=10.0,
        capacity_per_min=85,
    ),
]

ZONES: list[EvacuationZone] = [
    EvacuationZone(
        id="zone_mission_care",
        name="Mission Canyon Care Facility",
        node_id="n_mission_care",
        population=42,
        critical_medical=12,
        priority="P0",
        fire_eta_min=36,
        requires_medical_power=True,
    ),
    EvacuationZone(
        id="zone_montecito_hills",
        name="Montecito Foothills",
        node_id="n_montecito_hills",
        population=1650,
        critical_medical=0,
        priority="P1",
        fire_eta_min=48,
        requires_medical_power=False,
    ),
    EvacuationZone(
        id="zone_riviera_east",
        name="Riviera & Eastside",
        node_id="n_riviera_east",
        population=1820,
        critical_medical=0,
        priority="P1",
        fire_eta_min=58,
        requires_medical_power=False,
    ),
]

SHELTERS: list[Shelter] = [
    Shelter(
        id="shelter_earl_warren",
        name="Earl Warren Showgrounds",
        node_id="n_shelter_earl_warren",
        capacity=2200,
        occupied_initial=180,
        has_medical_power=True,
    ),
    Shelter(
        id="shelter_sbcc",
        name="SBCC West Campus",
        node_id="n_shelter_sbcc",
        capacity=2100,
        occupied_initial=120,
        has_medical_power=False,
    ),
    Shelter(
        id="shelter_goleta",
        name="Goleta Valley Community Center",
        node_id="n_shelter_goleta",
        capacity=2000,
        occupied_initial=90,
        has_medical_power=True,
    ),
]

NODE_MAP = {n.id: n for n in NODES}
EDGE_MAP = {e.id: e for e in EDGES}
ZONE_MAP = {z.id: z for z in ZONES}
SHELTER_MAP = {s.id: s for s in SHELTERS}
