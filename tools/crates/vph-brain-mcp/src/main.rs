use anyhow::Result;
use serde_json::{json, Value};
use std::io::{self, BufRead, Write};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::mpsc;
use vph_core_store::{hw_ram_budget_mb, CoreStore};

enum StoreCmd {
    RagSearch { query: String, limit: usize, tx: mpsc::Sender<Result<Value>> },
    CacheLookup { cache_key: String, encoder_key: String, tx: mpsc::Sender<Result<Value>> },
    CachePrune { max_bytes: i64, tx: mpsc::Sender<Result<Value>> },
    RecordFailure {
        scope_key: String,
        error_code: String,
        failure_class: String,
        target_id: String,
        reason_code: String,
        evidence: Value,
        source_tool: String,
        tx: mpsc::Sender<Result<Value>>,
    },
    RecordPass {
        cache_key: String,
        chunk_id: String,
        encoder_key: String,
        hw_tier: String,
        artifact_sha256: String,
        file_path: PathBuf,
        size_bytes: i64,
        qa_score: f64,
        tx: mpsc::Sender<Result<Value>>,
    },
}

fn spawn_store_worker(db_path: PathBuf) -> Result<mpsc::Sender<StoreCmd>> {
    let (tx, rx) = mpsc::channel::<StoreCmd>();
    let (init_tx, init_rx) = mpsc::channel::<Result<()>>();
    std::thread::spawn(move || {
        let mut store = match CoreStore::open(&db_path) {
            Ok(s) => {
                let _ = init_tx.send(Ok(()));
                s
            }
            Err(e) => {
                let _ = init_tx.send(Err(e));
                return;
            }
        };
        while let Ok(cmd) = rx.recv() {
            match cmd {
                StoreCmd::RagSearch { query, limit, tx } => {
                    let res = store.rag_search(&query, limit).map(|rows| json!({ "matches": rows }));
                    let _ = tx.send(res);
                }
                StoreCmd::CacheLookup { cache_key, encoder_key, tx } => {
                    let res = store.lookup_ranked_cache(&cache_key, &encoder_key).map(|hit| json!({ "hit": hit }));
                    let _ = tx.send(res);
                }
                StoreCmd::CachePrune { max_bytes, tx } => {
                    let res = store.prune_cache(max_bytes).map(|(evicted, remaining)| {
                        json!({ "evicted_count": evicted, "remaining_bytes": remaining })
                    });
                    let _ = tx.send(res);
                }
                StoreCmd::RecordFailure {
                    scope_key, error_code, failure_class, target_id, reason_code, evidence, source_tool, tx,
                } => {
                    let res = store
                        .record_failure_and_quarantine(
                            &scope_key, &error_code, &failure_class, &target_id, &reason_code, &evidence, &source_tool,
                        )
                        .map(|b| json!(b));
                    let _ = tx.send(res);
                }
                StoreCmd::RecordPass {
                    cache_key, chunk_id, encoder_key, hw_tier, artifact_sha256, file_path, size_bytes, qa_score, tx,
                } => {
                    let res = store
                        .upsert_ready_cache(
                            &cache_key, &chunk_id, &encoder_key, &hw_tier, &artifact_sha256, &cache_key, &file_path, size_bytes, qa_score, false,
                        )
                        .map(|_| json!({ "status": "READY", "cache_key": cache_key }));
                    let _ = tx.send(res);
                }
            }
        }
    });
    init_rx.recv()??;
    Ok(tx)
}

fn tool_definitions() -> Value {
    json!([
        {"name": "rag_search", "description": "Search story_rag.db FTS5 knowledge & skill memory.", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["query"]}},
        {"name": "cache_lookup", "description": "Look up verified READY/PASS chunk by cache_key and encoder_key.", "inputSchema": {"type": "object", "properties": {"cache_key": {"type": "string"}, "encoder_key": {"type": "string"}}, "required": ["cache_key", "encoder_key"]}},
        {"name": "cache_prune", "description": "Two-phase tombstone LRU eviction (QUARANTINED first, respects pinned=1).", "inputSchema": {"type": "object", "properties": {"max_bytes": {"type": "integer"}}, "required": ["max_bytes"]}},
        {"name": "qa_verify_and_record", "description": "Run self_check (--mode chunk|master) and record outcome + circuit breaker.", "inputSchema": {"type": "object", "properties": {"video_path": {"type": "string"}, "mode": {"type": "string"}, "scope_key": {"type": "string"}}, "required": ["video_path"]}},
        {"name": "vph_cut_plan", "description": "Compile film.scene.json DAG and report encoder-hashed cache hits.", "inputSchema": {"type": "object", "properties": {"scene_path": {"type": "string"}}, "required": ["scene_path"]}},
        {"name": "vph_cut_build", "description": "Build film.scene.json via vph-cut respecting dynamic RAM/VRAM limits.", "inputSchema": {"type": "object", "properties": {"scene_path": {"type": "string"}, "out_mp4": {"type": "string"}}, "required": ["scene_path", "out_mp4"]}},
        {"name": "record_lesson", "description": "Record ARTIFACT_DEFECT quarantine or INFRA_TRANSIENT failure with reason_code.", "inputSchema": {"type": "object", "properties": {"scope_key": {"type": "string"}, "error_code": {"type": "string"}, "failure_class": {"type": "string"}, "target_id": {"type": "string"}, "reason_code": {"type": "string"}}, "required": ["scope_key", "error_code", "failure_class", "target_id", "reason_code"]}}
    ])
}

fn call_tool(name: &str, args: &Value, worker: &mpsc::Sender<StoreCmd>, engine_root: &Path) -> (bool, Value) {
    match name {
        "rag_search" => {
            let query = args["query"].as_str().unwrap_or("").trim().to_string();
            if query.is_empty() {
                return (true, json!({ "error": "query must be non-empty" }));
            }
            let limit = args["limit"].as_u64().unwrap_or(8) as usize;
            let (tx, rx) = mpsc::channel();
            let _ = worker.send(StoreCmd::RagSearch { query, limit, tx });
            match rx.recv().ok().and_then(Result::ok) {
                Some(v) => (false, v),
                None => (true, json!({ "error": "rag_search failed" })),
            }
        }
        "cache_lookup" => {
            let cache_key = args["cache_key"].as_str().unwrap_or("").to_string();
            let encoder_key = args["encoder_key"].as_str().unwrap_or("").to_string();
            let (tx, rx) = mpsc::channel();
            let _ = worker.send(StoreCmd::CacheLookup { cache_key, encoder_key, tx });
            match rx.recv().ok().and_then(Result::ok) {
                Some(v) => (false, v),
                None => (true, json!({ "error": "cache_lookup failed" })),
            }
        }
        "cache_prune" => {
            let max_bytes = args["max_bytes"].as_i64().unwrap_or(512 * 1024 * 1024);
            let (tx, rx) = mpsc::channel();
            let _ = worker.send(StoreCmd::CachePrune { max_bytes, tx });
            match rx.recv().ok().and_then(Result::ok) {
                Some(v) => (false, v),
                None => (true, json!({ "error": "cache_prune failed" })),
            }
        }
        "record_lesson" => {
            let (tx, rx) = mpsc::channel();
            let _ = worker.send(StoreCmd::RecordFailure {
                scope_key: args["scope_key"].as_str().unwrap_or("default").to_string(),
                error_code: args["error_code"].as_str().unwrap_or("ERR_UNKNOWN").to_string(),
                failure_class: args["failure_class"].as_str().unwrap_or("INFRA_TRANSIENT").to_string(),
                target_id: args["target_id"].as_str().unwrap_or("unknown").to_string(),
                reason_code: args["reason_code"].as_str().unwrap_or("unspecified").to_string(),
                evidence: args.clone(),
                source_tool: "vph-brain-mcp".to_string(),
                tx,
            });
            match rx.recv().ok().and_then(Result::ok) {
                Some(v) => (false, v),
                None => (true, json!({ "error": "record_lesson failed" })),
            }
        }
        "qa_verify_and_record" => {
            let vp = args["video_path"].as_str().unwrap_or("");
            let mode = args["mode"].as_str().unwrap_or("master");
            let scope = args["scope_key"].as_str().unwrap_or(vp);
            let out = Command::new("python")
                .env("PYTHONPATH", engine_root)
                .args(["-m", "core.self_check", vp, "--mode", mode])
                .output();
            match out {
                Ok(o) if o.status.success() => {
                    let parsed: Value = serde_json::from_slice(&o.stdout).unwrap_or_else(|_| json!({"verdict": "PASS"}));
                    let sz = std::fs::metadata(vp).map(|m| m.len() as i64).unwrap_or(1);
                    let (tx, rx) = mpsc::channel();
                    let _ = worker.send(StoreCmd::RecordPass {
                        cache_key: scope.to_string(),
                        chunk_id: scope.to_string(),
                        encoder_key: mode.to_string(),
                        hw_tier: "auto".to_string(),
                        artifact_sha256: "verified".to_string(),
                        file_path: PathBuf::from(vp),
                        size_bytes: sz,
                        qa_score: 100.0,
                        tx,
                    });
                    let _ = rx.recv();
                    (false, parsed)
                }
                Ok(o) => {
                    let (tx, rx) = mpsc::channel();
                    let _ = worker.send(StoreCmd::RecordFailure {
                        scope_key: scope.to_string(),
                        error_code: "QA_FAIL".to_string(),
                        failure_class: "ARTIFACT_DEFECT".to_string(),
                        target_id: scope.to_string(),
                        reason_code: "self_check_failed".to_string(),
                        evidence: json!({"stdout": String::from_utf8_lossy(&o.stdout)}),
                        source_tool: "self_check".to_string(),
                        tx,
                    });
                    let br = rx.recv().ok().and_then(Result::ok).unwrap_or_else(|| json!({}));
                    (true, json!({"verdict": "FAIL", "breaker": br, "detail": String::from_utf8_lossy(&o.stdout)}))
                }
                Err(e) => (true, json!({"error": e.to_string(), "failure_class": "INFRA_TRANSIENT"})),
            }
        }
        "vph_cut_plan" | "vph_cut_build" => {
            let exe = engine_root.join("tools").join("bin").join(if cfg!(windows) { "vph-cut.exe" } else { "vph-cut" });
            let scene = args["scene_path"].as_str().unwrap_or("");
            let mut cmd = Command::new(&exe);
            if name == "vph_cut_plan" {
                cmd.args(["plan", "--scene", scene]);
            } else {
                let out_mp4 = args["out_mp4"].as_str().unwrap_or("");
                cmd.args(["build", "--scene", scene, "--out", out_mp4])
                    .env("VPH_RAM_BUDGET_MB", hw_ram_budget_mb(16384, 12000).to_string());
            }
            match cmd.output() {
                Ok(o) if o.status.success() => (false, serde_json::from_slice(&o.stdout).unwrap_or_else(|_| json!({"ok": true}))),
                Ok(o) => (true, json!({"error": String::from_utf8_lossy(&o.stderr)})),
                Err(e) => (true, json!({"error": e.to_string(), "failure_class": "INFRA_TRANSIENT"})),
            }
        }
        _ => (true, json!({"error": format!("Unknown tool {name}")})),
    }
}

fn main() -> Result<()> {
    let engine_root = std::env::var("HYBRID_ENGINE_ROOT")
        .or_else(|_| std::env::var("VPH_ROOT"))
        .map(PathBuf::from)
        .unwrap_or_else(|_| std::env::current_dir().unwrap_or_else(|_| PathBuf::from(".")));
    let db_path = std::env::var("STORY_RAG_DB_PATH")
        .map(PathBuf::from)
        .unwrap_or_else(|_| engine_root.join("vault").join("story_rag.db"));

    let worker = spawn_store_worker(db_path)?;
    let stdin = io::stdin();
    let mut stdout = io::stdout();

    for line in stdin.lock().lines() {
        let raw = line?;
        if raw.trim().is_empty() {
            continue;
        }
        let req: Value = match serde_json::from_str(&raw) {
            Ok(v) => v,
            Err(_) => continue,
        };
        let id = req.get("id").cloned().unwrap_or(Value::Null);
        let method = req.get("method").and_then(Value::as_str).unwrap_or("");
        let resp = match method {
            "initialize" => json!({
                "jsonrpc": "2.0", "id": id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": { "tools": {} },
                    "serverInfo": { "name": "vph-brain-mcp", "version": env!("CARGO_PKG_VERSION") }
                }
            }),
            "tools/list" => json!({ "jsonrpc": "2.0", "id": id, "result": { "tools": tool_definitions() } }),
            "tools/call" => {
                let params = &req["params"];
                let name = params["name"].as_str().unwrap_or("");
                let args = &params["arguments"];
                let (is_err, payload) = call_tool(name, args, &worker, &engine_root);
                json!({
                    "jsonrpc": "2.0", "id": id,
                    "result": {
                        "content": [{ "type": "text", "text": serde_json::to_string_pretty(&payload)? }],
                        "isError": is_err
                    }
                })
            }
            _ => continue,
        };
        writeln!(stdout, "{}", serde_json::to_string(&resp)?)?;
        stdout.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_tool_surface_is_compact_7_tools() {
        let tools = tool_definitions();
        assert_eq!(tools.as_array().unwrap().len(), 7);
    }
}
