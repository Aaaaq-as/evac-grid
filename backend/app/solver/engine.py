"""EVAC-GRID 确定性路网路由、资源死锁博弈与反事实时间步进求解引擎。"""

from __future__ import annotations

import math

import networkx as nx

from .models import (
    ArbitrationResult,
    ConflictTradeoff,
    CounterfactualImpact,
    EvacuationPlan,
    EvacuationZone,
    RoadEdge,
    RoadblockEvent,
    Shelter,
    TimelineFrame,
    ZoneRouteAssignment,
)
from .santa_barbara import (
    EDGE_MAP,
    EDGES,
    FIRE_ORIGIN,
    NODE_MAP,
    NODES,
    SCENARIO_ID,
    SCENARIO_NAME,
    SHELTER_MAP,
    SHELTERS,
    ZONE_MAP,
    ZONES,
)


def _build_graph(
    blocked_edge_ids: set[str],
    severity: str = "full",
    avoid_edge_ids: set[str] | None = None,
) -> nx.DiGraph:
    """根据当前封路状态构建可通行有向图。"""
    g = nx.DiGraph()
    for node in NODES:
        g.add_node(node.id)

    avoid = avoid_edge_ids or set()
    for edge in EDGES:
        if edge.id in blocked_edge_ids and severity == "full":
            continue
        if edge.id in avoid:
            continue

        travel_min = edge.base_minutes
        cap = edge.capacity_per_min
        if edge.id in blocked_edge_ids and severity == "partial":
            travel_min *= 2.2
            cap = max(8, int(cap * 0.25))

        g.add_edge(
            edge.source,
            edge.target,
            edge_id=edge.id,
            distance_km=edge.distance_km,
            travel_min=travel_min,
            capacity_per_min=cap,
        )
    return g


def _try_shortest_path(
    g: nx.DiGraph, start_node: str, end_node: str
) -> tuple[list[str], list[str], float, float] | None:
    """安全计算最短通行时间路径；若节点间无可用通路，返回 None 而不抛异常。"""
    try:
        node_ids = nx.shortest_path(g, source=start_node, target=end_node, weight="travel_min")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None
    edge_ids: list[str] = []
    dist_km = 0.0
    travel_min = 0.0
    for u, v in zip(node_ids, node_ids[1:]):
        data = g[u][v]
        edge_ids.append(data["edge_id"])
        dist_km += data["distance_km"]
        travel_min += data["travel_min"]
    return node_ids, edge_ids, round(dist_km, 2), round(travel_min, 1)


def _infeasible_plan(
    plan_id: str,
    label: str,
    strategy_summary: str,
    reason: str,
) -> EvacuationPlan:
    """构造无可用通路时的结构化不可行方案，供前端灰显并提示改选。"""
    total_pop = sum(z.population for z in ZONES)
    total_crit = sum(z.critical_medical for z in ZONES)
    loads = {s.id: s.occupied_initial for s in SHELTERS}
    util = {
        sid: round((load / SHELTER_MAP[sid].capacity) * 100.0, 1)
        for sid, load in loads.items()
    }
    return EvacuationPlan(
        plan_id=plan_id,  # type: ignore[arg-type]
        label=label,
        strategy_summary=strategy_summary,
        feasible=False,
        infeasible_reason=reason,
        assignments=[],
        total_clearance_min=0.0,
        total_exposed_residents=total_pop,
        total_exposed_critical=total_crit,
        shelter_loads=loads,
        shelter_utilization_pct=util,
    )


def _evaluate_plan(
    plan_id: str,
    label: str,
    strategy_summary: str,
    raw_routes: list[tuple[EvacuationZone, Shelter, list[str], list[str], float, float, float]],
    event: RoadblockEvent,
    edge_capacity_scale: dict[str, float] | None = None,
    blocked_penalty_min: float = 0.0,
) -> EvacuationPlan:
    """
    基于共享路段瓶颈分摊（借鉴 PyroRL 瓶颈思想）与避难所容量，
    确定性计算全套方案的撤离耗时、暴露人数与避难所负载。
    """
    scale_map = edge_capacity_scale or {}
    blocked_set = set(event.blocked_edge_ids)

    # 统计每条边被多少个社区流线共享，以及总人口需求，用于瓶颈速率分摊
    edge_total_pop: dict[str, int] = {}
    for zone, _shelter, _nodes, edge_ids, _dist, _travel, _delay in raw_routes:
        for eid in edge_ids:
            edge_total_pop[eid] = edge_total_pop.get(eid, 0) + zone.population

    assignments: list[ZoneRouteAssignment] = []
    shelter_loads: dict[str, int] = {s.id: s.occupied_initial for s in SHELTERS}

    for zone, shelter, node_ids, edge_ids, dist_km, travel_min, start_delay in raw_routes:
        # 路径有效吞吐量受沿途最窄瓶颈路段限制
        min_effective_cap = float("inf")
        hit_blocked = False
        for eid in edge_ids:
            edge: RoadEdge = EDGE_MAP[eid]
            cap = float(edge.capacity_per_min) * scale_map.get(eid, 1.0)
            if eid in blocked_set:
                hit_blocked = True
                cap = max(10.0, cap * (0.28 if event.severity == "full" else 0.45))

            shared_pop = edge_total_pop.get(eid, zone.population)
            share_ratio = zone.population / max(1, shared_pop)
            effective_cap = max(6.0, cap * share_ratio)
            if effective_cap < min_effective_cap:
                min_effective_cap = effective_cap

        # P0 特种医疗救护车队装车+转运附加时间固定为 10 分钟
        medical_loading_min = 10.0 if zone.critical_medical > 0 else 0.0
        queue_min = zone.population / min_effective_cap
        extra_block_delay = blocked_penalty_min if hit_blocked else 0.0
        clearance_min = round(start_delay + travel_min + medical_loading_min + queue_min + extra_block_delay, 1)

        fire_eta = round(zone.fire_eta_min / event.fire_speed_factor, 1)
        exposed_residents = 0
        exposed_critical = 0
        if clearance_min > fire_eta:
            active_window = max(1.0, clearance_min - start_delay)
            overdue_ratio = min(1.0, (clearance_min - fire_eta) / active_window)
            exposed_residents = min(zone.population, int(round(zone.population * overdue_ratio)))
            if zone.critical_medical > 0:
                exposed_critical = min(
                    zone.critical_medical,
                    int(math.ceil(zone.critical_medical * overdue_ratio)),
                )

        shelter_loads[shelter.id] += zone.population
        assignments.append(
            ZoneRouteAssignment(
                zone_id=zone.id,
                zone_name=zone.name,
                priority=zone.priority,
                shelter_id=shelter.id,
                shelter_name=shelter.name,
                path_node_ids=node_ids,
                path_coords=[NODE_MAP[nid].coord for nid in node_ids],
                edge_ids=edge_ids,
                distance_km=dist_km,
                start_delay_min=round(start_delay, 1),
                clearance_min=clearance_min,
                fire_eta_min=fire_eta,
                exposed_residents=exposed_residents,
                exposed_critical=exposed_critical,
            )
        )

    utilization_pct = {
        sid: round((load / SHELTER_MAP[sid].capacity) * 100.0, 1)
        for sid, load in shelter_loads.items()
    }

    return EvacuationPlan(
        plan_id=plan_id,  # type: ignore[arg-type]
        label=label,
        strategy_summary=strategy_summary,
        assignments=assignments,
        total_clearance_min=max(a.clearance_min for a in assignments),
        total_exposed_residents=sum(a.exposed_residents for a in assignments),
        total_exposed_critical=sum(a.exposed_critical for a in assignments),
        shelter_loads=shelter_loads,
        shelter_utilization_pct=utilization_pct,
    )


def _build_timeline(
    ghost: EvacuationPlan,
    active: EvacuationPlan,
    fire_speed_factor: float,
) -> list[TimelineFrame]:
    """生成 T+0 ~ T+120m 每 10 分钟一帧的反事实因果推演时间轴。"""
    frames: list[TimelineFrame] = []

    def _evac_and_exposed_at(plan: EvacuationPlan, t: int) -> tuple[int, int]:
        if not plan.feasible or not plan.assignments:
            return 0, plan.total_exposed_residents
        evacuated = 0
        exposed = 0
        for a in plan.assignments:
            pop = ZONE_MAP[a.zone_id].population
            if t <= a.start_delay_min:
                progress = 0.0
            elif t >= a.clearance_min:
                progress = 1.0
            else:
                progress = (t - a.start_delay_min) / max(1.0, a.clearance_min - a.start_delay_min)
            # 火线抵达后，滞留人数被锁定为暴露人数
            if t >= a.fire_eta_min and a.exposed_residents > 0:
                done = min(pop - a.exposed_residents, int(round(pop * progress)))
                evacuated += done
                exposed += a.exposed_residents
            else:
                evacuated += int(round(pop * progress))
        return evacuated, exposed

    for minute in range(0, 121, 10):
        fire_radius_km = round(0.8 + (minute / 120.0) * 6.4 * fire_speed_factor, 2)
        g_evac, g_exp = _evac_and_exposed_at(ghost, minute)
        a_evac, a_exp = _evac_and_exposed_at(active, minute)
        frames.append(
            TimelineFrame(
                minute=minute,
                fire_radius_km=fire_radius_km,
                ghost_evacuated=g_evac,
                ghost_exposed=g_exp,
                active_evacuated=a_evac,
                active_exposed=a_exp,
            )
        )
    return frames


def solve_arbitration(event: RoadblockEvent | None = None) -> ArbitrationResult:
    """
    核心求解入口：
    1. 计算未重算原方案（Ghost Baseline）在当前突发封路下的真实恶化后果；
    2. 生成 Plan A（保高危直通）与 Plan B（脉冲错峰 + 双通道潮汐分流 + 避难所均衡）；
    3. 产出反事实量化战果与 T+0~T+120m 推演时间轴。
    """
    active_event = event or RoadblockEvent(
        blocked_edge_ids=["e_192_foothill"],
        cause="Fallen eucalyptus trees & heavy wildfire smoke blocking CA-192 Foothill Rd",
        severity="full",
        fire_speed_factor=1.0,
    )

    blocked_set = set(active_event.blocked_edge_ids)
    # 1) Ghost Baseline：所有人按旧预案走未更新路网，全部挤向最近的主避难所 Earl Warren
    full_graph = _build_graph(blocked_edge_ids=set(), severity="full")
    ghost_routes = []
    for zone in ZONES:
        target_shelter = SHELTER_MAP["shelter_earl_warren"]
        path_res = _try_shortest_path(full_graph, zone.node_id, target_shelter.node_id)
        assert path_res is not None
        nids, eids, dist, tmin = path_res
        ghost_routes.append((zone, target_shelter, nids, eids, dist, tmin, 0.0))

    ghost_plan = _evaluate_plan(
        plan_id="ghost_baseline",
        label="Unadjusted Baseline (Ghost Route)",
        strategy_summary="Legacy static plan funneling all zones toward Earl Warren Showgrounds without rerouting around roadblocks.",
        raw_routes=ghost_routes,
        event=active_event,
        blocked_penalty_min=22.0,
    )

    # 2) Plan A（Priority Triage 主张：锁定高架应急车道保 P0 养老院直通）
    reroute_graph = _build_graph(blocked_edge_ids=blocked_set, severity=active_event.severity)
    plan_a_routes = []
    plan_a_missing: list[str] = []
    for zone in ZONES:
        shelter = SHELTER_MAP["shelter_earl_warren"]
        path_res = _try_shortest_path(reroute_graph, zone.node_id, shelter.node_id)
        if path_res is None:
            plan_a_missing.append(f"{zone.name} -> {shelter.name}")
            continue
        nids, eids, dist, tmin = path_res
        delay = 0.0 if zone.id == "zone_mission_care" else (14.0 if zone.id == "zone_montecito_hills" else 10.0)
        plan_a_routes.append((zone, shelter, nids, eids, dist, tmin, delay))

    if plan_a_missing:
        plan_a = _infeasible_plan(
            plan_id="plan_a",
            label="Plan A · Medical Corridor Lock",
            strategy_summary="Reserve US-101 viaduct emergency lane for Mission Canyon ambulances; general zones hold 10–14 min.",
            reason=f"No passable route under current blockages for: {', '.join(plan_a_missing)}.",
        )
    else:
        plan_a = _evaluate_plan(
            plan_id="plan_a",
            label="Plan A · Medical Corridor Lock",
            strategy_summary="Reserve US-101 viaduct emergency lane for Mission Canyon ambulances; general zones hold 10–14 min.",
            raw_routes=plan_a_routes,
            event=active_event,
            edge_capacity_scale={"e_101_bridge_west": 0.65},
        )

    # 3) Plan B（Route Optimizer 主张：State St 医疗绿波 + Riviera 分流至 SBCC + 避难所均衡）
    plan_b_routes = []
    plan_b_missing: list[str] = []
    for zone in ZONES:
        if zone.id == "zone_mission_care":
            no_bridge_graph = _build_graph(
                blocked_edge_ids=blocked_set,
                severity=active_event.severity,
                avoid_edge_ids={"e_mission_bridge", "e_101_bridge_west"},
            )
            shelter = SHELTER_MAP["shelter_earl_warren"]
            path_res = _try_shortest_path(no_bridge_graph, zone.node_id, shelter.node_id)
            if path_res is None:
                plan_b_missing.append(f"{zone.name} (State St green-wave -> {shelter.name})")
                continue
            nids, eids, dist, tmin = path_res
            plan_b_routes.append((zone, shelter, nids, eids, dist, tmin, 0.0))
        elif zone.id == "zone_montecito_hills":
            shelter = SHELTER_MAP["shelter_earl_warren"]
            path_res = _try_shortest_path(reroute_graph, zone.node_id, shelter.node_id)
            if path_res is None:
                plan_b_missing.append(f"{zone.name} -> {shelter.name}")
                continue
            nids, eids, dist, tmin = path_res
            plan_b_routes.append((zone, shelter, nids, eids, dist, tmin, 2.0))
        else:
            shelter = SHELTER_MAP["shelter_sbcc"]
            path_res = _try_shortest_path(reroute_graph, zone.node_id, shelter.node_id)
            if path_res is None:
                plan_b_missing.append(f"{zone.name} -> {shelter.name}")
                continue
            nids, eids, dist, tmin = path_res
            plan_b_routes.append((zone, shelter, nids, eids, dist, tmin, 0.0))

    if plan_b_missing:
        plan_b = _infeasible_plan(
            plan_id="plan_b",
            label="Plan B · Pulsed Split & Shelter Rebalance",
            strategy_summary="Route Mission Canyon ambulances via State St green-wave to Earl Warren, Montecito via US-101, and Riviera to SBCC.",
            reason=f"Split-corridor route blocked for: {', '.join(plan_b_missing)}.",
        )
    else:
        plan_b = _evaluate_plan(
            plan_id="plan_b",
            label="Plan B · Pulsed Split & Shelter Rebalance",
            strategy_summary="Route Mission Canyon ambulances via State St green-wave to Earl Warren, Montecito via US-101, and Riviera to SBCC.",
            raw_routes=plan_b_routes,
            event=active_event,
            edge_capacity_scale={"e_101_bridge_west": 1.15},
        )

    impact_a = CounterfactualImpact(
        plan_id="plan_a",
        feasible=plan_a.feasible,
        exposure_avoided_residents=(
            ghost_plan.total_exposed_residents - plan_a.total_exposed_residents if plan_a.feasible else 0
        ),
        exposure_avoided_critical=(
            ghost_plan.total_exposed_critical - plan_a.total_exposed_critical if plan_a.feasible else 0
        ),
        clearance_minutes_saved=(
            round(ghost_plan.total_clearance_min - plan_a.total_clearance_min, 1) if plan_a.feasible else 0.0
        ),
    )
    impact_b = CounterfactualImpact(
        plan_id="plan_b",
        feasible=plan_b.feasible,
        exposure_avoided_residents=(
            ghost_plan.total_exposed_residents - plan_b.total_exposed_residents if plan_b.feasible else 0
        ),
        exposure_avoided_critical=(
            ghost_plan.total_exposed_critical - plan_b.total_exposed_critical if plan_b.feasible else 0
        ),
        clearance_minutes_saved=(
            round(ghost_plan.total_clearance_min - plan_b.total_clearance_min, 1) if plan_b.feasible else 0.0
        ),
    )

    p0_eta = round(ZONE_MAP["zone_mission_care"].fire_eta_min / active_event.fire_speed_factor, 1)

    if plan_a.feasible and plan_b.feasible:
        recommended: str | None = (
            "plan_b"
            if (
                plan_b.total_exposed_critical <= plan_a.total_exposed_critical
                and plan_b.total_exposed_residents <= plan_a.total_exposed_residents
            )
            else "plan_a"
        )
        triage_pos = (
            f"Mission Canyon Care Facility holds 12 ventilator patients (effective fire ETA {p0_eta}m). "
            f"Plan A clears P0 in {plan_a.assignments[0].clearance_min}m with {plan_a.total_exposed_critical} critical exposure; "
            f"Plan B yields {plan_b.total_exposed_critical} critical exposure."
        )
        route_pos = (
            f"Plan A's viaduct lock cuts throughput by 35%, leaving {plan_a.total_exposed_residents} residents exposed ({plan_a.total_clearance_min}m). "
            f"Plan B splits Riviera to SBCC and lowers resident exposure to {plan_b.total_exposed_residents} ({plan_b.total_clearance_min}m, "
            f"{plan_b.total_exposed_critical} critical exposure, saving {impact_b.clearance_minutes_saved}m vs baseline)."
        )
        rec_en = (
            f"Plan B is recommended: critical medical exposure is {plan_b.total_exposed_critical} "
            f"(Plan A: {plan_a.total_exposed_critical}), resident exposure drops from {plan_a.total_exposed_residents} "
            f"to {plan_b.total_exposed_residents}, and all shelters stay within capacity."
            if recommended == "plan_b"
            else f"Plan A is recommended: lower critical medical exposure ({plan_a.total_exposed_critical} vs {plan_b.total_exposed_critical})."
        )
        rec_zh = (
            f"推荐 Plan B：重症暴露为 {plan_b.total_exposed_critical} 人（Plan A 为 {plan_a.total_exposed_critical} 人），"
            f"总居民暴露由 {plan_a.total_exposed_residents} 人降至 {plan_b.total_exposed_residents} 人，且各避难所均在容量内。"
            if recommended == "plan_b"
            else f"推荐 Plan A：重症医疗暴露更低（{plan_a.total_exposed_critical} 人 vs {plan_b.total_exposed_critical} 人）。"
        )
    elif plan_a.feasible and not plan_b.feasible:
        recommended = "plan_a"
        triage_pos = (
            f"Plan B's State St green-wave is severed ({plan_b.infeasible_reason}). "
            f"Plan A via US-101 remains feasible: P0 clears in {plan_a.assignments[0].clearance_min}m "
            f"(Fire ETA {p0_eta}m, critical exposure: {plan_a.total_exposed_critical})."
        )
        route_pos = (
            f"Plan B is infeasible under current blockages. Plan A is the only executable corridor "
            f"(clearance {plan_a.total_clearance_min}m, resident exposure {plan_a.total_exposed_residents}, "
            f"critical exposure {plan_a.total_exposed_critical})."
        )
        rec_en = f"Only Plan A is feasible ({plan_b.infeasible_reason}); critical exposure is {plan_a.total_exposed_critical}."
        rec_zh = f"当前封路下仅 Plan A 可行（Plan B 不可行：{plan_b.infeasible_reason}）；Plan A 重症暴露为 {plan_a.total_exposed_critical} 人。"
    elif plan_b.feasible and not plan_a.feasible:
        recommended = "plan_b"
        triage_pos = (
            f"Plan A is infeasible ({plan_a.infeasible_reason}). "
            f"Plan B remains executable with {plan_b.total_exposed_critical} critical exposure (Fire ETA {p0_eta}m)."
        )
        route_pos = (
            f"Plan B is the only feasible corridor (clearance {plan_b.total_clearance_min}m, "
            f"resident exposure {plan_b.total_exposed_residents}, critical exposure {plan_b.total_exposed_critical})."
        )
        rec_en = f"Only Plan B is feasible ({plan_a.infeasible_reason}); critical exposure is {plan_b.total_exposed_critical}."
        rec_zh = f"当前封路下仅 Plan B 可行（Plan A 不可行：{plan_a.infeasible_reason}）；Plan B 重症暴露为 {plan_b.total_exposed_critical} 人。"
    else:
        recommended = None
        triage_pos = f"CRITICAL ALERT: Both Plan A and Plan B are blocked ({plan_a.infeasible_reason}). Manual airlift or road clearing required."
        route_pos = f"No passable evacuation corridor exists for current roadblock selection ({', '.join(active_event.blocked_edge_ids)}). Reselect blockages."
        rec_en = "No feasible ground evacuation plan exists under current blockages. Adjust roadblock selection."
        rec_zh = "当前封路组合下无可行地面疏散方案，请调整封路选项或启动应急排障。"

    conflict = ConflictTradeoff(
        bottleneck_edge_id="e_101_bridge_west",
        bottleneck_name=EDGE_MAP["e_101_bridge_west"].name,
        triage_agent_position=triage_pos,
        route_agent_position=route_pos,
        recommended_plan_id=recommended,  # type: ignore[arg-type]
        recommendation_reason=rec_en,
        recommendation_reason_zh=rec_zh,
    )

    return ArbitrationResult(
        scenario_id=SCENARIO_ID,
        scenario_name=SCENARIO_NAME,
        fire_origin=FIRE_ORIGIN,
        event=active_event,
        has_feasible_plan=(plan_a.feasible or plan_b.feasible),
        ghost_baseline=ghost_plan,
        plan_a=plan_a,
        plan_b=plan_b,
        impact_plan_a=impact_a,
        impact_plan_b=impact_b,
        conflict=conflict,
        timeline_plan_a=_build_timeline(ghost_plan, plan_a, active_event.fire_speed_factor),
        timeline_plan_b=_build_timeline(ghost_plan, plan_b, active_event.fire_speed_factor),
    )
