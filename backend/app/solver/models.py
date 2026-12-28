"""EVAC-GRID 确定性路网推演与冲突博弈的数据模型定义。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class GeoPoint(BaseModel):
    """标准 WGS84 经纬度坐标。"""

    lat: float = Field(..., description="纬度")
    lng: float = Field(..., description="经度")


class RoadNode(BaseModel):
    """路网图中的路口、社区起点或避难所终点节点。"""

    id: str
    name: str
    kind: Literal["zone", "junction", "shelter"]
    coord: GeoPoint


class RoadEdge(BaseModel):
    """有向/双向主干道路段，含物理距离、基础通行时间与每分钟最大通车人数。"""

    id: str
    name: str
    source: str
    target: str
    distance_km: float = Field(..., gt=0)
    base_minutes: float = Field(..., gt=0)
    capacity_per_min: int = Field(..., gt=0, description="单向正常通行疏散速率（人/分钟）")
    is_bottleneck: bool = False


class EvacuationZone(BaseModel):
    """受威胁社区或高危特种设施。"""

    id: str
    name: str
    node_id: str
    population: int = Field(..., gt=0)
    critical_medical: int = Field(0, ge=0, description="依赖呼吸机/ICU 等特种运力的重症人数")
    priority: Literal["P0", "P1", "P2"]
    fire_eta_min: int = Field(..., gt=0, description="火线预计抵达该区域的时间（分钟）")
    requires_medical_power: bool = False


class Shelter(BaseModel):
    """应急避难所及其实时余位与医疗供电能力。"""

    id: str
    name: str
    node_id: str
    capacity: int = Field(..., gt=0)
    occupied_initial: int = Field(0, ge=0)
    has_medical_power: bool = False


class RoadblockEvent(BaseModel):
    """由市民照片（Gemini 视觉识别）或传感数据注入的突发路障事件。"""

    blocked_edge_ids: list[str] = Field(default_factory=list)
    cause: str = "Fallen trees & smoke-obscured roadway"
    severity: Literal["partial", "full"] = "full"
    fire_speed_factor: float = Field(1.0, ge=0.5, le=2.0)


class ZoneRouteAssignment(BaseModel):
    """单个社区/设施在某套方案下分配到的路线与避难所结果。"""

    zone_id: str
    zone_name: str
    priority: Literal["P0", "P1", "P2"]
    shelter_id: str
    shelter_name: str
    path_node_ids: list[str]
    path_coords: list[GeoPoint]
    edge_ids: list[str]
    distance_km: float
    start_delay_min: float = Field(0.0, ge=0.0, description="错峰放行等待时间（分钟）")
    clearance_min: float = Field(..., gt=0, description="全员撤离至避难所的预计总耗时（分钟）")
    fire_eta_min: float
    exposed_residents: int = Field(0, ge=0, description="火线抵达时仍滞留在风险区的人数")
    exposed_critical: int = Field(0, ge=0, description="受暴露的重症医疗人数")


class TimelineFrame(BaseModel):
    """T+0 ~ T+120m 单个时间步的推演快照，供前端时间轴滑块驱动。"""

    minute: int
    fire_radius_km: float
    ghost_evacuated: int
    ghost_exposed: int
    active_evacuated: int
    active_exposed: int


class EvacuationPlan(BaseModel):
    """一套完整且经确定性验证的疏散调度方案（支持单方案不可行状态）。"""

    plan_id: Literal["ghost_baseline", "plan_a", "plan_b"]
    label: str
    strategy_summary: str
    feasible: bool = True
    infeasible_reason: str | None = None
    assignments: list[ZoneRouteAssignment]
    total_clearance_min: float = Field(0.0, ge=0.0)
    total_exposed_residents: int = Field(0, ge=0)
    total_exposed_critical: int = Field(0, ge=0)
    shelter_loads: dict[str, int]
    shelter_utilization_pct: dict[str, float]


class CounterfactualImpact(BaseModel):
    """对比未改道原方案（Ghost）与新方案（Active）的确定性量化战果。"""

    plan_id: Literal["plan_a", "plan_b"]
    feasible: bool = True
    exposure_avoided_residents: int
    exposure_avoided_critical: int
    clearance_minutes_saved: float


class ConflictTradeoff(BaseModel):
    """供 Google ADK 与前端展示的显式资源死锁博弈摘要。"""

    bottleneck_edge_id: str
    bottleneck_name: str
    triage_agent_position: str
    route_agent_position: str
    recommended_plan_id: Literal["plan_a", "plan_b"] | None = None
    recommendation_reason: str
    recommendation_reason_zh: str = ""


class ArbitrationResult(BaseModel):
    """完整求解输出：基准 Ghost、Plan A、Plan B、量化战果与时间轴帧。"""

    scenario_id: str
    scenario_name: str
    fire_origin: GeoPoint
    event: RoadblockEvent
    has_feasible_plan: bool = True
    ghost_baseline: EvacuationPlan
    plan_a: EvacuationPlan
    plan_b: EvacuationPlan
    impact_plan_a: CounterfactualImpact
    impact_plan_b: CounterfactualImpact
    conflict: ConflictTradeoff
    timeline_plan_a: list[TimelineFrame]
    timeline_plan_b: list[TimelineFrame]
