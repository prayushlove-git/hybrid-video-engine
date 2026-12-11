use anyhow::{Context, Result};
use clap::{Parser, Subcommand};
use serde_json::json;
use std::path::{Path, PathBuf};
use vph_cut::{execute_build, plan_dag, probe_vph_pipe_fingerprint};

#[derive(Parser, Debug)]
#[command(
    name = "vph-cut",
    version = env!("CARGO_PKG_VERSION"),
    about = "DAG Chunk Planner, Encoder-Hashed Cache, GOP-Aligned Bridge & Streaming Concat Compiler"
)]
struct Cli {
    #[command(subcommand)]
    cmd: SubCmd,
}

#[derive(Subcommand, Debug)]
enum SubCmd {
    /// Plan DAG chunks, GOP-aligned transition bridges, and report encoder-hashed cache hits
    Plan {
        #[arg(long)]
        scene: PathBuf,
        #[arg(long)]
        cache_dir: Option<PathBuf>,
        #[arg(long)]
        vph_pipe: Option<PathBuf>,
        #[arg(long, default_value_t = false)]
        force_rebuild: bool,
    },
    /// Render missed chunks/bridges via vph-pipe, stream-concat, mux 48kHz audio, and run Dual QA
    Build {
        #[arg(long)]
        scene: PathBuf,
        #[arg(long)]
        out: PathBuf,
        #[arg(long)]
        cache_dir: Option<PathBuf>,
        #[arg(long)]
        vph_pipe: Option<PathBuf>,
        #[arg(long)]
        ffmpeg: Option<PathBuf>,
        #[arg(long)]
        python: Option<PathBuf>,
        #[arg(long)]
        engine_root: Option<PathBuf>,
        #[arg(long)]
        chrome: Option<PathBuf>,
        #[arg(long, default_value_t = false)]
        force_rebuild: bool,
        #[arg(long, default_value_t = false)]
        dry_run: bool,
    },
}

fn default_engine_root(scene: &Path) -> PathBuf {
    if let Ok(v) = std::env::var("HYBRID_ENGINE_ROOT").or_else(|_| std::env::var("VPH_ROOT")) {
        return PathBuf::from(v);
    }
    let mut cur = scene.canonicalize().ok().and_then(|p| p.parent().map(Path::to_path_buf));
    while let Some(d) = cur {
        if d.join("core").join("paths.py").is_file() {
            return d;
        }
        cur = d.parent().map(Path::to_path_buf);
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

fn resolve_vph_pipe(cli_opt: Option<PathBuf>, engine_root: &Path) -> PathBuf {
    if let Some(p) = cli_opt {
        return p;
    }
    let exe = if cfg!(windows) { "vph-pipe.exe" } else { "vph-pipe" };
    let cand = engine_root.join("tools").join("bin").join(exe);
    if cand.is_file() {
        return cand;
    }
    PathBuf::from(exe)
}

fn resolve_ffmpeg(cli_opt: Option<PathBuf>) -> PathBuf {
    if let Some(p) = cli_opt {
        return p;
    }
    if let Ok(v) = std::env::var("FFMPEG_BIN") {
        let p = PathBuf::from(v);
        if p.is_file() {
            return p;
        }
    }
    PathBuf::from(if cfg!(windows) { "ffmpeg.exe" } else { "ffmpeg" })
}

fn resolve_python(cli_opt: Option<PathBuf>, engine_root: &Path) -> PathBuf {
    if let Some(p) = cli_opt {
        return p;
    }
    let venv_win = engine_root.join(".venv").join("Scripts").join("python.exe");
    if venv_win.is_file() {
        return venv_win;
    }
    let venv_unix = engine_root.join(".venv").join("bin").join("python");
    if venv_unix.is_file() {
        return venv_unix;
    }
    PathBuf::from(if cfg!(windows) { "python.exe" } else { "python3" })
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    match cli.cmd {
        SubCmd::Plan { scene, cache_dir, vph_pipe, force_rebuild } => {
            let root = default_engine_root(&scene);
            let cdir = cache_dir.unwrap_or_else(|| scene.parent().unwrap_or(Path::new(".")).join("build").join("vph_cut_cache"));
            let pipe_bin = resolve_vph_pipe(vph_pipe, &root);
            let fp = probe_vph_pipe_fingerprint(&pipe_bin);
            let plan = plan_dag(&scene, &cdir, &fp, force_rebuild)?;
            println!("{}", serde_json::to_string_pretty(&plan)?);
        }
        SubCmd::Build {
            scene, out, cache_dir, vph_pipe, ffmpeg, python, engine_root, chrome, force_rebuild, dry_run
        } => {
            let root = engine_root.unwrap_or_else(|| default_engine_root(&scene));
            let cdir = cache_dir.unwrap_or_else(|| scene.parent().unwrap_or(Path::new(".")).join("build").join("vph_cut_cache"));
            let pipe_bin = resolve_vph_pipe(vph_pipe, &root);
            let ff_bin = resolve_ffmpeg(ffmpeg);
            let py_bin = resolve_python(python, &root);
            if dry_run {
                let fp = probe_vph_pipe_fingerprint(&pipe_bin);
                let plan = plan_dag(&scene, &cdir, &fp, force_rebuild)?;
                println!("{}", serde_json::to_string_pretty(&json!({"dry_run": true, "plan": plan}))?);
                return Ok(());
            }
            let receipt = execute_build(
                &scene,
                &out,
                &cdir,
                &pipe_bin,
                &ff_bin,
                &py_bin,
                &root,
                chrome.as_deref(),
                force_rebuild,
            ).context("vph-cut build failed")?;
            println!("{}", serde_json::to_string_pretty(&receipt)?);
        }
    }
    Ok(())
}
