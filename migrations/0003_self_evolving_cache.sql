-- Idempotent migration for self-evolving cache ranking, provenance-backed quarantine,
-- and monotonic 2-failure circuit breaker. Compatible with existing story_rag.db tables.

BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version         INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    applied_at_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

-- 1. Ranked, state-enforced chunk/render cache index
CREATE TABLE IF NOT EXISTS cache_entries (
    cache_key               TEXT PRIMARY KEY,
    chunk_id                TEXT NOT NULL,
    encoder_key             TEXT NOT NULL,
    hw_tier                 TEXT NOT NULL,
    artifact_sha256         TEXT NOT NULL,
    input_manifest_sha256   TEXT NOT NULL,
    file_path               TEXT NOT NULL,
    size_bytes              INTEGER NOT NULL CHECK (size_bytes >= 0),
    state                   TEXT NOT NULL
        CHECK (state IN ('WRITING', 'READY', 'QUARANTINED', 'EVICTING')),
    qa_verdict              TEXT NOT NULL
        CHECK (qa_verdict IN ('PENDING', 'PASS', 'WARN', 'FAIL')),
    qa_score                REAL NOT NULL DEFAULT 0.0
        CHECK (qa_score >= 0.0 AND qa_score <= 100.0),
    failure_class           TEXT NOT NULL DEFAULT 'NONE'
        CHECK (failure_class IN ('NONE', 'INFRA_TRANSIENT', 'ARTIFACT_DEFECT', 'SCHEMA_INVALID')),
    hit_count               INTEGER NOT NULL DEFAULT 0 CHECK (hit_count >= 0),
    pinned                  INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    created_at_utc          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    last_used_utc           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    expires_at_utc          TEXT,

    CHECK (state != 'READY' OR (qa_verdict = 'PASS' AND size_bytes > 0)),
    CHECK (state != 'QUARANTINED' OR failure_class IN ('ARTIFACT_DEFECT', 'SCHEMA_INVALID'))
);

CREATE INDEX IF NOT EXISTS idx_cache_lookup
    ON cache_entries(state, encoder_key, qa_verdict, cache_key);
CREATE INDEX IF NOT EXISTS idx_cache_artifact_sha
    ON cache_entries(artifact_sha256);
CREATE INDEX IF NOT EXISTS idx_cache_eviction
    ON cache_entries(pinned, state, last_used_utc);
CREATE INDEX IF NOT EXISTS idx_cache_input_manifest
    ON cache_entries(input_manifest_sha256);

CREATE TRIGGER IF NOT EXISTS trg_cache_no_silent_poison
BEFORE UPDATE ON cache_entries
WHEN OLD.state = 'READY'
  AND OLD.qa_verdict = 'PASS'
  AND NEW.state = 'READY'
  AND NEW.qa_verdict != 'PASS'
BEGIN
    SELECT RAISE(ABORT, 'INVARIANT_VIOLATION: cannot downgrade READY/PASS cache entry');
END;

-- 2. Append-only quarantine provenance log
CREATE TABLE IF NOT EXISTS quarantine_events (
    event_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    target_kind     TEXT NOT NULL CHECK (target_kind IN ('CACHE_ENTRY', 'MEDIA_ASSET', 'MASTER_VIDEO')),
    target_id       TEXT NOT NULL,
    failure_class   TEXT NOT NULL CHECK (failure_class IN ('ARTIFACT_DEFECT', 'SCHEMA_INVALID', 'MANUAL_REVIEW')),
    reason_code     TEXT NOT NULL CHECK (length(trim(reason_code)) >= 3),
    evidence_json   TEXT NOT NULL,
    source_tool     TEXT NOT NULL,
    created_at_utc  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_quarantine_target
    ON quarantine_events(target_kind, target_id, created_at_utc DESC);

-- 3. Persistent 2-failure circuit breaker
CREATE TABLE IF NOT EXISTS circuit_breaker_state (
    scope_key             TEXT NOT NULL,
    error_code            TEXT NOT NULL,
    consecutive_failures  INTEGER NOT NULL DEFAULT 0 CHECK (consecutive_failures >= 0),
    tripped               INTEGER NOT NULL DEFAULT 0 CHECK (tripped IN (0, 1)),
    last_remediation_json TEXT NOT NULL,
    updated_at_utc        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (scope_key, error_code)
);

-- 4. Portable ranked views (zero SQLITE_ENABLE_MATH_FUNCTIONS dependency)
CREATE VIEW IF NOT EXISTS v_cache_ranked AS
SELECT
    cache_key,
    chunk_id,
    encoder_key,
    hw_tier,
    artifact_sha256,
    file_path,
    size_bytes,
    qa_score,
    hit_count,
    pinned,
    last_used_utc,
    ROUND(
        qa_score
        + (CASE WHEN hit_count > 50 THEN 50 ELSE hit_count END) * 1.5
        + (pinned * 100.0)
        - (MAX(0.0, julianday('now') - julianday(last_used_utc)) * 2.0),
        3
    ) AS retention_score
FROM cache_entries
WHERE state = 'READY' AND qa_verdict = 'PASS'
ORDER BY retention_score DESC, last_used_utc DESC;

CREATE VIEW IF NOT EXISTS v_eviction_candidates AS
SELECT
    cache_key,
    file_path,
    size_bytes,
    state,
    last_used_utc,
    CASE WHEN state = 'QUARANTINED' THEN 0 ELSE 1 END AS eviction_priority,
    ROUND(
        qa_score
        + (CASE WHEN hit_count > 50 THEN 50 ELSE hit_count END) * 1.5
        - (MAX(0.0, julianday('now') - julianday(last_used_utc)) * 2.0),
        3
    ) AS retention_score
FROM cache_entries
WHERE pinned = 0
  AND state IN ('QUARANTINED', 'READY')
  AND (
      state = 'QUARANTINED'
      OR (julianday('now') - julianday(last_used_utc)) * 1440.0 >= 15.0
  )
ORDER BY eviction_priority ASC, retention_score ASC, last_used_utc ASC;

INSERT OR IGNORE INTO schema_migrations (version, name)
VALUES (3, '0003_self_evolving_cache');

COMMIT;
