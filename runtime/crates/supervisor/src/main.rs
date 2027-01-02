#![forbid(unsafe_code)]

//! CLI entry point for `thefactory-supervisor.exe`.
//!
//! Supported modes:
//! - `--probe-json`: one-shot read-only host probe outputting schema-valid JSON.
//! - `--serve --install-id <id> --data-dir <dir> [--pipe-name <name>]`:
//!   detached single-owner IPC supervisor service.

use std::path::PathBuf;
use std::process::ExitCode;

use supervisor::{run_probe_oneshot, SupervisorConfig, SupervisorService};

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() {
        eprintln!("usage: thefactory-supervisor --probe-json | --serve --install-id <id> --data-dir <dir> [--pipe-name <name>]");
        return ExitCode::from(2);
    }

    if args.first().map(String::as_str) == Some("--probe-json") {
        let probe_dir = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
        let resp = run_probe_oneshot(&probe_dir);
        match serde_json::to_string_pretty(&resp) {
            Ok(json) => {
                println!("{json}");
                return ExitCode::SUCCESS;
            }
            Err(err) => {
                eprintln!("failed to serialize probe response: {err}");
                return ExitCode::FAILURE;
            }
        }
    }

    if args.first().map(String::as_str) == Some("--serve") {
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
        return match service.serve_until_stop() {
            Ok(()) => ExitCode::SUCCESS,
            Err(err) => {
                eprintln!("supervisor error: {err}");
                ExitCode::FAILURE
            }
        };
    }

    eprintln!("unknown mode; expected --probe-json or --serve");
    ExitCode::from(2)
}
