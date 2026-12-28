"""BigQuery GIS 实时空间查询模块（查询 bigquery-public-data.geo_openstreetmap）。"""

from __future__ import annotations

import math
import os
import time
from typing import Literal

from pydantic import BaseModel

from app.gcp_auth import resolve_bigquery_auth
from app.solver.santa_barbara import FIRE_ORIGIN, NODE_MAP, SHELTERS, ZONES

DATASET_TABLE = "bigquery-public-data.geo_openstreetmap.planet_features"
MAX_BYTES_BILLED = 2 * 1024 * 1024 * 1024  # 单次查询最高扫描 2GB 护栏，严防意外烧额度

GIS_SQL_TEMPLATE = f"""SELECT
  CAST(osm_id AS STRING) AS osm_id,
  COALESCE(
    (SELECT value FROM UNNEST(all_tags) WHERE key = 'name' LIMIT 1),
    feature_type
  ) AS facility_name,
  feature_type AS category,
  ROUND(ST_DISTANCE(geometry, ST_GEOGPOINT(@lng, @lat)), 1) AS distance_m,
  ST_Y(ST_CENTROID(geometry)) AS lat,
  ST_X(ST_CENTROID(geometry)) AS lng
FROM `{DATASET_TABLE}`
WHERE ST_DWITHIN(geometry, ST_GEOGPOINT(@lng, @lat), @radius_m)
  AND (
    feature_type IN ('hospital', 'shelter')
    OR EXISTS(
      SELECT 1 FROM UNNEST(all_tags) t
      WHERE (t.key = 'amenity' AND t.value IN ('hospital', 'nursing_home', 'social_facility', 'shelter', 'community_centre'))
         OR (t.key = 'emergency' AND t.value = 'shelter')
    )
  )
ORDER BY distance_m ASC
LIMIT 12;"""


class GisFacilityHit(BaseModel):
    """BigQuery GIS 命中的单条周边关键设施记录。"""

    osm_id: str
    name: str
    category: str
    distance_m: float
    lat: float
    lng: float


class BigQueryGisTrace(BaseModel):
    """带完整 GoogleSQL、扫描字节与耗时遥测的 BigQuery GIS 空间查询结果。"""

    mode: Literal["bigquery_live", "cached_osm_snapshot"]
    dataset: str = DATASET_TABLE
    center_lat: float
    center_lng: float
    radius_m: int
    latency_ms: int
    bytes_billed: int
    sql_preview: str
    facilities: list[GisFacilityHit]
    fallback_reason: str | None = None


def _haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """无 BigQuery 凭证时的本地确定性球面距离计算（单位：米）。"""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 1)


def _cached_osm_fallback(lat: float, lng: float, radius_m: int, started: float, reason: str) -> BigQueryGisTrace:
    """无标准 ADC / 服务身份时，返回基于圣巴巴拉真实 OSM 坐标的离线快照并诚实标注模式。"""
    hits: list[GisFacilityHit] = []
    for z in ZONES:
        c = NODE_MAP[z.node_id].coord
        d = _haversine_m(lat, lng, c.lat, c.lng)
        if d <= radius_m:
            hits.append(
                GisFacilityHit(
                    osm_id=f"osm-zone-{z.id}",
                    name=z.name,
                    category="nursing_home" if z.critical_medical > 0 else "residential_zone",
                    distance_m=d,
                    lat=c.lat,
                    lng=c.lng,
                )
            )
    for s in SHELTERS:
        c = NODE_MAP[s.node_id].coord
        d = _haversine_m(lat, lng, c.lat, c.lng)
        if d <= radius_m * 2:
            hits.append(
                GisFacilityHit(
                    osm_id=f"osm-shelter-{s.id}",
                    name=s.name,
                    category="emergency_shelter",
                    distance_m=d,
                    lat=c.lat,
                    lng=c.lng,
                )
            )
    hits.sort(key=lambda x: x.distance_m)
    return BigQueryGisTrace(
        mode="cached_osm_snapshot",
        center_lat=lat,
        center_lng=lng,
        radius_m=radius_m,
        latency_ms=int((time.perf_counter() - started) * 1000),
        bytes_billed=0,
        sql_preview=GIS_SQL_TEMPLATE,
        facilities=hits,
        fallback_reason=reason,
    )


def query_nearby_facilities(
    lat: float = FIRE_ORIGIN.lat,
    lng: float = FIRE_ORIGIN.lng,
    radius_m: int = 8500,
) -> BigQueryGisTrace:
    """
    执行 BigQuery GIS ST_DWITHIN 空间查询，定位起火点半径内的医院、养老院与避难所。
    通过标准 google.auth.default() 兼容 Cloud Run 服务身份与本地 ADC。
    """
    started = time.perf_counter()
    auth = resolve_bigquery_auth()
    if auth.source != "adc":
        return _cached_osm_fallback(
            lat,
            lng,
            radius_m,
            started,
            reason=auth.detail or "No standard GCP ADC / Cloud Run service identity available.",
        )

    try:
        from google.cloud import bigquery

        project = auth.project or os.getenv("GOOGLE_CLOUD_PROJECT", "aqiao-518116")
        client = bigquery.Client(project=project, credentials=auth.credentials)
        job_config = bigquery.QueryJobConfig(
            maximum_bytes_billed=MAX_BYTES_BILLED,
            query_parameters=[
                bigquery.ScalarQueryParameter("lat", "FLOAT64", lat),
                bigquery.ScalarQueryParameter("lng", "FLOAT64", lng),
                bigquery.ScalarQueryParameter("radius_m", "INT64", radius_m),
            ],
        )
        job = client.query(GIS_SQL_TEMPLATE, job_config=job_config)
        rows = list(job.result(timeout=20))
        elapsed_ms = int((time.perf_counter() - started) * 1000)

        facilities = [
            GisFacilityHit(
                osm_id=str(row.osm_id),
                name=str(row.facility_name),
                category=str(row.category),
                distance_m=float(row.distance_m),
                lat=float(row.lat),
                lng=float(row.lng),
            )
            for row in rows
        ]
        return BigQueryGisTrace(
            mode="bigquery_live",
            center_lat=lat,
            center_lng=lng,
            radius_m=radius_m,
            latency_ms=elapsed_ms,
            bytes_billed=int(job.total_bytes_billed or 0),
            sql_preview=GIS_SQL_TEMPLATE,
            facilities=facilities,
            fallback_reason=None,
        )
    except Exception as exc:  # noqa: BLE001
        return _cached_osm_fallback(
            lat,
            lng,
            radius_m,
            started,
            reason=f"BigQuery GIS fallback: {type(exc).__name__}: {str(exc)[:140]}",
        )
