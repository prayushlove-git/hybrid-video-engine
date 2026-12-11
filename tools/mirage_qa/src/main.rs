//! Pure-Rust video scanner: pipes decoded RGB frames from FFmpeg, computes exact per-frame
//! motion/freeze/black metrics, calls `libcactus.dll` (`cactus_load`, `cactus_describe`) directly
//! with zero Python, flags Mirage bbox/subject anomalies, builds a contact sheet, and optionally
//! hands off to the Deeper Vision Layer (`cloud_video_qa.py` or a local OpenAI-compatible VLM).

use anyhow::{bail, Context, Result};
use libloading::{Library, Symbol};
use serde_json::{json, Value};
use std::env;
use std::ffi::{CStr, CString};
use std::fs;
use std::io::Read;
use std::os::raw::{c_char, c_int};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Instant;

const MIRAGE_FLAG: c_int = 4;
const DESCRIBE_BUF_BYTES: usize = 4 * 1024 * 1024;
const BLACK_LUMA_THRESH: f64 = 8.0;
const FREEZE_MAE_THRESH: f64 = 1.2;
const MIN_FREEZE_SEC: f64 = 0.5;
const SPIKE_MAE_FACTOR: f64 = 2.0;

struct Config {
    video: PathBuf,
    out_dir: PathBuf,
    dll: Option<PathBuf>,
    weights: Option<PathBuf>,
    width: u32,
    height: u32,
    mirage_interval_sec: f64,
    deep_qa: bool,
    deep_vlm_url: Option<String>,
    deep_vlm_model: String,
    threads: c_int,
}

struct CactusEngine {
    _lib: Library,
    cactus_load: unsafe extern "C" fn(*const u8, u64) -> c_int,
    cactus_models: unsafe extern "C" fn() -> c_int,
    cactus_last_error: unsafe extern "C" fn() -> *const c_char,
    cactus_set_threads: unsafe extern "C" fn(c_int),
    cactus_describe: unsafe extern "C" fn(
        *const u8,
        c_int,
        c_int,
        *const c_char,
        *const c_char,
        *const c_char,
        *mut c_char,
        c_int,
    ) -> c_int,
}

impl CactusEngine {
    fn load(dll_path: &Path, weights_path: &Path, threads: c_int) -> Result<Self> {
        let weights = fs::read(weights_path)
            .with_context(|| format!("Failed to read Mirage weights at {}", weights_path.display()))?;
        let engine = unsafe {
            let lib = Library::new(dll_path)
                .with_context(|| format!("Failed to load DLL {}", dll_path.display()))?;
            let cactus_load: Symbol<unsafe extern "C" fn(*const u8, u64) -> c_int> =
                lib.get(b"cactus_load\0")?;
            let cactus_models: Symbol<unsafe extern "C" fn() -> c_int> =
                lib.get(b"cactus_models\0")?;
            let cactus_last_error: Symbol<unsafe extern "C" fn() -> *const c_char> =
                lib.get(b"cactus_last_error\0")?;
            let cactus_set_threads: Symbol<unsafe extern "C" fn(c_int)> =
                lib.get(b"cactus_set_threads\0")?;
            let cactus_describe: Symbol<
                unsafe extern "C" fn(
                    *const u8,
                    c_int,
                    c_int,
                    *const c_char,
                    *const c_char,
                    *const c_char,
                    *mut c_char,
                    c_int,
                ) -> c_int,
            > = lib.get(b"cactus_describe\0")?;

            let engine = Self {
                cactus_load: *cactus_load,
                cactus_models: *cactus_models,
                cactus_last_error: *cactus_last_error,
                cactus_set_threads: *cactus_set_threads,
                cactus_describe: *cactus_describe,
                _lib: lib,
            };
            (engine.cactus_set_threads)(threads);
            let rc = (engine.cactus_load)(weights.as_ptr(), weights.len() as u64);
            if rc < 0 {
                bail!("cactus_load failed ({rc}): {}", engine.last_error());
            }
            let flags = (engine.cactus_models)();
            if (flags & MIRAGE_FLAG) == 0 {
                bail!("Loaded archive is not a Mirage model (flags={flags})");
            }
            engine
        };
        Ok(engine)
    }

    fn last_error(&self) -> String {
        unsafe {
            let ptr = (self.cactus_last_error)();
            if ptr.is_null() {
                "unknown error".to_string()
            } else {
                CStr::from_ptr(ptr).to_string_lossy().into_owned()
            }
        }
    }

    fn describe_rgb(&self, rgb: &[u8], width: u32, height: u32) -> Result<Value> {
        let expected = (width as usize) * (height as usize) * 3;
        if rgb.len() != expected {
            bail!("RGB buffer size {} != expected {}", rgb.len(), expected);
        }
        let opts = CString::new("{}")?;
        let mut out_buf = vec![0u8; DESCRIBE_BUF_BYTES];
        let rc = unsafe {
            (self.cactus_describe)(
                rgb.as_ptr(),
                width as c_int,
                height as c_int,
                opts.as_ptr(),
                std::ptr::null(),
                std::ptr::null(),
                out_buf.as_mut_ptr() as *mut c_char,
                out_buf.len() as c_int,
            )
        };
        if rc < 0 {
            bail!("cactus_describe failed ({rc}): {}", self.last_error());
        }
        let text = unsafe { CStr::from_ptr(out_buf.as_ptr() as *const c_char) }
            .to_string_lossy();
        serde_json::from_str(&text).context("Invalid JSON returned by cactus_describe")
    }
}

fn find_newest_file(root: &Path, target_name: &str) -> Option<PathBuf> {
    let mut best: Option<(std::time::SystemTime, PathBuf)> = None;
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else { continue };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                stack.push(path);
            } else if path.file_name().and_then(|s| s.to_str()) == Some(target_name) {
                let mtime = entry
                    .metadata()
                    .and_then(|m| m.modified())
                    .unwrap_or(std::time::UNIX_EPOCH);
                if best.as_ref().map_or(true, |(t, _)| mtime > *t) {
                    best = Some((mtime, path));
                }
            }
        }
    }
    best.map(|(_, p)| p)
}

fn resolve_cactus_paths(cfg: &Config) -> Result<(PathBuf, PathBuf)> {
    let home = env::var_os("USERPROFILE")
        .or_else(|| env::var_os("HOME"))
        .map(PathBuf::from)
        .context("Missing USERPROFILE/HOME env var")?;
    let cache_root = home.join(".cache").join("cactus");

    let dll = match &cfg.dll {
        Some(p) => p.clone(),
        None => find_newest_file(&cache_root.join("engine"), "libcactus.dll")
            .context("libcactus.dll not found under ~/.cache/cactus/engine")?,
    };
    let weights = match &cfg.weights {
        Some(p) => p.clone(),
        None => find_newest_file(&cache_root.join("models").join("mirage"), "mirage.cact")
            .context("mirage.cact not found under ~/.cache/cactus/models/mirage")?,
    };
    Ok((dll, weights))
}

fn probe_video(video: &Path) -> Result<(u32, u32, f64, f64)> {
    let out = Command::new("ffprobe")
        .args(["-v", "error", "-select_streams", "v:0", "-show_entries"])
        .arg("stream=width,height,r_frame_rate,duration:format=duration")
        .args(["-of", "json"])
        .arg(video)
        .output()
        .context("Failed to execute ffprobe")?;
    if !out.status.success() {
        bail!("ffprobe failed: {}", String::from_utf8_lossy(&out.stderr));
    }
    let v: Value = serde_json::from_slice(&out.stdout)?;
    let stream = v["streams"].get(0).context("No video stream found")?;
    let w = stream["width"].as_u64().unwrap_or(1920) as u32;
    let h = stream["height"].as_u64().unwrap_or(1080) as u32;
    let fps_str = stream["r_frame_rate"].as_str().unwrap_or("24/1");
    let fps = parse_rate(fps_str).unwrap_or(24.0);
    let dur = stream["duration"]
        .as_str()
        .or_else(|| v["format"]["duration"].as_str())
        .and_then(|s| s.parse::<f64>().ok())
        .unwrap_or(0.0);
    Ok((w, h, fps, dur))
}

fn parse_rate(rate: &str) -> Option<f64> {
    if let Some((num, den)) = rate.split_once('/') {
        let n: f64 = num.trim().parse().ok()?;
        let d: f64 = den.trim().parse().ok()?;
        if d > 0.0 {
            return Some(n / d);
        }
    }
    rate.trim().parse().ok()
}

fn frame_luma_and_mae(cur: &[u8], prev: Option<&[u8]>) -> (f64, Option<f64>) {
    let mut luma_sum: u64 = 0;
    let mut diff_sum: u64 = 0;
    let pixels = cur.len() / 3;
    for chunk in cur.chunks_exact(3) {
        // Fast integer Rec.601 approximation for frame energy/black checks.
        let y = (77 * chunk[0] as u64 + 150 * chunk[1] as u64 + 29 * chunk[2] as u64) >> 8;
        luma_sum += y;
    }
    let mean_luma = if pixels > 0 { luma_sum as f64 / pixels as f64 } else { 0.0 };
    let mae = prev.map(|p| {
        for (a, b) in cur.iter().zip(p.iter()) {
            diff_sum += a.abs_diff(*b) as u64;
        }
        if cur.is_empty() { 0.0 } else { diff_sum as f64 / cur.len() as f64 }
    });
    (mean_luma, mae)
}

fn max_object_area_ratio(desc: &Value) -> (f64, Vec<String>) {
    let mut max_area = 0.0f64;
    let mut names = Vec::new();
    if let Some(objs) = desc["objects"].as_array() {
        for o in objs {
            if let Some(name) = o["name"].as_str() {
                if !name.is_empty() {
                    names.push(name.to_string());
                }
            }
            if let Some(b) = o["bbox"].as_array() {
                if b.len() == 4 {
                    let x0 = b[0].as_f64().unwrap_or(0.0);
                    let y0 = b[1].as_f64().unwrap_or(0.0);
                    let x1 = b[2].as_f64().unwrap_or(0.0);
                    let y1 = b[3].as_f64().unwrap_or(0.0);
                    // Mirage coordinates are normalized 0..1000.
                    let area = ((x1 - x0).max(0.0) * (y1 - y0).max(0.0)) / 1_000_000.0;
                    if area > max_area {
                        max_area = area;
                    }
                }
            }
        }
    }
    (max_area, names)
}

fn build_contact_sheet_filter(timestamps: &[f64], fps: f64) -> Option<(String, Vec<u64>, usize, usize)> {
    if timestamps.is_empty() {
        return None;
    }
    let safe_fps = if fps > 0.0 { fps } else { 24.0 };
    let mut frames: Vec<u64> = timestamps
        .iter()
        .map(|t| (t.max(0.0) * safe_fps).round() as u64)
        .collect();
    frames.sort_unstable();
    frames.dedup();
    if frames.is_empty() {
        return None;
    }
    let expr = frames
        .iter()
        .map(|f| format!("eq(n,{f})"))
        .collect::<Vec<_>>()
        .join("+");
    let cols = frames.len().min(3).max(1);
    let rows = (frames.len() + cols - 1) / cols;
    let filter = format!("select='{expr}',scale=640:360,tile={cols}x{rows}");
    Some((filter, frames, cols, rows))
}

fn export_contact_sheet(video: &Path, timestamps: &[f64], fps: f64, out_jpg: &Path) -> Result<()> {
    let Some((filter, _, _, _)) = build_contact_sheet_filter(timestamps, fps) else {
        return Ok(());
    };
    let status = Command::new("ffmpeg")
        .args(["-y", "-v", "error", "-i"])
        .arg(video)
        .args(["-vf", &filter, "-fps_mode", "vfr", "-frames:v", "1", "-q:v", "2"])
        .arg(out_jpg)
        .status()
        .context("Failed to run ffmpeg for contact sheet")?;
    if !status.success() {
        bail!("ffmpeg contact sheet export failed with {status}");
    }
    Ok(())
}

fn run_deep_qa(cfg: &Config, timeline_path: &Path, contact_sheet: &Path) -> Result<Value> {
    if let Some(url) = &cfg.deep_vlm_url {
        let prompt = format!(
            "Analyze the attached contact sheet and Rust/Mirage telemetry for {}. Identify visual/mesh/cloth defects and describe what happens across the timeline.",
            cfg.video.display()
        );
        // Delegate HTTP/base64 call to curl or Python only when an external local OpenAI VLM server URL is supplied.
        let script = r#"
import base64, json, sys, urllib.request
url, model, img_path, tl_path, prompt = sys.argv[1:6]
b64 = base64.b64encode(open(img_path, 'rb').read()).decode('ascii')
tl = open(tl_path, 'r', encoding='utf-8').read()[:6000]
body = json.dumps({
  "model": model,
  "temperature": 0.1,
  "messages": [{"role": "user", "content": [
    {"type": "text", "text": prompt + "\nTelemetry:\n" + tl},
    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}
  ]}]
}).encode('utf-8')
req = urllib.request.Request(url.rstrip('/') + '/v1/chat/completions', data=body, headers={'Content-Type': 'application/json'})
with urllib.request.urlopen(req, timeout=180) as r:
    print(r.read().decode('utf-8'))
"#;
        let vph_root = env::var("VPH_ROOT").map(PathBuf::from).unwrap_or_else(|_| PathBuf::from("."));
        let py_exe = env::var("VPH_PYTHON").unwrap_or_else(|_| {
            let win_venv = vph_root.join("envs").join("core_gpu").join("Scripts").join("python.exe");
            let posix_venv = vph_root.join("envs").join("core_gpu").join("bin").join("python");
            if win_venv.is_file() {
                win_venv.to_string_lossy().into_owned()
            } else if posix_venv.is_file() {
                posix_venv.to_string_lossy().into_owned()
            } else {
                "python".to_string()
            }
        });
        let out = Command::new(&py_exe)
            .args(["-c", script, url, &cfg.deep_vlm_model])
            .arg(contact_sheet)
            .arg(timeline_path)
            .arg(&prompt)
            .output()
            .context("Failed calling local VLM URL")?;
        if !out.status.success() {
            bail!("Local VLM call failed: {}", String::from_utf8_lossy(&out.stderr));
        }
        return serde_json::from_slice(&out.stdout).context("Invalid local VLM JSON");
    }

    let deep_out = cfg.out_dir.join("cloud_deep_qa.json");
    let vph_root = env::var("VPH_ROOT").map(PathBuf::from).unwrap_or_else(|_| PathBuf::from("."));
    let py_exe = env::var("VPH_PYTHON").unwrap_or_else(|_| {
        let win_venv = vph_root.join("envs").join("core_gpu").join("Scripts").join("python.exe");
        let posix_venv = vph_root.join("envs").join("core_gpu").join("bin").join("python");
        if win_venv.is_file() {
            win_venv.to_string_lossy().into_owned()
        } else if posix_venv.is_file() {
            posix_venv.to_string_lossy().into_owned()
        } else {
            "python".to_string()
        }
    });
    let qa_script = vph_root.join("scripts").join("cloud_video_qa.py");
    let out = Command::new(&py_exe)
        .arg(&qa_script)
        .arg(&cfg.video)
        .args(["--out"])
        .arg(&deep_out)
        .arg("--cleanup")
        .output()
        .context("Failed to execute cloud_video_qa.py")?;
    if !out.status.success() {
        bail!(
            "cloud_video_qa.py failed ({}): {}",
            out.status,
            String::from_utf8_lossy(&out.stderr)
        );
    }
    let raw = fs::read_to_string(&deep_out).context("Missing cloud_deep_qa.json")?;
    serde_json::from_str(&raw).context("Invalid cloud_deep_qa.json")
}

fn parse_args() -> Result<Config> {
    let mut args = env::args().skip(1);
    let mut video: Option<PathBuf> = None;
    let mut out_dir: Option<PathBuf> = None;
    let mut dll: Option<PathBuf> = None;
    let mut weights: Option<PathBuf> = None;
    let mut width = 640u32;
    let mut height = 360u32;
    let mut mirage_interval_sec = 2.0f64;
    let mut deep_qa = false;
    let mut deep_vlm_url: Option<String> = None;
    let mut deep_vlm_model = "qwen3-vl:2b".to_string();
    let mut threads: c_int = 0;

    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--video" => video = Some(PathBuf::from(args.next().context("--video needs value")?)),
            "--out-dir" => out_dir = Some(PathBuf::from(args.next().context("--out-dir needs value")?)),
            "--dll" => dll = Some(PathBuf::from(args.next().context("--dll needs value")?)),
            "--weights" => weights = Some(PathBuf::from(args.next().context("--weights needs value")?)),
            "--width" => width = args.next().context("--width needs value")?.parse()?,
            "--height" => height = args.next().context("--height needs value")?.parse()?,
            "--mirage-interval" => {
                mirage_interval_sec = args.next().context("--mirage-interval needs value")?.parse()?
            }
            "--deep-qa" => deep_qa = true,
            "--deep-vlm-url" => {
                deep_qa = true;
                deep_vlm_url = Some(args.next().context("--deep-vlm-url needs value")?);
            }
            "--deep-vlm-model" => deep_vlm_model = args.next().context("--deep-vlm-model needs value")?,
            "--threads" => threads = args.next().context("--threads needs value")?.parse()?,
            "--help" | "-h" => {
                println!(
                    "Usage: mirage_qa --video <MP4> [--out-dir <DIR>] [--mirage-interval 2.0] [--width 640 --height 360] [--deep-qa] [--deep-vlm-url http://127.0.0.1:8080]"
                );
                std::process::exit(0);
            }
            other => bail!("Unknown argument: {other}"),
        }
    }

    let video = video.context("Missing --video <path>")?;
    let slug = video
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("video");
    let out_dir = out_dir.unwrap_or_else(|| {
        let vph_root = env::var("VPH_ROOT").map(PathBuf::from).unwrap_or_else(|_| PathBuf::from("."));
        vph_root.join("work").join("reports").join(format!("rust_mirage_{slug}"))
    });
    Ok(Config {
        video,
        out_dir,
        dll,
        weights,
        width,
        height,
        mirage_interval_sec: mirage_interval_sec.max(0.25),
        deep_qa,
        deep_vlm_url,
        deep_vlm_model,
        threads,
    })
}

fn main() -> Result<()> {
    let cfg = parse_args()?;
    if !cfg.video.is_file() {
        bail!("Video not found: {}", cfg.video.display());
    }
    fs::create_dir_all(&cfg.out_dir)?;

    let t_total = Instant::now();
    let (src_w, src_h, fps, duration_sec) = probe_video(&cfg.video)?;
    let (dll_path, weights_path) = resolve_cactus_paths(&cfg)?;
    let engine = CactusEngine::load(&dll_path, &weights_path, cfg.threads)?;

    let sample_step = ((fps * cfg.mirage_interval_sec).round() as usize).max(1);
    let scale_arg = format!("scale={}:{}", cfg.width, cfg.height);
    let mut child = Command::new("ffmpeg")
        .args(["-v", "error", "-i"])
        .arg(&cfg.video)
        .args(["-vf", &scale_arg, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .context("Failed to spawn ffmpeg rawvideo decoder")?;

    let mut stdout = child.stdout.take().context("Missing ffmpeg stdout")?;
    let frame_bytes = (cfg.width as usize) * (cfg.height as usize) * 3;
    let mut cur = vec![0u8; frame_bytes];
    let mut prev: Option<Vec<u8>> = None;

    let mut frame_idx = 0usize;
    let mut maes: Vec<(usize, f64, f64)> = Vec::new();
    let mut black_times: Vec<f64> = Vec::new();
    let mut freeze_spans: Vec<Value> = Vec::new();
    let mut freeze_start: Option<usize> = None;

    let mut mirage_samples: Vec<Value> = Vec::new();
    let mut prev_area: Option<f64> = None;
    let mut anomaly_times: Vec<f64> = Vec::new();

    loop {
        match stdout.read_exact(&mut cur) {
            Ok(()) => {}
            Err(e) if e.kind() == std::io::ErrorKind::UnexpectedEof => break,
            Err(e) => return Err(e.into()),
        }

        let t_sec = frame_idx as f64 / fps;
        let (luma, mae_opt) = frame_luma_and_mae(&cur, prev.as_deref());
        if luma < BLACK_LUMA_THRESH {
            black_times.push((t_sec * 1000.0).round() / 1000.0);
        }
        if let Some(mae) = mae_opt {
            maes.push((frame_idx, t_sec, mae));
            if mae < FREEZE_MAE_THRESH {
                if freeze_start.is_none() {
                    freeze_start = Some(frame_idx - 1);
                }
            } else if let Some(s) = freeze_start.take() {
                let dur = (frame_idx - s) as f64 / fps;
                if dur >= MIN_FREEZE_SEC {
                    freeze_spans.push(json!({
                        "start_sec": (s as f64 / fps * 1000.0).round() / 1000.0,
                        "end_sec": (t_sec * 1000.0).round() / 1000.0,
                        "duration_sec": (dur * 1000.0).round() / 1000.0,
                    }));
                }
            }
        }

        if frame_idx % sample_step == 0 {
            let t_m = Instant::now();
            let desc = engine.describe_rgb(&cur, cfg.width, cfg.height)?;
            let lat_ms = t_m.elapsed().as_millis() as u64;
            let (max_area, obj_names) = max_object_area_ratio(&desc);
            let bbox_jump = prev_area.map_or(false, |pa| pa > 0.01 && (max_area / pa > 1.8 || pa / max_area.max(1e-4) > 1.8));
            if bbox_jump || max_area > 0.45 {
                anomaly_times.push(t_sec);
            }
            prev_area = Some(max_area);

            let reasoning = desc["reasoning"].as_str().unwrap_or("");
            eprintln!(
                "[MIRAGE RUST] f={:04} t={:5.2}s lat={}ms mae={:.2} area={:.3} objs={:?}",
                frame_idx,
                t_sec,
                lat_ms,
                mae_opt.unwrap_or(0.0),
                max_area,
                obj_names
            );
            mirage_samples.push(json!({
                "frame": frame_idx,
                "t_sec": (t_sec * 1000.0).round() / 1000.0,
                "latency_ms": lat_ms,
                "motion_mae": mae_opt.map(|m| (m * 1000.0).round() / 1000.0),
                "mean_luma": (luma * 100.0).round() / 100.0,
                "max_bbox_area_ratio": (max_area * 10000.0).round() / 10000.0,
                "bbox_jump_flag": bbox_jump,
                "scene": desc["scene"],
                "objects": obj_names,
                "reasoning": reasoning,
            }));
        }

        match &mut prev {
            Some(buf) => buf.copy_from_slice(&cur),
            None => prev = Some(cur.clone()),
        }
        frame_idx += 1;
    }

    if let Some(s) = freeze_start {
        let dur = (frame_idx - s) as f64 / fps;
        if dur >= MIN_FREEZE_SEC {
            freeze_spans.push(json!({
                "start_sec": (s as f64 / fps * 1000.0).round() / 1000.0,
                "end_sec": (frame_idx as f64 / fps * 1000.0).round() / 1000.0,
                "duration_sec": (dur * 1000.0).round() / 1000.0,
            }));
        }
    }

    let status = child.wait()?;
    if !status.success() {
        bail!("ffmpeg exited with {status}");
    }

    let mean_mae = if maes.is_empty() {
        0.0
    } else {
        maes.iter().map(|m| m.2).sum::<f64>() / maes.len() as f64
    };
    let mut spikes: Vec<(usize, f64, f64)> = maes
        .iter()
        .copied()
        .filter(|m| m.2 > (mean_mae * SPIKE_MAE_FACTOR).max(3.5))
        .collect();
    spikes.sort_by(|a, b| b.2.total_cmp(&a.2));
    spikes.truncate(5);

    // Pick up to 9 representative timestamps for the contact sheet (start, anomalies, motion spikes, end).
    let mut sheet_ts = vec![0.25];
    for (_, t, _) in &spikes {
        sheet_ts.push(*t);
    }
    for t in &anomaly_times {
        sheet_ts.push(*t);
    }
    for frac in [0.05, 0.25, 0.50, 0.75, 0.92] {
        if duration_sec > 0.2 {
            sheet_ts.push((duration_sec * frac).min((duration_sec - 0.05).max(0.0)));
        }
    }
    if duration_sec > 1.0 {
        sheet_ts.push((duration_sec - 0.5).max(0.5));
    }
    sheet_ts.sort_by(f64::total_cmp);
    let min_gap = (duration_sec / 8.0).clamp(0.15, 1.5);
    let mut dedup_ts: Vec<f64> = Vec::new();
    for t in sheet_ts {
        if dedup_ts.last().map_or(true, |prev_t| (t - prev_t).abs() >= min_gap) {
            dedup_ts.push((t * 100.0).round() / 100.0);
        }
        if dedup_ts.len() == 9 {
            break;
        }
    }

    let contact_sheet = cfg.out_dir.join("contact_sheet.jpg");
    export_contact_sheet(&cfg.video, &dedup_ts, fps, &contact_sheet)?;

    let timeline_path = cfg.out_dir.join("mirage_rust_timeline.json");
    let mut report = json!({
        "engine": "rust_mirage_qa (pure Rust -> libcactus.dll direct FFI, zero Python)",
        "video": cfg.video.display().to_string(),
        "source_resolution": format!("{src_w}x{src_h}"),
        "scan_resolution": format!("{}x{}", cfg.width, cfg.height),
        "fps": fps,
        "duration_sec": duration_sec,
        "frames_scanned": frame_idx,
        "mirage_frames_analyzed": mirage_samples.len(),
        "dll_path": dll_path.display().to_string(),
        "weights_path": weights_path.display().to_string(),
        "elapsed_sec": (t_total.elapsed().as_secs_f64() * 100.0).round() / 100.0,
        "motion_summary": {
            "mean_mae": (mean_mae * 1000.0).round() / 1000.0,
            "black_frame_count": black_times.len(),
            "black_times_sec": black_times,
            "freeze_spans": freeze_spans,
            "top_motion_spikes": spikes.iter().map(|(f, t, m)| json!({"frame": f, "t_sec": (t*100.0).round()/100.0, "mae": (m*100.0).round()/100.0})).collect::<Vec<_>>(),
        },
        "contact_sheet": contact_sheet.display().to_string(),
        "contact_sheet_timestamps": dedup_ts,
        "mirage_timeline": mirage_samples,
    });

    fs::write(&timeline_path, serde_json::to_string_pretty(&report)?)?;

    if cfg.deep_qa {
        let deep = run_deep_qa(&cfg, &timeline_path, &contact_sheet)?;
        report["deep_vision_layer"] = deep;
        fs::write(&timeline_path, serde_json::to_string_pretty(&report)?)?;
    }

    println!("REPORT_JSON={}", timeline_path.display());
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_luma_mae_and_bbox_area() {
        let black = vec![0u8; 12];
        let bright = vec![200u8; 12];
        let (l0, m0) = frame_luma_and_mae(&black, None);
        assert_eq!(l0, 0.0);
        assert!(m0.is_none());

        let (l1, m1) = frame_luma_and_mae(&bright, Some(&black));
        assert!(l1 > 190.0);
        assert_eq!(m1, Some(200.0));

        let sample = json!({
            "objects": [
                {"name": "dancer", "bbox": [100, 100, 600, 600]}
            ]
        });
        let (area, names) = max_object_area_ratio(&sample);
        assert!((area - 0.25).abs() < 1e-6);
        assert_eq!(names, vec!["dancer".to_string()]);
    }

    #[test]
    fn test_contact_sheet_filter_multi_frame_exact_indices() {
        let (filter, frames, cols, rows) =
            build_contact_sheet_filter(&[0.0, 1.0, 2.0, 3.0], 24.0).expect("multi-frame filter");
        assert_eq!(frames, vec![0, 24, 48, 72]);
        assert_eq!((cols, rows), (3, 2));
        assert_eq!(
            filter,
            "select='eq(n,0)+eq(n,24)+eq(n,48)+eq(n,72)',scale=640:360,tile=3x2"
        );
    }
}
