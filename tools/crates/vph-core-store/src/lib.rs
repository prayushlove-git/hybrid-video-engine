use anyhow::{bail, Context, Result};
use rusqlite::{params, Connection, OptionalExtension, TransactionBehavior};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};

const MIGRATION_0003: &str = include_str!("../../../../migrations/0003_self_evolving_cache.sql");

/// Normalize Windows `\\?\` extended-length UNC prefix so SQLite WAL/SHM paths match Python callers.
pub fn normalize_db_path(p: &Path) -> PathBuf {
    let s = p.to_string_lossy();
    PathBuf::from(s.strip_prefix(r"\\?\").unwrap_or(s.as_ref()))
}

/// Dynamic host-aware RAM budget (never hard-pushes 14 GB on a 16 GB host).
pub fn hw_ram_budget_mb(total_ram_mb: u64, avail_ram_mb: u64) -> u64 {
    let seventy_pct = ((avail_ram_mb as f64) * 0.70).floor() as u64;
    let max_cap = total_ram_mb.saturating_sub(4096).min(20480);
    if max_cap <= 512 {
        return 512;
    }
    seventy_pct.clamp(512, max_cap)
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CacheLookupHit {
    pub cache_key: String,
    pub chunk_id: String,
    pub file_path: String,
    pub size_bytes: i64,
    pub qa_score: f64,
    pub hit_count: i64,
    pub retention_score: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct BreakerStatus {
    pub scope_key: String,
    pub error_code: String,
    pub consecutive_failures: i64,
    pub tripped: bool,
    pub retryable: bool,
    pub action: String,
}

pub struct CoreStore {
    conn: Connection,
}

impl CoreStore {
    pub fn open(db_path: &Path) -> Result<Self> {
        let clean = normalize_db_path(db_path);
        if let Some(parent) = clean.parent() {
            fs::create_dir_all(parent)?;
        }
        let conn = Connection::open(&clean)
            .with_context(|| format!("Failed opening SQLite DB at {}", clean.display()))?;
        conn.execute_batch(
            "PRAGMA journal_mode = WAL;
             PRAGMA synchronous = NORMAL;
             PRAGMA busy_timeout = 10000;
             PRAGMA foreign_keys = ON;
             PRAGMA temp_store = MEMORY;
             PRAGMA cache_size = -16000;
             PRAGMA wal_autocheckpoint = 1000;",
        )?;

        let mut has_fts5 = false;
        let mut stmt = conn.prepare("PRAGMA compile_options")?;
        let opts = stmt.query_map([], |r| r.get::<_, String>(0))?;
        for opt in opts.flatten() {
            if opt.contains("ENABLE_FTS5") {
                has_fts5 = true;
                break;
            }
        }
        drop(stmt);
        if !has_fts5 {
            bail!("SQLite build missing ENABLE_FTS5");
        }

        conn.execute_batch(MIGRATION_0003)?;
        Ok(Self { conn })
    }

    pub fn conn(&self) -> &Connection {
        &self.conn
    }

    pub fn upsert_ready_cache(
        &mut self,
        cache_key: &str,
        chunk_id: &str,
        encoder_key: &str,
        hw_tier: &str,
        artifact_sha256: &str,
        input_manifest_sha256: &str,
        file_path: &Path,
        size_bytes: i64,
        qa_score: f64,
        pinned: bool,
    ) -> Result<()> {
        let tx = self.conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
        tx.execute(
            "INSERT INTO cache_entries(
                cache_key, chunk_id, encoder_key, hw_tier, artifact_sha256,
                input_manifest_sha256, file_path, size_bytes, state, qa_verdict,
                qa_score, failure_class, hit_count, pinned
            ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 'READY', 'PASS', ?9, 'NONE', 1, ?10)
            ON CONFLICT(cache_key) DO UPDATE SET
                file_path = excluded.file_path,
                size_bytes = excluded.size_bytes,
                artifact_sha256 = excluded.artifact_sha256,
                state = 'READY',
                qa_verdict = 'PASS',
                qa_score = excluded.qa_score,
                failure_class = 'NONE',
                hit_count = cache_entries.hit_count + 1,
                last_used_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            params![
                cache_key,
                chunk_id,
                encoder_key,
                hw_tier,
                artifact_sha256,
                input_manifest_sha256,
                file_path.to_string_lossy().as_ref(),
                size_bytes,
                qa_score,
                if pinned { 1 } else { 0 },
            ],
        )?;
        tx.commit()?;
        Ok(())
    }

    pub fn lookup_ranked_cache(&mut self, cache_key: &str, encoder_key: &str) -> Result<Option<CacheLookupHit>> {
        let hit: Option<CacheLookupHit> = self.conn
            .query_row(
                "SELECT cache_key, chunk_id, file_path, size_bytes, qa_score, hit_count, retention_score
                 FROM v_cache_ranked
                 WHERE cache_key = ?1 AND encoder_key = ?2
                 LIMIT 1",
                params![cache_key, encoder_key],
                |r| {
                    Ok(CacheLookupHit {
                        cache_key: r.get(0)?,
                        chunk_id: r.get(1)?,
                        file_path: r.get(2)?,
                        size_bytes: r.get(3)?,
                        qa_score: r.get(4)?,
                        hit_count: r.get(5)?,
                        retention_score: r.get(6)?,
                    })
                },
            )
            .optional()?;
        if let Some(ref h) = hit {
            let p = Path::new(&h.file_path);
            if !p.is_file() || fs::metadata(p).map(|m| m.len() as i64).unwrap_or(0) != h.size_bytes {
                return Ok(None);
            }
            let tx = self.conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
            tx.execute(
                "UPDATE cache_entries
                 SET hit_count = hit_count + 1,
                     last_used_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                 WHERE cache_key = ?1",
                params![cache_key],
            )?;
            tx.commit()?;
        }
        Ok(hit)
    }

    /// Quarantine ONLY on ARTIFACT_DEFECT or SCHEMA_INVALID; INFRA_TRANSIENT never quarantines.
    pub fn record_failure_and_quarantine(
        &mut self,
        scope_key: &str,
        error_code: &str,
        failure_class: &str,
        target_id: &str,
        reason_code: &str,
        evidence_json: &Value,
        source_tool: &str,
    ) -> Result<BreakerStatus> {
        let tx = self.conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
        if matches!(failure_class, "ARTIFACT_DEFECT" | "SCHEMA_INVALID") {
            tx.execute(
                "INSERT INTO quarantine_events(target_kind, target_id, failure_class, reason_code, evidence_json, source_tool)
                 VALUES ('CACHE_ENTRY', ?1, ?2, ?3, ?4, ?5)",
                params![target_id, failure_class, reason_code, evidence_json.to_string(), source_tool],
            )?;
            tx.execute(
                "UPDATE cache_entries SET state = 'QUARANTINED', qa_verdict = 'FAIL', failure_class = ?2
                 WHERE cache_key = ?1",
                params![target_id, failure_class],
            )?;
        }

        let prev: Option<i64> = tx
            .query_row(
                "SELECT consecutive_failures FROM circuit_breaker_state WHERE scope_key = ?1 AND error_code = ?2",
                params![scope_key, error_code],
                |r| r.get(0),
            )
            .optional()?;
        let next = prev.unwrap_or(0) + 1;
        let tripped = next >= 2;
        let rem = json!({
            "failure_class": failure_class,
            "reason_code": reason_code,
            "tripped": tripped,
            "action": if tripped { "HALT_ESCALATE_HUMAN" } else { "RETRY_WITH_REMEDIATION" }
        });
        tx.execute(
            "INSERT INTO circuit_breaker_state(scope_key, error_code, consecutive_failures, tripped, last_remediation_json)
             VALUES (?1, ?2, ?3, ?4, ?5)
             ON CONFLICT(scope_key, error_code) DO UPDATE SET
                consecutive_failures = excluded.consecutive_failures,
                tripped = excluded.tripped,
                last_remediation_json = excluded.last_remediation_json,
                updated_at_utc = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')",
            params![scope_key, error_code, next, if tripped { 1 } else { 0 }, rem.to_string()],
        )?;
        tx.commit()?;

        Ok(BreakerStatus {
            scope_key: scope_key.to_string(),
            error_code: error_code.to_string(),
            consecutive_failures: next,
            tripped,
            retryable: !tripped,
            action: if tripped { "HALT_ESCALATE_HUMAN".to_string() } else { "RETRY_WITH_REMEDIATION".to_string() },
        })
    }

    /// Two-phase tombstone eviction: QUARANTINED first, then lowest retention_score unpinned READY entries.
    pub fn prune_cache(&mut self, max_bytes: i64) -> Result<(usize, i64)> {
        let total: i64 = self.conn.query_row(
            "SELECT COALESCE(SUM(size_bytes), 0) FROM cache_entries WHERE state IN ('READY', 'QUARANTINED')",
            [],
            |r| r.get(0),
        )?;
        if total <= max_bytes {
            return Ok((0, total));
        }

        let mut stmt = self.conn.prepare(
            "SELECT cache_key, file_path, size_bytes FROM v_eviction_candidates",
        )?;
        let rows: Vec<(String, String, i64)> = stmt
            .query_map([], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))?
            .collect::<std::result::Result<Vec<_>, _>>()?;
        drop(stmt);

        let mut current = total;
        let mut evicted = 0usize;
        for (ckey, fpath, sz) in rows {
            if current <= max_bytes {
                break;
            }
            let tx = self.conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
            tx.execute("UPDATE cache_entries SET state = 'EVICTING' WHERE cache_key = ?1", params![ckey])?;
            tx.commit()?;

            let _ = fs::remove_file(&fpath);

            let tx2 = self.conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
            tx2.execute("DELETE FROM cache_entries WHERE cache_key = ?1 AND state = 'EVICTING'", params![ckey])?;
            tx2.commit()?;

            current = current.saturating_sub(sz);
            evicted += 1;
        }
        Ok((evicted, current))
    }

    pub fn rag_search(&self, query: &str, limit: usize) -> Result<Vec<Value>> {
        let has_fts: bool = self.conn.query_row(
            "SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='items_fts')",
            [],
            |r| r.get(0),
        )?;
        if !has_fts {
            return Ok(vec![]);
        }
        let mut stmt = self.conn.prepare(
            "SELECT item_uid, kind, title, summary, path
             FROM items_fts
             WHERE items_fts MATCH ?1
             ORDER BY bm25(items_fts) ASC
             LIMIT ?2",
        )?;
        let rows = stmt.query_map(params![query, limit as i64], |r| {
            Ok(json!({
                "item_uid": r.get::<_, String>(0)?,
                "kind": r.get::<_, String>(1)?,
                "title": r.get::<_, String>(2)?,
                "summary": r.get::<_, String>(3)?,
                "path": r.get::<_, String>(4)?,
            }))
        })?;
        Ok(rows.filter_map(Result::ok).collect())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn tmp_db(name: &str) -> PathBuf {
        let n = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
        std::env::temp_dir().join(format!("vph-store-{name}-{}-{n}.db", std::process::id()))
    }

    #[test]
    fn test_hw_ram_budget_scales_safely() {
        assert_eq!(hw_ram_budget_mb(8192, 5000), 3500);
        assert_eq!(hw_ram_budget_mb(16384, 14000), 9800);
        assert_eq!(hw_ram_budget_mb(32768, 28000), 19600);
    }

    #[test]
    fn test_cache_ranking_infra_transient_guard_and_two_failure_breaker() {
        let dbp = tmp_db("core");
        let mut store = CoreStore::open(&dbp).unwrap();

        let fake_mp4 = dbp.with_extension("mp4");
        fs::write(&fake_mp4, vec![1u8; 2048]).unwrap();
        store.upsert_ready_cache("k1", "c1", "libx264", "tier0", "sha_a", "in_a", &fake_mp4, 2048, 95.0, false).unwrap();
        let hit = store.lookup_ranked_cache("k1", "libx264").unwrap().expect("cache hit");
        assert_eq!(hit.chunk_id, "c1");

        // INFRA_TRANSIENT must NEVER quarantine k1
        let b1 = store.record_failure_and_quarantine("job1", "VRAM_LOW", "INFRA_TRANSIENT", "k1", "low_vram", &json!({}), "vph-cut").unwrap();
        assert!(!b1.tripped && b1.retryable);
        assert!(store.lookup_ranked_cache("k1", "libx264").unwrap().is_some());

        // 2nd consecutive failure trips circuit breaker
        let b2 = store.record_failure_and_quarantine("job1", "VRAM_LOW", "INFRA_TRANSIENT", "k1", "low_vram", &json!({}), "vph-cut").unwrap();
        assert!(b2.tripped && !b2.retryable);
        assert_eq!(b2.action, "HALT_ESCALATE_HUMAN");

        // ARTIFACT_DEFECT quarantines k1 cleanly
        let _ = store.record_failure_and_quarantine("job2", "BLACK_FRAME", "ARTIFACT_DEFECT", "k1", "black_frames", &json!({"n": 5}), "self_check").unwrap();
        assert!(store.lookup_ranked_cache("k1", "libx264").unwrap().is_none());

        let _ = fs::remove_file(&fake_mp4);
        let _ = fs::remove_file(&dbp);
    }
}
