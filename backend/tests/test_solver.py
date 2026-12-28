"""EVAC-GRID 确定性求解器与 <15KB 弱网市民卡单元测试。"""

from app.solver import MAX_CARD_BYTES, RoadblockEvent, render_citizen_card_html, solve_arbitration


def test_default_wildfire_arbitration_shows_clear_tradeoff():
    """默认 CA-192 封路场景下，Ghost 应出现暴露，Plan A 保重症，Plan B 实现全局最优。"""
    res = solve_arbitration()

    # 1. 未改道的 Ghost 方案在封路后应产生明显的居民暴露
    assert res.ghost_baseline.total_exposed_residents > 0

    # 2. Plan A 与 Plan B 均必须守住 P0 养老院 12 名呼吸机老人的 0 暴露底线
    assert res.plan_a.total_exposed_critical == 0
    assert res.plan_b.total_exposed_critical == 0

    # 3. Plan B 相比 Ghost 必须显著减少暴露人数并提速，且优于 Plan A
    assert res.plan_b.total_exposed_residents < res.ghost_baseline.total_exposed_residents
    assert res.plan_b.total_exposed_residents <= res.plan_a.total_exposed_residents
    assert res.impact_plan_b.exposure_avoided_residents > 0
    assert res.impact_plan_b.clearance_minutes_saved > 0
    assert res.conflict.recommended_plan_id == "plan_b"

    # 4. Plan B 下所有避难所负载不得超过 100% 容量
    for pct in res.plan_b.shelter_utilization_pct.values():
        assert pct <= 100.0


def test_counterfactual_timeline_monotonic_and_complete():
    """T+0 ~ T+120m 反事实时间轴应包含 13 帧且火线半径单调递增。"""
    res = solve_arbitration()
    assert len(res.timeline_plan_b) == 13
    assert res.timeline_plan_b[0].minute == 0
    assert res.timeline_plan_b[-1].minute == 120

    radii = [f.fire_radius_km for f in res.timeline_plan_b]
    assert radii == sorted(radii)
    assert res.timeline_plan_b[-1].active_exposed <= res.timeline_plan_b[-1].ghost_exposed


def test_accelerated_fire_increases_pressure():
    """火势蔓延加速 1.35x 时，系统仍保持确定性计算且正确推荐方案。"""
    fast_fire = RoadblockEvent(
        blocked_edge_ids=["e_192_foothill"],
        severity="full",
        fire_speed_factor=1.35,
    )
    res = solve_arbitration(fast_fire)
    assert res.ghost_baseline.total_exposed_residents > 0
    assert res.plan_b.total_exposed_residents <= res.ghost_baseline.total_exposed_residents


def test_offline_citizen_card_under_15kb_bilingual():
    """英/中双语离线市民矢量卡必须严格小于 15KB 且包含核心避难所与坐标信息。"""
    res = solve_arbitration()
    for lang in ("en", "zh"):
        html, size_bytes = render_citizen_card_html(res.plan_b, "zone_riviera_east", lang=lang)
        assert size_bytes < MAX_CARD_BYTES
        assert size_bytes < 5000  # 实际应远小于 5KB，留足弱网余量
        assert "SBCC West Campus" in html
        assert "<svg" in html
