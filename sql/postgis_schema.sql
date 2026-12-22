-- PostgreSQL + PostGIS 等价建表脚本（用于后续迁移到服务端数据库）
-- 当前开发与本地演示默认使用零配置的 DuckDB Spatial，空间 SQL 语法与 PostGIS 高度一致。

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS districts (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(64) UNIQUE NOT NULL,
    area_km2    DOUBLE PRECISION,
    center_lon  DOUBLE PRECISION,
    center_lat  DOUBLE PRECISION,
    geom        GEOMETRY(MultiPolygon, 4326),
    geom_utm    GEOMETRY(MultiPolygon, 32649)
);

CREATE TABLE IF NOT EXISTS pois (
    osm_id      VARCHAR(64) PRIMARY KEY,
    name        VARCHAR(256) NOT NULL,
    category    VARCHAR(32) NOT NULL,
    sub_type    VARCHAR(64),
    district    VARCHAR(64),
    lon         DOUBLE PRECISION,
    lat         DOUBLE PRECISION,
    geom        GEOMETRY(Point, 4326),
    geom_utm    GEOMETRY(Point, 32649)
);

CREATE TABLE IF NOT EXISTS landmarks (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(128) UNIQUE NOT NULL,
    category    VARCHAR(64),
    district    VARCHAR(64),
    lon         DOUBLE PRECISION,
    lat         DOUBLE PRECISION,
    geom        GEOMETRY(Point, 4326),
    geom_utm    GEOMETRY(Point, 32649)
);

-- 空间索引（GIST）：大幅加速 ST_DWithin / ST_Intersects 查询
CREATE INDEX IF NOT EXISTS idx_districts_geom_utm ON districts USING GIST (geom_utm);
CREATE INDEX IF NOT EXISTS idx_pois_geom_utm      ON pois      USING GIST (geom_utm);
CREATE INDEX IF NOT EXISTS idx_pois_category      ON pois (category, district);
CREATE INDEX IF NOT EXISTS idx_landmarks_geom_utm ON landmarks USING GIST (geom_utm);
