#![forbid(unsafe_code)]

//! CLI entry point for `thefactory-supervisor.exe`.
//!
//! Supported modes:
//! - `--probe-json`: one-shot read-only host probe outputting schema-valid JSON.
//! - `--validate-manifest <path>`: validate a Trusted VM service manifest JSON file.
//! - `--plan-drain <path>`: emit the ordered 5-phase `<= 30_000 ms` drain schedule.
//! - `--serve --install-id <id> --data-dir <dir> [--pipe-name <name>]`:
//!   detached single-owner IPC supervisor service.

use std::path::PathBuf;
use std::process::ExitCode;

use supervisor::{
    plan_drain_file, run_probe_oneshot, validate_manifest_file, SupervisorConfig, SupervisorService,
};

fn emit_json(result: Result<String, serde_json::Error>, label: &str) -> ExitCode {
    match result {
        Ok(json) => {
            println!("{json}");
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("failed to serialize {label}: {err}");
            ExitCode::FAILURE
        }
    }
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        eprintln!(
            "usage: thefactory-supervisor --probe-json | --validate-manifest <path> | --plan-drain <path> | --serve --install-id <id> --data-dir <dir> [--pipe-name <name>]"
        );
        return ExitCode::from(2);
    }

    match args.first().map(String::as_str) {
        Some("--probe-json") => {
            let probe_dir = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
            let resp = run_probe_oneshot(&probe_dir);
            return emit_json(serde_json::to_string_pretty(&resp), "probe response");
        }
        Some("--validate-manifest") => {
            let Some(path) = args.get(1) else {
                eprintln!("--validate-manifest requires <path>");
                return ExitCode::from(2);
            };
            return match validate_manifest_file(&PathBuf::from(path)) {
                Ok(summary) => {
                    emit_json(serde_json::to_string_pretty(&summary), "manifest summary")
                }
                Err(err) => {
                    eprintln!("manifest validation failed: {err}");
                    ExitCode::FAILURE
                }
            };
        }
        Some("--plan-drain") => {
            let Some(path) = args.get(1) else {
                eprintln!("--plan-drain requires <path>");
                return ExitCode::from(2);
            };
            return match plan_drain_file(&PathBuf::from(path)) {
                Ok(plan) => emit_json(serde_json::to_string_pretty(&plan), "drain plan"),
                Err(err) => {
                    eprintln!("drain plan failed: {err}");
                    ExitCode::FAILURE
                }
            };
        }
        Some("--serve") => {}
        _ => {
            eprintln!(
                "unknown mode; expected --probe-json, --validate-manifest, --plan-drain, or --serve"
            );
            return ExitCode::from(2);
        }
    }

    let mut install_id: Option<String> = None;
    let mut data_dir: Option<PathBuf> = None;
    let mut pipe_name: Option<String> = None;

    let mut iter = args.iter().skip(1);
    while let Some(flag) = iter.next() {
        match flag.as_str() {
            "--install-id" => install_id = iter.next().cloned(),
            "--data-dir" => data_dir = iter.next().map(PathBuf::from),
            "--pipe-name" => pipe_name = iter.next().cloned(),
            other => {
                eprintln!("unknown argument: {other}");
                return ExitCode::from(2);
            }
        }
    }

    let (Some(id), Some(dir)) = (install_id, data_dir) else {
        eprintln!("--serve requires --install-id <id> and --data-dir <dir>");
        return ExitCode::from(2);
    };
    let mut config = SupervisorConfig::new(id, dir);
    if let Some(custom_pipe) = pipe_name {
        config.pipe_name = custom_pipe;
    }
    let mut service = match SupervisorService::bind(config) {
        Ok(svc) => svc,
        Err(err) => {
            eprintln!("failed to start supervisor: {err}");
            return ExitCode::FAILURE;
        }
    };
    match service.serve_until_stop() {
        Ok(()) => ExitCode::SUCCESS,
        Err(err) => {
            eprintln!("supervisor error: {err}");
            ExitCode::FAILURE
        }
    }
}
