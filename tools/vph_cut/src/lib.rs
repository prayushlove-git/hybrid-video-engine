use anyhow::{anyhow, bail, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

pub const TIMESCALE: u32 = 12288;

/// Pure-Rust FIPS 180-4 SHA-256 implementation (zero external crypto crates).
pub fn sha256_hex(data: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
    ];
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];

    let mut msg = data.to_vec();
    let bit_len = (data.len() as u64).wrapping_mul(8);
    msg.push(0x80);
    while (msg.len() % 64) != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());

    for block in msg.chunks_exact(64) {
        let mut w = [0u32; 64];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([block[i * 4], block[i * 4 + 1], block[i * 4 + 2], block[i * 4 + 3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ ((!e) & g);
            let temp1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let temp2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(temp1);
            d = c;
            c = b;
            b = a;
            a = temp1.wrapping_add(temp2);
        }
        h = [
            h[0].wrapping_add(a), h[1].wrapping_add(b), h[2].wrapping_add(c), h[3].wrapping_add(d),
            h[4].wrapping_add(e), h[5].wrapping_add(f), h[6].wrapping_add(g), h[7].wrapping_add(hh),
        ];
    }
    h.iter().map(|v| format!("{v:08x}")).collect()
}

fn default_fps() -> u32 { 24 }
fn default_width() -> u32 { 1920 }
fn default_height() -> u32 { 1080 }
fn default_gl_backend() -> String { "auto".to_string() }
fn default_encoder() -> String { "libx264".to_string() }
fn default_cq() -> u32 { 18 }
fn default_transition_kind() -> String { "cut".to_string() }

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct TransitionSpec {
    #[serde(default = "default_transition_kind")]
    pub kind: String,
    #[serde(default)]
    pub frames: u32,
}

impl Default for TransitionSpec {
    fn default() -> Self {
        Self { kind: default_transition_kind(), frames: 0 }
    }
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct AudioSpec {
    pub wav: Option<String>,
    #[serde(default)]
    pub events: Vec<Value>,
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct SceneSpec {
    pub id: String,
    pub html: String,
    pub root: Option<String>,
    pub duration_sec: f64,
    pub start_frame: Option<u32>,
    pub frame_count: Option<u32>,
    #[serde(default = "json_obj")]
    pub params: Value,
    #[serde(default)]
    pub transition_out: TransitionSpec,
}

fn json_obj() -> Value {
    json!({})
}

#[derive(Debug, Clone, Deserialize, Serialize)]
pub struct FilmScene {
    #[serde(default)]
    pub schema_version: Option<String>,
    pub title: String,
    #[serde(default = "default_fps")]
    pub fps: u32,
    #[serde(default = "default_width")]
    pub width: u32,
    #[serde(default = "default_height")]
    pub height: u32,
    #[serde(default = "default_gl_backend")]
    pub gl_backend: String,
    #[serde(default = "default_encoder")]
    pub encoder: String,
    #[serde(default = "default_cq")]
    pub cq: u32,
    pub gop_frames: Option<u32>,
    #[serde(default)]
    pub allow_silent: bool,
    pub audio: Option<AudioSpec>,
    pub scenes: Vec<SceneSpec>,
}

impl FilmScene {
    pub fn effective_gop(&self) -> u32 {
        self.gop_frames.unwrap_or(self.fps).max(1)
    }

    pub fn validate(&self) -> Result<()> {
        if self.fps == 0 || self.width == 0 || self.height == 0 {
            bail!("fps, width, height must be positive");
        }
        if self.width % 2 != 0 || self.height % 2 != 0 {
            bail!("width ({}) and height ({}) must be even for yuv420p", self.width, self.height);
        }
        if !matches!(self.gl_backend.as_str(), "auto" | "angle-d3d11" | "swiftshader-cpu" | "warp-cpu") {
            bail!("Unsupported gl_backend '{}'", self.gl_backend);
        }
        if !matches!(self.encoder.as_str(), "libx264" | "h264_nvenc") {
            bail!("Unsupported encoder '{}' (expected libx264 or h264_nvenc)", self.encoder);
        }
        if self.scenes.is_empty() {
            bail!("film.scene.json must define at least one scene");
        }
        if !self.allow_silent && self.audio.is_none() {
            bail!("film.scene.json missing 'audio' spec (set allow_silent: true for silent builds)");
        }
        let mut seen = BTreeSet::new();
        let mut prev_fade_out = 0u32;
        let last_idx = self.scenes.len() - 1;
        for (idx, sc) in self.scenes.iter().enumerate() {
            if sc.id.is_empty() || !sc.id.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-') {
                bail!("Invalid scene id '{}': use ASCII [a-zA-Z0-9_-]", sc.id);
            }
            if !seen.insert(sc.id.clone()) {
                bail!("Duplicate scene id '{}'", sc.id);
            }
            if sc.duration_sec <= 0.0 {
                bail!("Scene '{}' duration_sec must be > 0", sc.id);
            }
            let total_f = sc.frame_count.unwrap_or_else(|| (sc.duration_sec * self.fps as f64).round().max(1.0) as u32);
            if total_f == 0 {
                bail!("Scene '{}' frame_count resolves to 0", sc.id);
            }
            match sc.transition_out.kind.as_str() {
                "cut" => {
                    if sc.transition_out.frames != 0 {
                        bail!("Scene '{}' cut transition must have frames=0", sc.id);
                    }
                }
                "crossfade" => {
                    if sc.transition_out.frames == 0 {
                        bail!("Scene '{}' crossfade transition must have frames >= 1", sc.id);
                    }
                    if idx == last_idx {
                        bail!("Last scene '{}' cannot declare crossfade transition_out", sc.id);
                    }
                }
                other => bail!("Scene '{}' unknown transition kind '{}'", sc.id, other),
            }
            let fade_out = sc.transition_out.frames;
            if prev_fade_out.saturating_add(fade_out) >= total_f {
                bail!(
                    "Scene '{}' has insufficient frames ({total_f}) for fade_in ({prev_fade_out}) + fade_out ({fade_out}); need >= 1 body frame",
                    sc.id
                );
            }
            prev_fade_out = fade_out;
        }
        Ok(())
    }
}

#[derive(Debug, Clone, Copy, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ChunkKind {
    Body,
    Bridge,
}

#[derive(Debug, Clone, Serialize)]
pub struct SliceSource {
    pub scene_id: String,
    pub html_path: PathBuf,
    pub root_dir: PathBuf,
    pub duration_sec: f64,
    pub start_frame: u32,
    pub frame_count: u32,
    pub params: Value,
    pub input_digest: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct ChunkTask {
    pub chunk_id: String,
    pub kind: ChunkKind,
    pub frames: u32,
    pub left: SliceSource,
    pub right: Option<SliceSource>,
    pub encoder_key: String,
    pub out_mp4: PathBuf,
    pub meta_json: PathBuf,
    pub cache_hit: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct BuildPlan {
    pub title: String,
    pub fps: u32,
    pub width: u32,
    pub height: u32,
    pub gl_backend: String,
    pub encoder: String,
    pub cq: u32,
    pub gop_frames: u32,
    pub total_output_frames: u32,
    pub pipe_fingerprint: String,
    pub tasks: Vec<ChunkTask>,
}

#[derive(Debug, Clone, Deserialize, Serialize)]
struct ChunkMeta {
    chunk_id: String,
    encoder_key: String,
    frames: u32,
    width: u32,
    height: u32,
    fps: u32,
    encoder: String,
    qa_verdict: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct BuildReceipt {
    pub status: String,
    pub output: String,
    pub total_frames: u32,
    pub chunk_count: usize,
    pub cache_hits: usize,
    pub cache_misses: usize,
    pub elapsed_sec: f64,
    pub tasks: Vec<ChunkTask>,
}

pub fn load_film_scene(scene_json_path: &Path) -> Result<FilmScene> {
    let raw = fs::read_to_string(scene_json_path)
        .with_context(|| format!("Failed reading {}", scene_json_path.display()))?;
    let film: FilmScene = serde_json::from_str(&raw)
        .with_context(|| format!("Invalid film.scene.json in {}", scene_json_path.display()))?;
    film.validate()?;
    Ok(film)
}

fn digest_scene_inputs(html_path: &Path, root_dir: &Path, params: &Value) -> Result<String> {
    let html_bytes = fs::read(html_path)
        .with_context(|| format!("Missing scene HTML: {}", html_path.display()))?;
    let html_sha = sha256_hex(&html_bytes);
    let html_text = String::from_utf8_lossy(&html_bytes);

    // Hash local sibling JS/CSS/JSON/SVG/shader assets referenced directly via src="..." or href="..."
    let mut asset_hashes = BTreeMap::new();
    for attr in ["src=\"", "href=\"", "src='", "href='"] {
        let quote = attr.chars().last().unwrap();
        let mut cursor = html_text.as_ref();
        while let Some(pos) = cursor.find(attr) {
            let after = &cursor[pos + attr.len()..];
            if let Some(end) = after.find(quote) {
                let rel = after[..end].trim();
                if !rel.is_empty() && !rel.starts_with("http://") && !rel.starts_with("https://") && !rel.starts_with("data:") {
                    let clean = rel.split('?').next().unwrap_or(rel).trim_start_matches('/');
                    let cand1 = html_path.parent().unwrap_or(root_dir).join(clean);
                    let cand2 = root_dir.join(clean);
                    let target = if cand1.is_file() { Some(cand1) } else if cand2.is_file() { Some(cand2) } else { None };
                    if let Some(tp) = target {
                        if let Ok(b) = fs::read(&tp) {
                            asset_hashes.insert(clean.to_string(), sha256_hex(&b));
                        }
                    }
                }
                cursor = &after[end + 1..];
            } else {
                break;
            }
        }
    }

    let payload = json!({
        "html_sha256": html_sha,
        "params": params,
        "assets": asset_hashes,
    });
    Ok(sha256_hex(serde_json::to_string(&payload)?.as_bytes()))
}

#[allow(clippy::too_many_arguments)]
pub fn compute_chunk_key(
    chunk_id: &str,
    kind: ChunkKind,
    film: &FilmScene,
    pipe_fingerprint: &str,
    left: &SliceSource,
    right: Option<&SliceSource>,
    bridge_frames: u32,
) -> Result<String> {
    let payload = json!({
        "chunk_id": chunk_id,
        "kind": kind,
        "width": film.width,
        "height": film.height,
        "fps": film.fps,
        "gl_backend": film.gl_backend,
        "encoder": film.encoder,
        "cq": film.cq,
        "gop_frames": film.effective_gop(),
        "timescale": TIMESCALE,
        "pipe_fingerprint": pipe_fingerprint,
        "left": {
            "scene_id": left.scene_id,
            "start_frame": left.start_frame,
            "frame_count": left.frame_count,
            "duration_sec": left.duration_sec,
            "input_digest": left.input_digest,
        },
        "right": right.map(|r| json!({
            "scene_id": r.scene_id,
            "start_frame": r.start_frame,
            "frame_count": r.frame_count,
            "duration_sec": r.duration_sec,
            "input_digest": r.input_digest,
        })),
        "bridge_frames": bridge_frames,
    });
    Ok(sha256_hex(serde_json::to_string(&payload)?.as_bytes()))
}

fn is_chunk_cached(mp4_path: &Path, meta_path: &Path, expected_key: &str, expected_frames: u32) -> bool {
    if !mp4_path.is_file() || !meta_path.is_file() {
        return false;
    }
    let Ok(meta_info) = fs::metadata(mp4_path) else {
        return false;
    };
    if meta_info.len() < 1024 {
        return false;
    }
    let Ok(raw_meta) = fs::read_to_string(meta_path) else {
        return false;
    };
    let Ok(meta) = serde_json::from_str::<ChunkMeta>(&raw_meta) else {
        return false;
    };
    meta.encoder_key == expected_key && meta.frames == expected_frames && meta.qa_verdict == "PASS"
}

pub fn probe_vph_pipe_fingerprint(vph_pipe_bin: &Path) -> String {
    if !vph_pipe_bin.is_file() {
        return format!("missing:{}", vph_pipe_bin.display());
    }
    let version_str = Command::new(vph_pipe_bin)
        .arg("--version")
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
        .unwrap_or_else(|| "unknown".to_string());
    let bin_sha = fs::read(vph_pipe_bin)
        .map(|b| sha256_hex(&b)[..16].to_string())
        .unwrap_or_else(|_| "nosha".to_string());
    format!("{version_str}@{bin_sha}")
}

pub fn plan_dag(
    scene_json_path: &Path,
    cache_dir: &Path,
    pipe_fingerprint: &str,
    force_rebuild: bool,
) -> Result<BuildPlan> {
    let scene_canon = scene_json_path.canonicalize()
        .with_context(|| format!("Cannot resolve {}", scene_json_path.display()))?;
    let base_dir = scene_canon.parent().unwrap_or_else(|| Path::new("."));
    let film = load_film_scene(&scene_canon)?;

    let mut prepared_sources = Vec::with_capacity(film.scenes.len());
    for sc in &film.scenes {
        let html_path = base_dir.join(&sc.html);
        let root_dir = sc.root.as_ref().map(|r| base_dir.join(r)).unwrap_or_else(|| base_dir.to_path_buf());
        let input_digest = digest_scene_inputs(&html_path, &root_dir, &sc.params)?;
        let total_f = sc.frame_count.unwrap_or_else(|| (sc.duration_sec * film.fps as f64).round().max(1.0) as u32);
        let base_start = sc.start_frame.unwrap_or(0);
        prepared_sources.push((sc, html_path, root_dir, input_digest, base_start, total_f));
    }

    let chunks_dir = cache_dir.join("chunks");
    let mut tasks = Vec::new();
    let mut total_output_frames = 0u32;

    for i in 0..prepared_sources.len() {
        let fade_in = if i == 0 { 0 } else { prepared_sources[i - 1].0.transition_out.frames };
        let (sc, ref html_p, ref root_d, ref digest, base_start, total_f) = prepared_sources[i];
        let fade_out = sc.transition_out.frames;

        let body_start = base_start + fade_in;
        let body_count = total_f - fade_in - fade_out;
        let body_id = format!("b{:02}_{}", i, sc.id);
        let body_src = SliceSource {
            scene_id: sc.id.clone(),
            html_path: html_p.clone(),
            root_dir: root_d.clone(),
            duration_sec: sc.duration_sec,
            start_frame: body_start,
            frame_count: body_count,
            params: sc.params.clone(),
            input_digest: digest.clone(),
        };
        let key = compute_chunk_key(&body_id, ChunkKind::Body, &film, pipe_fingerprint, &body_src, None, 0)?;
        let out_mp4 = chunks_dir.join(format!("{body_id}_{}.mp4", &key[..16]));
        let meta_json = chunks_dir.join(format!("{body_id}_{}.meta.json", &key[..16]));
        let cache_hit = !force_rebuild && is_chunk_cached(&out_mp4, &meta_json, &key, body_count);
        total_output_frames += body_count;
        tasks.push(ChunkTask {
            chunk_id: body_id,
            kind: ChunkKind::Body,
            frames: body_count,
            left: body_src,
            right: None,
            encoder_key: key,
            out_mp4,
            meta_json,
            cache_hit,
        });

        if fade_out > 0 {
            let (next_sc, ref next_html, ref next_root, ref next_digest, next_base_start, _) = prepared_sources[i + 1];
            let left_tail = SliceSource {
                scene_id: sc.id.clone(),
                html_path: html_p.clone(),
                root_dir: root_d.clone(),
                duration_sec: sc.duration_sec,
                start_frame: base_start + total_f - fade_out,
                frame_count: fade_out,
                params: sc.params.clone(),
                input_digest: digest.clone(),
            };
            let right_head = SliceSource {
                scene_id: next_sc.id.clone(),
                html_path: next_html.clone(),
                root_dir: next_root.clone(),
                duration_sec: next_sc.duration_sec,
                start_frame: next_base_start,
                frame_count: fade_out,
                params: next_sc.params.clone(),
                input_digest: next_digest.clone(),
            };
            let br_id = format!("t{:02}_{}_to_{}", i, sc.id, next_sc.id);
            let br_key = compute_chunk_key(
                &br_id,
                ChunkKind::Bridge,
                &film,
                pipe_fingerprint,
                &left_tail,
                Some(&right_head),
                fade_out,
            )?;
            let br_mp4 = chunks_dir.join(format!("{br_id}_{}.mp4", &br_key[..16]));
            let br_meta = chunks_dir.join(format!("{br_id}_{}.meta.json", &br_key[..16]));
            let br_hit = !force_rebuild && is_chunk_cached(&br_mp4, &br_meta, &br_key, fade_out);
            total_output_frames += fade_out;
            tasks.push(ChunkTask {
                chunk_id: br_id,
                kind: ChunkKind::Bridge,
                frames: fade_out,
                left: left_tail,
                right: Some(right_head),
                encoder_key: br_key,
                out_mp4: br_mp4,
                meta_json: br_meta,
                cache_hit: br_hit,
            });
        }
    }

    Ok(BuildPlan {
        title: film.title.clone(),
        fps: film.fps,
        width: film.width,
        height: film.height,
        gl_backend: film.gl_backend.clone(),
        encoder: film.encoder.clone(),
        cq: film.cq,
        gop_frames: film.effective_gop(),
        total_output_frames,
        pipe_fingerprint: pipe_fingerprint.to_string(),
        tasks,
    })
}

pub fn build_xfade_bridge_args(
    tail_mp4: &Path,
    head_mp4: &Path,
    bridge_frames: u32,
    film: &FilmScene,
    out_mp4: &Path,
) -> Vec<String> {
    let dur_s = (bridge_frames as f64) / (film.fps as f64);
    let gop = film.effective_gop().to_string();
    let fps_s = film.fps.to_string();
    let mut args = vec![
        "-y".to_string(),
        "-v".to_string(),
        "error".to_string(),
        "-i".to_string(),
        tail_mp4.to_string_lossy().into_owned(),
        "-i".to_string(),
        head_mp4.to_string_lossy().into_owned(),
        "-filter_complex".to_string(),
        format!("[0:v][1:v]xfade=transition=fade:duration={dur_s:.6}:offset=0,setsar=1,format=yuv420p[v]"),
        "-map".to_string(),
        "[v]".to_string(),
        "-pix_fmt".to_string(),
        "yuv420p".to_string(),
        "-color_range".to_string(),
        "tv".to_string(),
    ];
    if film.encoder == "h264_nvenc" {
        args.extend([
            "-c:v".to_string(), "h264_nvenc".to_string(),
            "-preset".to_string(), "p4".to_string(),
            "-cq".to_string(), film.cq.to_string(),
        ]);
    } else {
        args.extend([
            "-c:v".to_string(), "libx264".to_string(),
            "-preset".to_string(), "fast".to_string(),
            "-crf".to_string(), film.cq.to_string(),
        ]);
    }
    args.extend([
        "-g".to_string(), gop,
        "-sc_threshold".to_string(), "0".to_string(),
        "-bf".to_string(), "0".to_string(),
        "-video_track_timescale".to_string(), TIMESCALE.to_string(),
        "-fps_mode".to_string(), "cfr".to_string(),
        "-r".to_string(), fps_s,
        "-an".to_string(),
        "-movflags".to_string(), "+faststart".to_string(),
        out_mp4.to_string_lossy().into_owned(),
    ]);
    args
}

pub fn run_vph_pipe_slice(
    vph_pipe_bin: &Path,
    chrome_bin: Option<&Path>,
    film: &FilmScene,
    slice: &SliceSource,
    out_mp4: &Path,
) -> Result<()> {
    if let Some(p) = out_mp4.parent() {
        fs::create_dir_all(p)?;
    }
    let dur_needed = ((slice.start_frame + slice.frame_count) as f64) / (film.fps as f64);
    let dur_arg = slice.duration_sec.max(dur_needed);
    let mut cmd = Command::new(vph_pipe_bin);
    cmd.args(["--html"])
        .arg(&slice.html_path)
        .arg("--root")
        .arg(&slice.root_dir)
        .args([
            "--dur", &format!("{dur_arg:.6}"),
            "--fps", &film.fps.to_string(),
            "--width", &film.width.to_string(),
            "--height", &film.height.to_string(),
            "--start-frame", &slice.start_frame.to_string(),
            "--frame-count", &slice.frame_count.to_string(),
            "--gl-backend", &film.gl_backend,
            "--cq", &film.cq.to_string(),
            "--params-json", &serde_json::to_string(&slice.params)?,
            "--out",
        ])
        .arg(out_mp4);
    if film.encoder == "libx264" {
        cmd.arg("--cpu-fallback");
    }
    if matches!(film.gl_backend.as_str(), "swiftshader-cpu" | "warp-cpu") || film.encoder == "libx264" {
        cmd.arg("--enable-unsafe-swiftshader");
    }
    if let Some(ch) = chrome_bin {
        cmd.arg("--chrome").arg(ch);
    }
    let out = cmd.output().with_context(|| format!("Failed spawning {}", vph_pipe_bin.display()))?;
    if !out.status.success() {
        bail!(
            "vph-pipe slice {} [{}+{}] failed (rc={}): {}",
            slice.scene_id,
            slice.start_frame,
            slice.frame_count,
            out.status,
            String::from_utf8_lossy(&out.stderr)
        );
    }
    Ok(())
}

fn verify_chunk_qa(
    python_exe: &Path,
    engine_root: &Path,
    ffmpeg_bin: &Path,
    video_path: &Path,
    mode: &str,
    frames: u32,
    film: &FilmScene,
) -> Result<()> {
    let mut cmd = Command::new(python_exe);
    cmd.env("FFMPEG_BIN", ffmpeg_bin)
        .env("FFPROBE_BIN", ffmpeg_bin.with_file_name(if cfg!(windows) { "ffprobe.exe" } else { "ffprobe" }))
        .env("HYBRID_ENGINE_ROOT", engine_root)
        .env("PYTHONPATH", engine_root)
        .args(["-m", "core.self_check"])
        .arg(video_path)
        .args([
            "--mode", mode,
            "--frames", &frames.to_string(),
            "--width", &film.width.to_string(),
            "--height", &film.height.to_string(),
            "--fps", &film.fps.to_string(),
        ]);
    let out = cmd.output().with_context(|| format!("Failed running self_check on {}", video_path.display()))?;
    if !out.status.success() {
        bail!(
            "self_check ({mode}) FAIL on {}: {}\n{}",
            video_path.display(),
            String::from_utf8_lossy(&out.stdout),
            String::from_utf8_lossy(&out.stderr)
        );
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub fn execute_build(
    scene_json_path: &Path,
    out_mp4: &Path,
    cache_dir: &Path,
    vph_pipe_bin: &Path,
    ffmpeg_bin: &Path,
    python_exe: &Path,
    engine_root: &Path,
    chrome_bin: Option<&Path>,
    force_rebuild: bool,
) -> Result<BuildReceipt> {
    let t0 = Instant::now();
    let scene_canon = scene_json_path.canonicalize()
        .with_context(|| format!("Missing {}", scene_json_path.display()))?;
    let base_dir = scene_canon.parent().unwrap_or_else(|| Path::new("."));
    let film = load_film_scene(&scene_canon)?;
    let pipe_fp = probe_vph_pipe_fingerprint(vph_pipe_bin);
    let plan = plan_dag(&scene_canon, cache_dir, &pipe_fp, force_rebuild)?;

    fs::create_dir_all(cache_dir.join("chunks"))?;
    fs::create_dir_all(cache_dir.join("tmp"))?;
    if let Some(p) = out_mp4.parent() {
        fs::create_dir_all(p)?;
    }

    let mut cache_hits = 0usize;
    let mut cache_misses = 0usize;
    let mut chunk_files = Vec::with_capacity(plan.tasks.len());

    for task in &plan.tasks {
        if task.cache_hit {
            cache_hits += 1;
            chunk_files.push(task.out_mp4.clone());
            continue;
        }
        cache_misses += 1;
        match task.kind {
            ChunkKind::Body => {
                run_vph_pipe_slice(vph_pipe_bin, chrome_bin, &film, &task.left, &task.out_mp4)?;
            }
            ChunkKind::Bridge => {
                let right = task.right.as_ref().ok_or_else(|| anyhow!("Bridge task missing right slice"))?;
                let tail_mp4 = cache_dir.join("tmp").join(format!("{}_tail.mp4", task.chunk_id));
                let head_mp4 = cache_dir.join("tmp").join(format!("{}_head.mp4", task.chunk_id));
                run_vph_pipe_slice(vph_pipe_bin, chrome_bin, &film, &task.left, &tail_mp4)?;
                run_vph_pipe_slice(vph_pipe_bin, chrome_bin, &film, right, &head_mp4)?;
                let ff_args = build_xfade_bridge_args(&tail_mp4, &head_mp4, task.frames, &film, &task.out_mp4);
                let out = Command::new(ffmpeg_bin).args(&ff_args).output().context("Failed running ffmpeg xfade bridge")?;
                if !out.status.success() {
                    bail!("ffmpeg bridge {} failed: {}", task.chunk_id, String::from_utf8_lossy(&out.stderr));
                }
            }
        }
        verify_chunk_qa(python_exe, engine_root, ffmpeg_bin, &task.out_mp4, "chunk", task.frames, &film)?;
        let meta = ChunkMeta {
            chunk_id: task.chunk_id.clone(),
            encoder_key: task.encoder_key.clone(),
            frames: task.frames,
            width: film.width,
            height: film.height,
            fps: film.fps,
            encoder: film.encoder.clone(),
            qa_verdict: "PASS".to_string(),
        };
        fs::write(&task.meta_json, serde_json::to_string_pretty(&meta)?)?;
        chunk_files.push(task.out_mp4.clone());
    }

    // Streaming concat with zero body re-encoding
    let concat_txt = cache_dir.join("tmp").join("concat_chunks.txt");
    let mut list_body = String::new();
    for cf in &chunk_files {
        let norm = cf.canonicalize().unwrap_or_else(|_| cf.clone()).to_string_lossy().replace('\\', "/");
        let escaped = norm.replace('\'', "'\\''");
        list_body.push_str(&format!("file '{escaped}'\n"));
    }
    fs::write(&concat_txt, list_body)?;

    let video_only = cache_dir.join("tmp").join("video_stitched.mp4");
    let concat_out = Command::new(ffmpeg_bin)
        .args(["-y", "-v", "error", "-f", "concat", "-safe", "0", "-i"])
        .arg(&concat_txt)
        .args(["-c", "copy", "-video_track_timescale", &TIMESCALE.to_string(), "-movflags", "+faststart"])
        .arg(&video_only)
        .output()
        .context("Failed executing streaming concat")?;
    if !concat_out.status.success() {
        bail!("Streaming concat failed: {}", String::from_utf8_lossy(&concat_out.stderr));
    }

    let final_mode = if let Some(ref aud) = film.audio {
        let total_dur_s = (plan.total_output_frames as f64) / (film.fps as f64);
        let spine_m4a = cache_dir.join("tmp").join("master_spine_48k.m4a");
        let wav_abs = aud.wav.as_ref().map(|w| base_dir.join(w));
        let py_script = r#"
import json, sys
from pathlib import Path
from core import audio_spine
out_m4a, dur_s, wav_s, ev_json = sys.argv[1:5]
events = json.loads(ev_json)
audio_spine.build_clean_audio(events, Path(out_m4a), duration_s=float(dur_s), wav_path=Path(wav_s) if wav_s else None)
"#;
        let aud_res = Command::new(python_exe)
            .env("FFMPEG_BIN", ffmpeg_bin)
            .env("FFPROBE_BIN", ffmpeg_bin.with_file_name(if cfg!(windows) { "ffprobe.exe" } else { "ffprobe" }))
            .env("HYBRID_ENGINE_ROOT", engine_root)
            .env("PYTHONPATH", engine_root)
            .args([
                "-c", py_script,
                &spine_m4a.to_string_lossy(),
                &format!("{total_dur_s:.6}"),
                &wav_abs.map(|p| p.to_string_lossy().into_owned()).unwrap_or_default(),
                &serde_json::to_string(&aud.events)?,
            ])
            .output()
            .context("Failed invoking two-pass audio_spine")?;
        if !aud_res.status.success() {
            bail!("Two-pass audio_spine failed: {}", String::from_utf8_lossy(&aud_res.stderr));
        }
        let mux_res = Command::new(ffmpeg_bin)
            .args(["-y", "-v", "error", "-i"])
            .arg(&video_only)
            .args(["-i"])
            .arg(&spine_m4a)
            .args(["-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart"])
            .arg(out_mp4)
            .output()
            .context("Failed muxing audio spine")?;
        if !mux_res.status.success() {
            bail!("Audio mux failed: {}", String::from_utf8_lossy(&mux_res.stderr));
        }
        "master"
    } else {
        fs::copy(&video_only, out_mp4)?;
        "chunk"
    };

    verify_chunk_qa(
        python_exe,
        engine_root,
        ffmpeg_bin,
        out_mp4,
        final_mode,
        plan.total_output_frames,
        &film,
    )?;

    Ok(BuildReceipt {
        status: "PASS".to_string(),
        output: out_mp4.display().to_string(),
        total_frames: plan.total_output_frames,
        chunk_count: plan.tasks.len(),
        cache_hits,
        cache_misses,
        elapsed_sec: (t0.elapsed().as_secs_f64() * 100.0).round() / 100.0,
        tasks: plan.tasks,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn unique_tmp(name: &str) -> PathBuf {
        let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_nanos();
        let d = std::env::temp_dir().join(format!("vph-cut-{name}-{}-{nonce}", std::process::id()));
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn test_fips_sha256_vectors() {
        assert_eq!(sha256_hex(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sha256_hex(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }

    #[test]
    fn test_dag_planner_and_encoder_cache_invalidation() {
        let tmp = unique_tmp("dag");
        let b1 = tmp.join("b1.html");
        let b2 = tmp.join("b2.html");
        let helper = tmp.join("shared.js");
        fs::write(&helper, "window.V=1;").unwrap();
        fs::write(&b1, "<script src=\"shared.js\"></script>").unwrap();
        fs::write(&b2, "<html><body>beat2</body></html>").unwrap();

        let scene_p = tmp.join("film.scene.json");
        let write_scene = |encoder: &str, cq: u32| {
            let doc = json!({
                "title": "Bridge Demo",
                "fps": 24,
                "width": 640,
                "height": 360,
                "gl_backend": "swiftshader-cpu",
                "encoder": encoder,
                "cq": cq,
                "allow_silent": true,
                "scenes": [
                    {
                        "id": "s1", "html": "b1.html", "duration_sec": 2.0,
                        "transition_out": {"kind": "crossfade", "frames": 12}
                    },
                    {
                        "id": "s2", "html": "b2.html", "duration_sec": 2.0,
                        "transition_out": {"kind": "cut", "frames": 0}
                    }
                ]
            });
            fs::write(&scene_p, serde_json::to_string_pretty(&doc).unwrap()).unwrap();
        };
        write_scene("libx264", 18);

        let cache_dir = tmp.join("cache");
        let plan1 = plan_dag(&scene_p, &cache_dir, "vph-pipe 0.2.0@abc", false).unwrap();
        // s1 body (48-12=36) + bridge (12) + s2 body (48-12=36) = 84 frames
        assert_eq!(plan1.tasks.len(), 3);
        assert_eq!(plan1.total_output_frames, 84);
        assert_eq!(plan1.tasks[0].frames, 36);
        assert_eq!(plan1.tasks[1].kind, ChunkKind::Bridge);
        assert_eq!(plan1.tasks[1].frames, 12);
        assert_eq!(plan1.tasks[1].left.start_frame, 36);
        assert_eq!(plan1.tasks[1].right.as_ref().unwrap().start_frame, 0);
        assert_eq!(plan1.tasks[2].left.start_frame, 12);
        assert_eq!(plan1.tasks[2].frames, 36);

        // Mark chunk 0 cached, verify plan2 sees hit on chunk 0, then change encoder -> invalidates key!
        fs::create_dir_all(cache_dir.join("chunks")).unwrap();
        fs::write(&plan1.tasks[0].out_mp4, vec![0u8; 2048]).unwrap();
        fs::write(
            &plan1.tasks[0].meta_json,
            serde_json::to_string(&ChunkMeta {
                chunk_id: plan1.tasks[0].chunk_id.clone(),
                encoder_key: plan1.tasks[0].encoder_key.clone(),
                frames: 36,
                width: 640,
                height: 360,
                fps: 24,
                encoder: "libx264".to_string(),
                qa_verdict: "PASS".to_string(),
            }).unwrap(),
        ).unwrap();

        let plan_hit = plan_dag(&scene_p, &cache_dir, "vph-pipe 0.2.0@abc", false).unwrap();
        assert!(plan_hit.tasks[0].cache_hit);

        write_scene("h264_nvenc", 16);
        let plan_inv = plan_dag(&scene_p, &cache_dir, "vph-pipe 0.2.0@abc", false).unwrap();
        assert!(!plan_inv.tasks[0].cache_hit);
        assert_ne!(plan_inv.tasks[0].encoder_key, plan1.tasks[0].encoder_key);

        let _ = fs::remove_dir_all(&tmp);
    }

    #[test]
    fn test_xfade_bridge_flags_match_closed_gop_contract() {
        let film: FilmScene = serde_json::from_value(json!({
            "title": "Test",
            "fps": 24,
            "width": 1280,
            "height": 720,
            "encoder": "libx264",
            "cq": 18,
            "allow_silent": true,
            "scenes": [{"id": "a", "html": "a.html", "duration_sec": 1.0}]
        })).unwrap();
        let args = build_xfade_bridge_args(Path::new("t.mp4"), Path::new("h.mp4"), 12, &film, Path::new("b.mp4"));
        for tok in ["-g", "24", "-sc_threshold", "0", "-bf", "0", "-color_range", "tv", "-video_track_timescale", "12288"] {
            assert!(args.contains(&tok.to_string()), "Missing closed-GOP flag {tok}");
        }
    }
}
