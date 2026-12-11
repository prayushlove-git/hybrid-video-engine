use anyhow::{anyhow, bail, Context, Result};
use base64::Engine as _;
use clap::{Parser, ValueEnum};
use futures_util::{SinkExt, StreamExt};
use serde::Serialize;
use serde_json::{json, Value};
use std::collections::HashMap;
use std::io::Cursor;
use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tokio::io::{AsyncBufReadExt, AsyncReadExt, AsyncWriteExt, BufReader};
use tokio::net::{TcpListener, TcpStream};
use tokio::process::{Child, Command};
use tokio::sync::{mpsc, oneshot};
use tokio_tungstenite::connect_async_with_config;
use tokio_tungstenite::tungstenite::protocol::WebSocketConfig;
use tokio_tungstenite::tungstenite::Message;

#[derive(Copy, Clone, Debug, Eq, PartialEq, ValueEnum, Serialize)]
#[serde(rename_all = "snake_case")]
enum AuditProfile {
    Generic,
    Stair3Cosmos,
    Stair3Neutrino,
}

#[derive(Copy, Clone, Debug, Eq, PartialEq, ValueEnum, Serialize)]
#[serde(rename_all = "snake_case")]
enum PipeFormat {
    Png,
    Jpeg,
}

#[derive(Copy, Clone, Debug, Eq, PartialEq, ValueEnum, Serialize)]
#[serde(rename_all = "kebab-case")]
enum GlBackend {
    Auto,
    AngleD3d11,
    SwiftshaderCpu,
    WarpCpu,
}

#[derive(Parser, Debug)]
#[command(name = "vph-pipe", version = env!("CARGO_PKG_VERSION"), about = "Pure-Rust Headless Chrome ANGLE -> FFmpeg NVENC Frame-Timeline Pipe")]
struct Cli {
    /// Path to entry HTML file to render
    #[arg(long)]
    html: PathBuf,

    /// Static HTTP root directory (defaults to parent directory of --html)
    #[arg(long)]
    root: Option<PathBuf>,

    /// Duration in seconds (ignored for count if --stills is set, still passed to seek env)
    #[arg(long, default_value_t = 10.0)]
    dur: f64,

    /// Target frames per second
    #[arg(long, default_value_t = 24)]
    fps: u32,

    /// Viewport & output width (must be even for yuv420p)
    #[arg(long, default_value_t = 1920)]
    width: u32,

    /// Viewport & output height (must be even for yuv420p)
    #[arg(long, default_value_t = 1080)]
    height: u32,

    /// Comma-separated frame indices to capture as PNGs (stills QA mode)
    #[arg(long)]
    stills: Option<String>,

    /// Output directory for --stills mode
    #[arg(long)]
    out_dir: Option<PathBuf>,

    /// Output MP4 path for zero-disk-PNG piped render mode
    #[arg(long)]
    out: Option<PathBuf>,

    /// Optional audio track to mux in piped render mode
    #[arg(long)]
    audio: Option<PathBuf>,

    /// Optional JSON file path to write structured audit report
    #[arg(long)]
    audit_out: Option<PathBuf>,

    /// Audit strictness profile
    #[arg(long, value_enum, default_value_t = AuditProfile::Generic)]
    audit_profile: AuditProfile,

    /// In piped MP4 mode, also run DOM/WebGL/PNG audit every N frames (0 = frame 0 only)
    #[arg(long, default_value_t = 0)]
    audit_every: u32,

    /// JSON object injected as window.__VPH_PARAMS and CSS --vph-* custom properties
    #[arg(long, default_value = "{}")]
    params_json: String,

    /// NVENC constant quality value (lower = higher quality)
    #[arg(long, default_value_t = 16)]
    cq: u32,

    /// Use CPU libx264 instead of h264_nvenc (for non-GPU CI tests)
    #[arg(long, default_value_t = false)]
    cpu_fallback: bool,

    /// Explicit Chrome/Edge executable path override
    #[arg(long)]
    chrome: Option<PathBuf>,

    /// Per-frame CDP / pipe timeout in seconds
    #[arg(long, default_value_t = 30)]
    timeout_sec: u64,

    /// Frame transfer format for piped MP4 renders (jpeg gives ~13x faster CDP transfer; stills always stay PNG)
    #[arg(long, value_enum, default_value_t = PipeFormat::Png)]
    pipe_format: PipeFormat,

    /// JPEG quality (1-100) when --pipe-format jpeg is selected
    #[arg(long, default_value_t = 95)]
    jpeg_quality: u8,

    /// Chromium GL/ANGLE backend selection
    #[arg(long, value_enum, default_value_t = GlBackend::Auto)]
    gl_backend: GlBackend,

    /// Explicitly permit SwiftShader software WebGL fallback in headless Chrome
    #[arg(long, default_value_t = false)]
    enable_unsafe_swiftshader: bool,

    /// Optional inclusive starting frame index for chunked slice rendering
    #[arg(long)]
    start_frame: Option<u32>,

    /// Optional number of frames to render starting at --start-frame
    #[arg(long)]
    frame_count: Option<u32>,
}

#[derive(Debug, Clone, Serialize)]
struct PngStats {
    width: u32,
    height: u32,
    mean_luma: f64,
    std_luma: f64,
    dark_sky_pct: f64,
}

#[derive(Debug, Clone, Serialize)]
struct FrameAudit {
    frame: u32,
    time_sec: f64,
    ok: bool,
    issues: Vec<String>,
    png: PngStats,
    dom: Value,
    gl: Value,
    adapter: String,
}

#[derive(Debug, Serialize)]
struct RunReport {
    status: String,
    mode: String,
    audit_profile: AuditProfile,
    adapter: String,
    frames_rendered: usize,
    fps: u32,
    width: u32,
    height: u32,
    elapsed_sec: f64,
    output: String,
    page_errors: Vec<String>,
    audits: Vec<FrameAudit>,
}

struct CdpClient {
    next_id: AtomicU64,
    cmd_tx: mpsc::UnboundedSender<String>,
    pending: Arc<Mutex<HashMap<u64, oneshot::Sender<Result<Value>>>>>,
    page_errors: Arc<Mutex<Vec<String>>>,
    timeout: Duration,
}

impl CdpClient {
    async fn connect(ws_url: &str, timeout: Duration) -> Result<Self> {
        let mut cfg = WebSocketConfig::default();
        cfg.max_message_size = Some(64 * 1024 * 1024);
        cfg.max_frame_size = Some(64 * 1024 * 1024);

        let (ws_stream, _) = connect_async_with_config(ws_url, Some(cfg), false)
            .await
            .with_context(|| format!("Failed to connect CDP WebSocket at {ws_url}"))?;
        let (mut ws_sink, mut ws_source) = ws_stream.split();

        let (cmd_tx, mut cmd_rx) = mpsc::unbounded_channel::<String>();
        let pending: Arc<Mutex<HashMap<u64, oneshot::Sender<Result<Value>>>>> =
            Arc::new(Mutex::new(HashMap::new()));
        let page_errors: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));

        tokio::spawn(async move {
            while let Some(msg) = cmd_rx.recv().await {
                if ws_sink.send(Message::Text(msg)).await.is_err() {
                    break;
                }
            }
            let _ = ws_sink.close().await;
        });

        let pending_bg = Arc::clone(&pending);
        let errors_bg = Arc::clone(&page_errors);
        tokio::spawn(async move {
            while let Some(frame) = ws_source.next().await {
                let text = match frame {
                    Ok(Message::Text(t)) => t,
                    Ok(Message::Close(_)) => break,
                    Ok(_) => continue,
                    Err(_) => break,
                };
                let parsed: Value = match serde_json::from_str(&text) {
                    Ok(v) => v,
                    Err(_) => continue,
                };
                if let Some(id) = parsed.get("id").and_then(|v| v.as_u64()) {
                    let tx = pending_bg.lock().unwrap().remove(&id);
                    if let Some(tx) = tx {
                        if let Some(err) = parsed.get("error") {
                            let _ = tx.send(Err(anyhow!("CDP error: {err}")));
                        } else {
                            let _ = tx.send(Ok(parsed.get("result").cloned().unwrap_or(Value::Null)));
                        }
                    }
                } else if let Some(method) = parsed.get("method").and_then(|v| v.as_str()) {
                    if method == "Runtime.consoleAPICalled"
                        && parsed.pointer("/params/type").and_then(|v| v.as_str()) == Some("error")
                    {
                        let msg = parsed
                            .pointer("/params/args")
                            .and_then(|v| v.as_array())
                            .map(|arr| {
                                arr.iter()
                                    .map(|a| {
                                        a.get("value")
                                            .and_then(|x| x.as_str().map(str::to_owned).or_else(|| Some(x.to_string())))
                                            .or_else(|| a.get("description").and_then(|x| x.as_str()).map(str::to_owned))
                                            .unwrap_or_default()
                                    })
                                    .collect::<Vec<_>>()
                                    .join(" ")
                            })
                            .unwrap_or_else(|| "console.error".to_string());
                        errors_bg.lock().unwrap().push(format!("console.error: {msg}"));
                    } else if method == "Runtime.exceptionThrown" {
                        let ex = parsed
                            .pointer("/params/exceptionDetails/exception/description")
                            .or_else(|| parsed.pointer("/params/exceptionDetails/text"))
                            .and_then(|v| v.as_str())
                            .unwrap_or("Uncaught page exception")
                            .to_string();
                        errors_bg.lock().unwrap().push(format!("exception: {ex}"));
                    }
                }
            }
            let mut map = pending_bg.lock().unwrap();
            for (_, tx) in map.drain() {
                let _ = tx.send(Err(anyhow!("CDP WebSocket closed unexpectedly")));
            }
        });

        Ok(Self {
            next_id: AtomicU64::new(1),
            cmd_tx,
            pending,
            page_errors,
            timeout,
        })
    }

    async fn send(&self, method: &str, params: Value, session_id: Option<&str>) -> Result<Value> {
        let id = self.next_id.fetch_add(1, Ordering::Relaxed);
        let (tx, rx) = oneshot::channel();
        self.pending.lock().unwrap().insert(id, tx);

        let mut payload = json!({ "id": id, "method": method, "params": params });
        if let Some(sid) = session_id {
            payload["sessionId"] = json!(sid);
        }
        self.cmd_tx
            .send(payload.to_string())
            .map_err(|_| anyhow!("CDP writer task closed before sending {method}"))?;

        match tokio::time::timeout(self.timeout, rx).await {
            Ok(Ok(res)) => res,
            Ok(Err(_)) => Err(anyhow!("CDP response channel dropped for {method}")),
            Err(_) => {
                self.pending.lock().unwrap().remove(&id);
                Err(anyhow!("CDP call timed out after {:?}: {method}", self.timeout))
            }
        }
    }

    fn errors_snapshot(&self) -> Vec<String> {
        self.page_errors.lock().unwrap().clone()
    }
}

fn find_chrome(explicit: Option<&Path>) -> Result<PathBuf> {
    if let Some(p) = explicit {
        if p.is_file() {
            return Ok(p.to_path_buf());
        }
        bail!("Specified --chrome not found: {}", p.display());
    }
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(env_p) = std::env::var("CHROME_PATH") {
        if !env_p.trim().is_empty() {
            candidates.push(PathBuf::from(env_p));
        }
    }
    candidates.extend([
        PathBuf::from(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        PathBuf::from(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        PathBuf::from(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        PathBuf::from(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        PathBuf::from("/usr/bin/google-chrome"),
        PathBuf::from("/usr/bin/chromium"),
    ]);
    for c in candidates {
        if c.is_file() {
            return Ok(c);
        }
    }
    bail!("Chrome/Edge executable not found; pass --chrome or set CHROME_PATH")
}

fn percent_decode(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let Ok(hex_str) = std::str::from_utf8(&bytes[i + 1..i + 3]) {
                if let Ok(val) = u8::from_str_radix(hex_str, 16) {
                    out.push(val);
                    i += 3;
                    continue;
                }
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

fn resolve_safe_path(root_canon: &Path, req_path: &str) -> Option<PathBuf> {
    let path_only = req_path.split('?').next().unwrap_or(req_path);
    let decoded = percent_decode(path_only);
    let trimmed = decoded.trim_start_matches('/');
    let rel = if trimmed.is_empty() { "index.html" } else { trimmed };
    let candidate = root_canon.join(rel);
    let canon = std::fs::canonicalize(candidate).ok()?;
    if canon.starts_with(root_canon) && canon.is_file() {
        Some(canon)
    } else {
        None
    }
}

fn mime_for(path: &Path) -> &'static str {
    match path.extension().and_then(|e| e.to_str()).unwrap_or("").to_ascii_lowercase().as_str() {
        "html" | "htm" => "text/html; charset=utf-8",
        "js" | "mjs" => "application/javascript; charset=utf-8",
        "css" => "text/css; charset=utf-8",
        "json" => "application/json; charset=utf-8",
        "png" => "image/png",
        "jpg" | "jpeg" => "image/jpeg",
        "webp" => "image/webp",
        "svg" => "image/svg+xml",
        "wasm" => "application/wasm",
        "woff" => "font/woff",
        "woff2" => "font/woff2",
        "ttf" => "font/ttf",
        "glb" => "model/gltf-binary",
        "wav" => "audio/wav",
        "mp3" => "audio/mpeg",
        _ => "application/octet-stream",
    }
}

async fn handle_http_conn(mut stream: TcpStream, root_canon: Arc<PathBuf>) {
    let mut buf = vec![0u8; 16384];
    let n = match stream.read(&mut buf).await {
        Ok(n) if n > 0 => n,
        _ => return,
    };
    let req_str = String::from_utf8_lossy(&buf[..n]);
    let first_line = req_str.lines().next().unwrap_or("");
    let mut parts = first_line.split_whitespace();
    let method = parts.next().unwrap_or("");
    let raw_target = parts.next().unwrap_or("/");
    if method != "GET" && method != "HEAD" {
        let _ = stream.write_all(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").await;
        return;
    }
    let Some(file_path) = resolve_safe_path(&root_canon, raw_target) else {
        let _ = stream.write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").await;
        return;
    };
    let Ok(body) = tokio::fs::read(&file_path).await else {
        let _ = stream.write_all(b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").await;
        return;
    };
    let header = format!(
        "HTTP/1.1 200 OK\r\nContent-Type: {}\r\nContent-Length: {}\r\nCache-Control: no-store\r\nAccess-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n",
        mime_for(&file_path),
        body.len()
    );
    let _ = stream.write_all(header.as_bytes()).await;
    if method == "GET" {
        let _ = stream.write_all(&body).await;
    }
}

async fn start_static_server(root_canon: PathBuf) -> Result<(u16, tokio::task::JoinHandle<()>)> {
    let listener = TcpListener::bind("127.0.0.1:0").await?;
    let port = listener.local_addr()?.port();
    let root_arc = Arc::new(root_canon);
    let handle = tokio::spawn(async move {
        loop {
            match listener.accept().await {
                Ok((stream, _)) => {
                    let r = Arc::clone(&root_arc);
                    tokio::spawn(async move { handle_http_conn(stream, r).await });
                }
                Err(_) => break,
            }
        }
    });
    Ok((port, handle))
}

fn analyze_png_bytes(png_bytes: &[u8]) -> Result<PngStats> {
    let decoder = png::Decoder::new(Cursor::new(png_bytes));
    let mut reader = decoder.read_info().context("Invalid PNG header from CDP screenshot")?;
    let mut buf = vec![0u8; reader.output_buffer_size()];
    let info = reader.next_frame(&mut buf).context("Failed to decode PNG frame")?;
    let pixels = &buf[..info.buffer_size()];
    let (w, h) = (info.width, info.height);
    let total_px = (w as u64) * (h as u64);
    if total_px == 0 {
        bail!("Zero-pixel PNG screenshot");
    }

    let step = match info.color_type {
        png::ColorType::Rgba => 4usize,
        png::ColorType::Rgb => 3usize,
        png::ColorType::GrayscaleAlpha => 2usize,
        png::ColorType::Grayscale => 1usize,
        other => bail!("Unsupported PNG color type: {other:?}"),
    };
    let stride_px = ((w * h) / 14_400).max(1) as usize;
    let mut sum = 0.0_f64;
    let mut sum_sq = 0.0_f64;
    let mut dark_sky = 0_u64;
    let mut sampled = 0_u64;

    let n_px = (w * h) as usize;
    let mut idx = 0usize;
    while idx < n_px {
        let off = idx * step;
        if off + step > pixels.len() {
            break;
        }
        let (r, g, b) = match step {
            4 | 3 => (pixels[off] as f64, pixels[off + 1] as f64, pixels[off + 2] as f64),
            _ => {
                let v = pixels[off] as f64;
                (v, v, v)
            }
        };
        let luma = 0.299 * r + 0.587 * g + 0.114 * b;
        sum += luma;
        sum_sq += luma * luma;
        if r.max(g).max(b) < 22.0 {
            dark_sky += 1;
        }
        sampled += 1;
        idx += stride_px;
    }
    let denom = sampled.max(1) as f64;
    let mean = sum / denom;
    let var = (sum_sq / denom - mean * mean).max(0.0);
    Ok(PngStats {
        width: w,
        height: h,
        mean_luma: (mean * 100.0).round() / 100.0,
        std_luma: (var.sqrt() * 100.0).round() / 100.0,
        dark_sky_pct: ((dark_sky as f64 / denom) * 1000.0).round() / 10.0,
    })
}

fn build_bootstrap_script(params_json: &str) -> String {
    format!(
        r#"(() => {{
  window.__VPH_PARAMS = {params_json};
  window.__VPH_TIME_MS = 0;
  window.__VPH_HAS_HF_SEEK = false;
  const _origAddListener = window.addEventListener.bind(window);
  window.addEventListener = function(type, listener, opts) {{
    if (type === 'hf-seek') window.__VPH_HAS_HF_SEEK = true;
    return _origAddListener(type, listener, opts);
  }};
  const _applyCssVars = () => {{
    if (!document.documentElement || !window.__VPH_PARAMS) return;
    for (const [k, v] of Object.entries(window.__VPH_PARAMS)) {{
      if (typeof v === 'number' || typeof v === 'string' || typeof v === 'boolean') {{
        document.documentElement.style.setProperty('--vph-' + k, String(v));
      }}
    }}
  }};
  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', _applyCssVars, {{ once: true }});
  }} else {{
    _applyCssVars();
  }}
  window.__VPH_DETECT = () => {{
    if (window.FILM && typeof window.FILM.seek === 'function') return 'anidoodle_film';
    if (typeof Main !== 'undefined' && typeof Main.frameAt === 'function') return 'stair3';
    if (window.__hf && typeof window.__hf.seek === 'function') return 'hyperframes';
    if (window.__VPH_HAS_HF_SEEK) return 'hf_seek_event';
    if (window.__timelines && (Array.isArray(window.__timelines) ? window.__timelines.length > 0 : Object.keys(window.__timelines).length > 0)) return 'gsap_timelines';
    if (typeof window.renderAt === 'function') return 'renderAt';
    if (typeof window.render === 'function') return 'render';
    if (typeof window.renderFrame === 'function') return 'renderFrame';
    if (typeof window.drawFrame === 'function') return 'drawFrame';
    if (window.gsap && window.gsap.globalTimeline) return 'gsap_global';
    return 'none';
  }};
  const _showDataUrl = async (ret) => {{
    if (typeof ret !== 'string' || !ret.startsWith('data:image/')) return;
    let img = document.getElementById('__vph_render_img');
    if (!img) {{
      img = document.createElement('img');
      img.id = '__vph_render_img';
      img.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;object-fit:contain;pointer-events:none;z-index:1';
      document.body.appendChild(img);
    }}
    if (img.src !== ret) {{
      img.src = ret;
      if (typeof img.decode === 'function') {{
        await img.decode();
      }} else {{
        await new Promise((res, rej) => {{ img.onload = res; img.onerror = () => rej(new Error('dataURL load failed')); }});
      }}
    }}
  }};
    window.__VPH_SEEK = async (frame, fps, dur, w, h) => {{
      window.__VPH_READY = false;
      const t = frame / fps;
      window.__VPH_TIME_MS = t * 1000.0;
      const adapter = window.__VPH_DETECT();
      const env = {{ frame, fps, time: t, duration: dur, width: w, height: h, params: window.__VPH_PARAMS || {{}} }};
      if (adapter === 'anidoodle_film') {{
        if (window.FILM.ready) await window.FILM.ready;
        if (!window.__VPH_FILM_MOUNTED && typeof window.FILM.mount === 'function') {{
          window.FILM.mount(1);
          window.__VPH_FILM_MOUNTED = true;
        }}
        await window.FILM.seek(frame);
      }} else if (adapter === 'stair3') {{
        if (!window.__VPH_SIZED && typeof Main.size === 'function') {{ Main.size(); window.__VPH_SIZED = true; }}
        await Main.frameAt(t);
      }} else if (adapter === 'hyperframes') {{
        await window.__hf.seek(t);
      }} else if (adapter === 'hf_seek_event') {{
        const waits = [];
        window.dispatchEvent(new CustomEvent('hf-seek', {{
          detail: {{ time: t, frame, fps, waitUntil: p => waits.push(Promise.resolve(p)) }}
        }}));
        if (waits.length) await Promise.all(waits);
      }} else if (adapter === 'gsap_timelines') {{
        const list = Array.isArray(window.__timelines) ? window.__timelines : Object.values(window.__timelines);
        for (const tl of list) {{
          if (tl && typeof tl.pause === 'function') tl.pause();
          if (tl && typeof tl.time === 'function') tl.time(t);
        }}
      }} else if (adapter === 'renderAt') {{
        await _showDataUrl(await window.renderAt(t, env));
      }} else if (adapter === 'render') {{
        await _showDataUrl(await window.render(t, env));
      }} else if (adapter === 'renderFrame') {{
        await _showDataUrl(await window.renderFrame(frame, env));
      }} else if (adapter === 'drawFrame') {{
        await _showDataUrl(await window.drawFrame(frame, env));
      }} else if (adapter === 'gsap_global') {{
        window.gsap.globalTimeline.pause().time(t);
      }} else {{
        throw new Error('No supported timeline seek contract found');
      }}
      window.__VPH_READY = true;
      return adapter;
    }};
    window.__VPH_SEEK_FRAME = (frame, fps = 24, dur = 10, w = 1920, h = 1080) =>
      window.__VPH_SEEK(frame, fps, dur, w, h);
}})();"#
    )
}

fn build_audit_js(profile: AuditProfile, sec: f64, w: u32, h: u32) -> String {
    let profile_str = match profile {
        AuditProfile::Generic => "generic",
        AuditProfile::Stair3Cosmos => "stair3_cosmos",
        AuditProfile::Stair3Neutrino => "stair3_neutrino",
    };
    format!(
        r#"(() => {{
  const profile = "{profile_str}";
  const domIssues = [];
  const glIssues = [];
  const tele = document.getElementById('tele');
  const caps = document.getElementById('caps');
  let teleBottom = null;
  if (tele) {{
    const ts = getComputedStyle(tele);
    if (ts.display !== 'none' && ts.visibility !== 'hidden' && parseFloat(ts.opacity) > 0.01) {{
      const tr = tele.getBoundingClientRect();
      teleBottom = Math.round(tr.bottom * 100) / 100;
      if (tr.bottom > 185) domIssues.push('#tele bottom ' + teleBottom + ' > 185');
    }}
  }} else if (profile !== 'generic') {{
    domIssues.push('missing #tele');
  }}
  let capsTop = null;
  let capsLen = 0;
  if (caps) {{
    const txt = (caps.textContent || '').trim();
    capsLen = txt.length;
    const cs = getComputedStyle(caps);
    if (capsLen > 0 && cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity) > 0.01) {{
      const cr = caps.getBoundingClientRect();
      capsTop = Math.round(cr.top * 100) / 100;
      if (cr.top < 880) domIssues.push('#caps top ' + capsTop + ' < 880');
    }}
  }}
  const isVis = el => {{
    for (let c = el; c && c.nodeType === 1; c = c.parentElement) {{
      const st = getComputedStyle(c);
      if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) <= 0.01) return false;
    }}
    return true;
  }};
  const nonCap = [];
  const tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = tw.nextNode())) {{
    const txt = (n.nodeValue || '').trim();
    if (!txt) continue;
    const p = n.parentElement;
    if (!p || p.closest('script,style,noscript,template,#caps') || !isVis(p)) continue;
    const rg = document.createRange();
    rg.selectNodeContents(n);
    const rc = rg.getBoundingClientRect();
    if (rc.width > 0 && rc.height > 0) nonCap.push(txt);
  }}
  if (profile !== 'generic' && nonCap.length > 4) {{
    domIssues.push('non-caption text nodes ' + nonCap.length + ' > 4');
  }}
  let glErr = 0;
  let badPrograms = 0;
  if (typeof Main !== 'undefined' && Main.R && Main.R.getContext) {{
    const gl = Main.R.getContext();
    glErr = gl ? gl.getError() : -1;
    if (glErr !== 0) glIssues.push('WebGL gl.getError()=' + glErr);
    const progs = (Main.R.info && Array.isArray(Main.R.info.programs)) ? Main.R.info.programs : [];
    for (const pr of progs) {{
      if (pr && pr.diagnostics && pr.diagnostics.runnable === false) badPrograms++;
    }}
    if (badPrograms > 0) glIssues.push('WebGL shader compile/link errors=' + badPrograms);
  }}
  if (profile === 'stair3_neutrino' && typeof Main !== 'undefined' && Main.ctx && Main.ctx.scene && Main.ctx.cam && typeof THREE !== 'undefined') {{
    const scene = Main.ctx.scene, cam = Main.ctx.cam;
    const sec = {sec};
    const H = {h};
    const isTreeVis = o => {{ for (let c = o; c; c = c.parent) if (!c.visible) return false; return true; }};
    const projY = obj => {{
      obj.updateWorldMatrix(true, true);
      let minY = Infinity, maxY = -Infinity, found = false;
      const v = new THREE.Vector3();
      obj.traverse(m => {{
        if (!m.visible || !m.geometry || !m.geometry.attributes || !m.geometry.attributes.position) return;
        const pos = m.geometry.attributes.position;
        for (let i = 0; i < pos.count; i++) {{
          v.fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld).project(cam);
          const py = (1 - v.y) * 0.5 * H;
          if (py < minY) minY = py;
          if (py > maxY) maxY = py;
          found = true;
        }}
      }});
      return found ? {{ minY: Math.round(minY), maxY: Math.round(maxY) }} : null;
    }};
    scene.updateMatrixWorld(true);
    if (sec >= 29.0 && sec <= 50.0) {{
      scene.traverse(o => {{
        if ((o.name === 'heroCubeEdges' || o.name === 'heroPmnsScope') && isTreeVis(o)) {{
          const py = projY(o);
          if (py && (py.minY < 165 || py.maxY > 885)) glIssues.push(o.name + ' out of safezone [165,885]: [' + py.minY + ',' + py.maxY + ']');
        }}
      }});
    }}
  }}
  const infoErrs = (window.__INFO && Array.isArray(window.__INFO.errors)) ? window.__INFO.errors : [];
  if (infoErrs.length > 0) glIssues.push('__INFO.errors: ' + JSON.stringify(infoErrs));
  return {{
    dom: {{ ok: domIssues.length === 0, issues: domIssues, teleBottom, capsTop, capsLen, nonCaptionTextCount: nonCap.length }},
    gl: {{ ok: glIssues.length === 0, issues: glIssues, glErr, badPrograms, viewport: [{w}, {h}] }}
  }};
}})()"#
    )
}

async fn kill_chrome_tree(cdp: Option<&CdpClient>, chrome: &mut Child) {
    if let Some(client) = cdp {
        let _ = tokio::time::timeout(Duration::from_millis(1200), client.send("Browser.close", json!({}), None)).await;
    }
    let exited = tokio::time::timeout(Duration::from_millis(1500), chrome.wait()).await;
    if exited.is_ok() {
        return;
    }
    #[cfg(windows)]
    if let Some(pid) = chrome.id() {
        let _ = std::process::Command::new("taskkill")
            .args(["/F", "/T", "/PID", &pid.to_string()])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
    }
    let _ = chrome.kill().await;
    let _ = chrome.wait().await;
}

fn compute_target_frames(cli: &Cli, total_frames: u32) -> Result<Vec<u32>> {
    if let Some(ref raw) = cli.stills {
        if cli.start_frame.is_some() || cli.frame_count.is_some() {
            bail!("--stills cannot be combined with --start-frame or --frame-count");
        }
        let mut parsed = Vec::new();
        for tok in raw.split(',').map(str::trim).filter(|s| !s.is_empty()) {
            let f: u32 = tok.parse().with_context(|| format!("Invalid frame index '{tok}'"))?;
            if f >= total_frames {
                bail!("Frame index {f} >= total_frames {total_frames}");
            }
            parsed.push(f);
        }
        if parsed.is_empty() {
            bail!("--stills provided but no frame indices parsed");
        }
        return Ok(parsed);
    }
    if cli.out.is_none() {
        bail!("Must specify --out <video.mp4> when not running in --stills mode");
    }
    let start = cli.start_frame.unwrap_or(0);
    if start >= total_frames {
        bail!("--start-frame {start} >= total_frames {total_frames}");
    }
    let end = match cli.frame_count {
        Some(0) => bail!("--frame-count must be >= 1"),
        Some(cnt) => start.saturating_add(cnt).min(total_frames),
        None => total_frames,
    };
    Ok((start..end).collect())
}

fn build_chrome_args(cli: &Cli, profile_dir: &Path) -> Vec<String> {
    let mut args = vec![
        "--headless=new".to_string(),
        "--remote-debugging-port=0".to_string(),
        format!("--user-data-dir={}", profile_dir.display()),
    ];
    let want_swiftshader = matches!(cli.gl_backend, GlBackend::SwiftshaderCpu)
        || (matches!(cli.gl_backend, GlBackend::Auto) && (cli.enable_unsafe_swiftshader || cli.cpu_fallback || !cfg!(windows)));
    match cli.gl_backend {
        GlBackend::WarpCpu => {
            args.push("--use-gl=angle".to_string());
            args.push("--use-angle=warp".to_string());
        }
        GlBackend::SwiftshaderCpu => {
            args.push("--use-gl=angle".to_string());
            args.push("--use-angle=swiftshader".to_string());
            args.push("--enable-unsafe-swiftshader".to_string());
        }
        GlBackend::AngleD3d11 => {
            args.push("--use-angle=d3d11".to_string());
            args.push("--enable-gpu".to_string());
            args.push("--ignore-gpu-blocklist".to_string());
            if cli.enable_unsafe_swiftshader {
                args.push("--enable-unsafe-swiftshader".to_string());
            }
        }
        GlBackend::Auto => {
            if want_swiftshader {
                args.push("--use-gl=angle".to_string());
                args.push("--use-angle=swiftshader".to_string());
                args.push("--enable-unsafe-swiftshader".to_string());
            } else {
                args.push("--use-angle=d3d11".to_string());
                args.push("--enable-gpu".to_string());
                args.push("--ignore-gpu-blocklist".to_string());
            }
        }
    }
    args.extend([
        "--mute-audio".to_string(),
        "--autoplay-policy=no-user-gesture-required".to_string(),
        "--no-first-run".to_string(),
        "--hide-scrollbars".to_string(),
        "--disable-background-timer-throttling".to_string(),
        "--disable-renderer-backgrounding".to_string(),
        format!("--window-size={},{}", cli.width, cli.height),
    ]);
    args
}

fn build_ffmpeg_encode_args(cli: &Cli) -> Vec<String> {
    let gop = cli.fps.to_string();
    let mut args = vec![
        "-vf".to_string(),
        format!(
            "scale={}:{}:flags=lanczos:out_color_matrix=bt709:out_range=tv,setsar=1,format=yuv420p",
            cli.width, cli.height
        ),
        "-pix_fmt".to_string(),
        "yuv420p".to_string(),
        "-color_range".to_string(),
        "tv".to_string(),
    ];
    if cli.cpu_fallback {
        args.extend([
            "-c:v".to_string(),
            "libx264".to_string(),
            "-preset".to_string(),
            "fast".to_string(),
            "-crf".to_string(),
            "18".to_string(),
        ]);
    } else {
        args.extend([
            "-c:v".to_string(),
            "h264_nvenc".to_string(),
            "-preset".to_string(),
            "p4".to_string(),
            "-cq".to_string(),
            cli.cq.to_string(),
        ]);
    }
    // Closed fixed-GOP chunk contract for sample-accurate multi-chunk concat
    args.extend([
        "-g".to_string(),
        gop.clone(),
        "-sc_threshold".to_string(),
        "0".to_string(),
        "-bf".to_string(),
        "0".to_string(),
        "-video_track_timescale".to_string(),
        "12288".to_string(),
        "-fps_mode".to_string(),
        "cfr".to_string(),
        "-r".to_string(),
        gop,
    ]);
    args
}

#[tokio::main]
async fn main() -> Result<()> {
    let cli = Cli::parse();
    let _: Value = serde_json::from_str(&cli.params_json).context("--params-json must be valid JSON")?;
    if cli.fps == 0 || cli.dur <= 0.0 || cli.width == 0 || cli.height == 0 {
        bail!("--fps, --dur, --width, --height must be positive");
    }
    if cli.width % 2 != 0 || cli.height % 2 != 0 {
        bail!("--width and --height must be even integers for yuv420p (got {}x{})", cli.width, cli.height);
    }

    let total_frames = (cli.dur * cli.fps as f64).round().max(1.0) as u32;
    let is_stills = cli.stills.is_some();
    let target_frames: Vec<u32> = compute_target_frames(&cli, total_frames)?;

    let html_canon = std::fs::canonicalize(&cli.html)
        .with_context(|| format!("Missing HTML file: {}", cli.html.display()))?;
    let root_dir = cli.root.clone().unwrap_or_else(|| {
        html_canon.parent().map(Path::to_path_buf).unwrap_or_else(|| PathBuf::from("."))
    });
    let root_canon = std::fs::canonicalize(&root_dir)
        .with_context(|| format!("Invalid --root directory: {}", root_dir.display()))?;
    let rel_html = html_canon
        .strip_prefix(&root_canon)
        .with_context(|| {
            format!(
                "--html ({}) must live inside --root ({})",
                html_canon.display(),
                root_canon.display()
            )
        })?
        .to_string_lossy()
        .replace('\\', "/");

    if is_stills {
        let out_dir = cli.out_dir.as_ref().context("--out-dir is required in --stills mode")?;
        std::fs::create_dir_all(out_dir)?;
        for entry in std::fs::read_dir(out_dir)? {
            let p = entry?.path();
            if p.extension().and_then(|e| e.to_str()) == Some("png") {
                let _ = std::fs::remove_file(p);
            }
        }
    }

    let chrome_bin = find_chrome(cli.chrome.as_deref())?;
    let (http_port, http_task) = start_static_server(root_canon).await?;

    let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
    let profile_dir = std::env::temp_dir().join(format!("vph-pipe-{}-{nonce}", std::process::id()));
    std::fs::create_dir_all(&profile_dir)?;

    let chrome_args = build_chrome_args(&cli, &profile_dir);
    let mut chrome = Command::new(&chrome_bin)
        .args(&chrome_args)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .spawn()
        .with_context(|| format!("Failed to launch Chrome at {}", chrome_bin.display()))?;

    let mut cdp_opt: Option<CdpClient> = None;
    let mut stderr_drainer: Option<tokio::task::JoinHandle<()>> = None;

    let run_result: Result<RunReport> = async {
        let chrome_stderr = chrome.stderr.take().context("Chrome stderr unavailable")?;
        let mut stderr_lines = BufReader::new(chrome_stderr).lines();
        let ws_url = tokio::time::timeout(Duration::from_secs(20), async {
            while let Some(line) = stderr_lines.next_line().await? {
                if let Some(pos) = line.find("DevTools listening on ") {
                    let url = line[pos + "DevTools listening on ".len()..].trim().to_string();
                    if url.starts_with("ws://") {
                        return Ok::<String, anyhow::Error>(url);
                    }
                }
            }
            bail!("Chrome exited before reporting DevTools WebSocket URL");
        })
        .await
        .context("Timed out waiting for Chrome DevTools WS URL")??;

        // Continuously drain Chrome stderr to prevent Windows 64 KB pipe stall
        stderr_drainer = Some(tokio::spawn(async move {
            while let Ok(Some(_)) = stderr_lines.next_line().await {}
        }));

        let cdp = CdpClient::connect(&ws_url, Duration::from_secs(cli.timeout_sec)).await?;
        cdp_opt = Some(cdp);
        let cdp = cdp_opt.as_ref().unwrap();

        let t0 = Instant::now();
        let target = cdp
            .send(
                "Target.createTarget",
                json!({ "url": "about:blank", "newWindow": true, "width": cli.width, "height": cli.height }),
                None,
            )
            .await?;
        let target_id = target["targetId"].as_str().context("Missing targetId")?.to_string();
        let attach = cdp
            .send("Target.attachToTarget", json!({ "targetId": target_id, "flatten": true }), None)
            .await?;
        let sid = attach["sessionId"].as_str().context("Missing sessionId")?.to_string();

        cdp.send("Runtime.enable", json!({}), Some(&sid)).await?;
        cdp.send("Page.enable", json!({}), Some(&sid)).await?;
        cdp.send(
            "Emulation.setDeviceMetricsOverride",
            json!({ "width": cli.width, "height": cli.height, "deviceScaleFactor": 1, "mobile": false }),
            Some(&sid),
        )
        .await?;
        cdp.send(
            "Page.addScriptToEvaluateOnNewDocument",
            json!({ "source": build_bootstrap_script(&cli.params_json) }),
            Some(&sid),
        )
        .await?;

        let page_url = format!("http://127.0.0.1:{http_port}/{rel_html}?capture");
        cdp.send("Page.navigate", json!({ "url": page_url }), Some(&sid)).await?;

        // Wait for DOM load, fonts, images, FILM.ready/mount, hf buildReady, and optional READY/ready flags
        let wait_expr = r#"(() => new Promise((resolve) => {
          const check = async () => {
            if (document.readyState !== 'complete') return setTimeout(check, 50);
            try { if (document.fonts && document.fonts.ready) await document.fonts.ready; } catch {}
            const imgs = Array.from(document.images || []);
            if (imgs.some(im => !im.complete)) return setTimeout(check, 50);
            if (window.FILM && window.FILM.ready && !window.__VPH_FILM_MOUNTED) {
              try {
                await window.FILM.ready;
                if (typeof window.FILM.mount === 'function') window.FILM.mount(1);
                window.__VPH_FILM_MOUNTED = true;
              } catch (e) {
                return resolve({ ready: false, error: String(e), adapter: 'none' });
              }
            }
            if (window.__hf && window.__hf.buildReady && typeof window.__hf.buildReady === 'object') {
              try { await Promise.all(Object.values(window.__hf.buildReady)); } catch {}
            }
            if (window.__READY === false || window.READY === false || window.ready === false) return setTimeout(check, 50);
            const adapter = window.__VPH_DETECT ? window.__VPH_DETECT() : 'none';
            if (adapter === 'none') {
              window.__VPH_BOOT_POLLS = (window.__VPH_BOOT_POLLS || 0) + 1;
              if (window.__VPH_BOOT_POLLS < 80) return setTimeout(check, 50);
            }
            resolve({ ready: true, adapter });
          };
          check();
        }))()"#;
        let boot = cdp
            .send(
                "Runtime.evaluate",
                json!({ "expression": wait_expr, "awaitPromise": true, "returnByValue": true }),
                Some(&sid),
            )
            .await?;
        if let Some(err) = boot.pointer("/result/value/error").and_then(|v| v.as_str()) {
            bail!("Page init failed on {page_url}: {err}");
        }
        let adapter_name = boot
            .pointer("/result/value/adapter")
            .and_then(|v| v.as_str())
            .unwrap_or("none")
            .to_string();
        if adapter_name == "none" {
            bail!(
                "No supported timeline contract detected on {}. Page errors: {:?}",
                page_url,
                cdp.errors_snapshot()
            );
        }

        let mut ff_tx: Option<mpsc::Sender<Vec<u8>>> = None;
        let mut ff_writer_handle: Option<tokio::task::JoinHandle<Result<()>>> = None;
        let mut ff_stderr_handle: Option<tokio::task::JoinHandle<Vec<String>>> = None;
        let mut ff_child: Option<Child> = None;

        if !is_stills {
            let out_mp4 = cli.out.as_ref().unwrap();
            if let Some(parent) = out_mp4.parent() {
                std::fs::create_dir_all(parent)?;
            }
            let input_vcodec = match cli.pipe_format {
                PipeFormat::Png => "png",
                PipeFormat::Jpeg => "mjpeg",
            };
            let mut cmd = Command::new("ffmpeg");
            cmd.args([
                "-y",
                "-nostats",
                "-v",
                "error",
                "-f",
                "image2pipe",
                "-c:v",
                input_vcodec,
                "-framerate",
                &cli.fps.to_string(),
                "-i",
                "pipe:0",
            ]);
            if let Some(ref aud) = cli.audio {
                cmd.args(["-i", &aud.to_string_lossy()]);
            }
            cmd.args(build_ffmpeg_encode_args(&cli));
            if cli.audio.is_some() {
                cmd.args(["-c:a", "aac", "-b:a", "192k", "-shortest"]);
            } else {
                cmd.arg("-an");
            }
            cmd.args(["-movflags", "+faststart", &out_mp4.to_string_lossy()]);
            cmd.stdin(Stdio::piped()).stdout(Stdio::null()).stderr(Stdio::piped());

            let mut child = cmd.spawn().context("Failed to spawn ffmpeg")?;
            let mut ff_stdin = child.stdin.take().context("Missing ffmpeg stdin")?;
            let ff_stderr = child.stderr.take().context("Missing ffmpeg stderr")?;

            ff_stderr_handle = Some(tokio::spawn(async move {
                let mut lines = BufReader::new(ff_stderr).lines();
                let mut tail = Vec::new();
                while let Ok(Some(ln)) = lines.next_line().await {
                    if tail.len() >= 64 {
                        tail.remove(0);
                    }
                    tail.push(ln);
                }
                tail
            }));

            let (tx, mut rx) = mpsc::channel::<Vec<u8>>(4);
            ff_writer_handle = Some(tokio::spawn(async move {
                while let Some(frame_bytes) = rx.recv().await {
                    ff_stdin.write_all(&frame_bytes).await?;
                }
                ff_stdin.flush().await?;
                drop(ff_stdin);
                Ok(())
            }));
            ff_tx = Some(tx);
            ff_child = Some(child);
        }

        let mut audits: Vec<FrameAudit> = Vec::new();
        let io_timeout = Duration::from_secs(cli.timeout_sec.max(30));

        for (idx, &frame) in target_frames.iter().enumerate() {
            let sec = frame as f64 / cli.fps as f64;
            let run_audit = is_stills || idx == 0 || (cli.audit_every > 0 && frame % cli.audit_every == 0);
            let step_js = format!(
                r#"(async () => {{
                  const adapter = await window.__VPH_SEEK({frame}, {fps}, {dur}, {w}, {h});
                  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
                  return {{ adapter }};
                }})()"#,
                fps = cli.fps,
                dur = cli.dur,
                w = cli.width,
                h = cli.height
            );
            let eval_res = cdp
                .send(
                    "Runtime.evaluate",
                    json!({ "expression": step_js, "awaitPromise": true, "returnByValue": true }),
                    Some(&sid),
                )
                .await?;
            if let Some(ex) = eval_res.get("exceptionDetails") {
                bail!("Frame {frame} seek threw JS exception: {ex}");
            }

            let use_jpeg_pipe = !is_stills && cli.pipe_format == PipeFormat::Jpeg;
            let shot_params = if use_jpeg_pipe {
                json!({
                    "format": "jpeg",
                    "quality": cli.jpeg_quality.clamp(1, 100),
                    "clip": { "x": 0, "y": 0, "width": cli.width, "height": cli.height, "scale": 1 }
                })
            } else {
                json!({
                    "format": "png",
                    "clip": { "x": 0, "y": 0, "width": cli.width, "height": cli.height, "scale": 1 }
                })
            };
            let shot = cdp
                .send("Page.captureScreenshot", shot_params, Some(&sid))
                .await?;
            let b64 = shot["data"].as_str().context("Missing screenshot base64 data")?;
            let pipe_bytes = base64::engine::general_purpose::STANDARD
                .decode(b64)
                .context("Failed to decode screenshot base64")?;

            if run_audit {
                let audit_png_bytes = if use_jpeg_pipe {
                    let png_shot = cdp
                        .send(
                            "Page.captureScreenshot",
                            json!({
                                "format": "png",
                                "clip": { "x": 0, "y": 0, "width": cli.width, "height": cli.height, "scale": 1 }
                            }),
                            Some(&sid),
                        )
                        .await?;
                    let pb64 = png_shot["data"].as_str().context("Missing audit PNG base64 data")?;
                    base64::engine::general_purpose::STANDARD
                        .decode(pb64)
                        .context("Failed to decode audit PNG base64")?
                } else {
                    pipe_bytes.clone()
                };
                let png_stats = analyze_png_bytes(&audit_png_bytes)?;
                let audit_res = cdp
                    .send(
                        "Runtime.evaluate",
                        json!({
                            "expression": build_audit_js(cli.audit_profile, sec, cli.width, cli.height),
                            "returnByValue": true
                        }),
                        Some(&sid),
                    )
                    .await?;
                let val = audit_res.pointer("/result/value").cloned().unwrap_or(json!({}));
                let mut issues: Vec<String> = Vec::new();
                if png_stats.width != cli.width || png_stats.height != cli.height {
                    issues.push(format!(
                        "PNG size {}x{} != {}x{}",
                        png_stats.width, png_stats.height, cli.width, cli.height
                    ));
                }
                if png_stats.std_luma < 4.5 {
                    issues.push(format!("blank/uniform frame std={:.2} < 4.5", png_stats.std_luma));
                }
                if cli.audit_profile != AuditProfile::Generic && png_stats.dark_sky_pct < 20.0 {
                    issues.push(format!("cosmos darkSkyPct={:.1}% < 20.0%", png_stats.dark_sky_pct));
                }
                for key in ["/dom/issues", "/gl/issues"] {
                    if let Some(arr) = val.pointer(key).and_then(|v| v.as_array()) {
                        for item in arr {
                            if let Some(s) = item.as_str() {
                                issues.push(s.to_string());
                            }
                        }
                    }
                }
                let fa = FrameAudit {
                    frame,
                    time_sec: (sec * 100.0).round() / 100.0,
                    ok: issues.is_empty(),
                    issues,
                    png: png_stats,
                    dom: val.get("dom").cloned().unwrap_or(Value::Null),
                    gl: val.get("gl").cloned().unwrap_or(Value::Null),
                    adapter: adapter_name.clone(),
                };
                if !is_stills && !fa.ok {
                    let msg = format!("Frame-0 fail-fast audit failed: {:?}", fa.issues);
                    audits.push(fa);
                    bail!(msg);
                }
                audits.push(fa);
            }

            if is_stills {
                let out_dir = cli.out_dir.as_ref().unwrap();
                let out_png = out_dir.join(format!("f_{frame:04}.png"));
                tokio::fs::write(&out_png, &pipe_bytes).await?;
            } else if let Some(ref tx) = ff_tx {
                tokio::time::timeout(io_timeout, tx.send(pipe_bytes))
                    .await
                    .map_err(|_| anyhow!("FFmpeg stdin pipe stalled >{:?} at frame {frame}", io_timeout))?
                    .map_err(|_| anyhow!("FFmpeg stdin pipe closed early at frame {frame}"))?;
            }
        }

        drop(ff_tx);
        if let Some(wh) = ff_writer_handle {
            tokio::time::timeout(Duration::from_secs(120), wh)
                .await
                .context("FFmpeg stdin flush timed out")?
                .context("FFmpeg writer task panicked")??;
        }
        if let Some(mut child) = ff_child {
            let status = match tokio::time::timeout(Duration::from_secs(120), child.wait()).await {
                Ok(res) => res?,
                Err(_) => {
                    let _ = child.kill().await;
                    bail!("FFmpeg process timed out after 120s");
                }
            };
            let stderr_tail = if let Some(sh) = ff_stderr_handle {
                sh.await.unwrap_or_default()
            } else {
                Vec::new()
            };
            if !status.success() {
                bail!("FFmpeg failed (rc={:?}): {}", status.code(), stderr_tail.join(" | "));
            }
        }

        let page_errors = cdp.errors_snapshot();
        let any_audit_fail = audits.iter().any(|a| !a.ok);
        let passed = page_errors.is_empty() && !any_audit_fail;

        Ok(RunReport {
            status: if passed { "PASS" } else { "FAIL" }.to_string(),
            mode: if is_stills { "stills" } else { "pipe_mp4" }.to_string(),
            audit_profile: cli.audit_profile,
            adapter: adapter_name,
            frames_rendered: target_frames.len(),
            fps: cli.fps,
            width: cli.width,
            height: cli.height,
            elapsed_sec: (t0.elapsed().as_secs_f64() * 100.0).round() / 100.0,
            output: if is_stills {
                cli.out_dir.as_ref().unwrap().display().to_string()
            } else {
                cli.out.as_ref().unwrap().display().to_string()
            },
            page_errors,
            audits,
        })
    }
    .await;

    kill_chrome_tree(cdp_opt.as_ref(), &mut chrome).await;
    if let Some(sd) = stderr_drainer {
        sd.abort();
    }
    http_task.abort();
    let _ = std::fs::remove_dir_all(&profile_dir);

    let report = run_result?;
    let json_text = serde_json::to_string_pretty(&report)?;
    if let Some(ref audit_path) = cli.audit_out {
        if let Some(parent) = audit_path.parent() {
            std::fs::create_dir_all(parent)?;
        }
        std::fs::write(audit_path, format!("{json_text}\n"))?;
    }
    println!("{json_text}");
    if report.status != "PASS" {
        std::process::exit(1);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_percent_decode_and_traversal_block() {
        assert_eq!(percent_decode("hello%20world%2Ftest.html"), "hello world/test.html");
        let tmp = std::env::temp_dir().join(format!("vph-test-{}", std::process::id()));
        std::fs::create_dir_all(&tmp).unwrap();
        let file = tmp.join("index.html");
        std::fs::write(&file, "<html></html>").unwrap();
        let root_c = std::fs::canonicalize(&tmp).unwrap();
        assert!(resolve_safe_path(&root_c, "/index.html?capture").is_some());
        assert!(resolve_safe_path(&root_c, "/../Windows/win.ini").is_none());
        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    fn test_analyze_png_bytes_detects_variance_and_dark_sky() {
        let mut buf = Vec::new();
        {
            let mut enc = png::Encoder::new(&mut buf, 4, 4);
            enc.set_color(png::ColorType::Rgba);
            enc.set_depth(png::BitDepth::Eight);
            let mut writer = enc.write_header().unwrap();
            let mut data = Vec::with_capacity(4 * 4 * 4);
            for i in 0..16 {
                if i < 8 {
                    data.extend_from_slice(&[5, 8, 12, 255]);
                } else {
                    data.extend_from_slice(&[220, 210, 200, 255]);
                }
            }
            writer.write_image_data(&data).unwrap();
        }
        let st = analyze_png_bytes(&buf).unwrap();
        assert_eq!((st.width, st.height), (4, 4));
        assert!(st.std_luma > 50.0);
        assert!((st.dark_sky_pct - 50.0).abs() < 0.5);
    }

    #[test]
    fn test_bootstrap_script_covers_all_seek_contracts() {
        let js = build_bootstrap_script(r#"{"exposure":1.2}"#);
        for marker in [
            "window.FILM.seek",
            "Main.frameAt",
            "window.__hf.seek",
            "hf-seek",
            "window.__timelines",
            "window.renderAt",
            "window.render",
            "window.renderFrame",
            "window.drawFrame",
            "gsap.globalTimeline",
            "__vph_render_img",
            "window.__VPH_SEEK_FRAME",
            "window.__VPH_READY",
        ] {
            assert!(js.contains(marker), "Missing seek marker: {marker}");
        }
    }

    #[test]
    fn test_slice_chrome_and_closed_gop_flags() {
        let cli = Cli::parse_from([
            "vph-pipe",
            "--html", "index.html",
            "--dur", "4.0",
            "--fps", "24",
            "--out", "chunk.mp4",
            "--start-frame", "24",
            "--frame-count", "24",
            "--gl-backend", "swiftshader-cpu",
            "--enable-unsafe-swiftshader",
            "--cpu-fallback",
        ]);
        let frames = compute_target_frames(&cli, 96).expect("valid frame slice");
        assert_eq!(frames.len(), 24);
        assert_eq!((frames[0], frames[23]), (24, 47));

        let c_args = build_chrome_args(&cli, Path::new("prof"));
        assert!(c_args.contains(&"--use-angle=swiftshader".to_string()));
        assert!(c_args.contains(&"--enable-unsafe-swiftshader".to_string()));

        let ff_args = build_ffmpeg_encode_args(&cli);
        for tok in ["-g", "24", "-sc_threshold", "0", "-bf", "0", "-color_range", "tv", "-video_track_timescale", "12288"] {
            assert!(ff_args.contains(&tok.to_string()), "Missing ffmpeg flag {tok}");
        }
    }
}
