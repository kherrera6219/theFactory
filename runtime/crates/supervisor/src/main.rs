#![forbid(unsafe_code)]

//! CLI entry point for `thefactory-supervisor.exe`.
//!
//! Supported modes:
//! - `--probe-json`: one-shot read-only host probe outputting schema-valid JSON.
//! - `--validate-manifest <path>`: validate a Trusted VM service manifest JSON file.
//! - `--plan-drain <path>`: emit the ordered 5-phase `<= 30_000 ms` drain schedule.
//! - `--validate-job <json-path>`: validate an ephemeral sibling-VM job descriptor JSON file.
//! - `--extract-quarantine <tar-path> <dest-dir>`: safely extract a tar archive into a fresh quarantine directory.
//! - `--reconcile-orphans <staging-dir>`: clean up orphaned `job-*` staging directories and state files.
//! - `--serve --install-id <id> --data-dir <dir> [--pipe-name <name>] [--manifest-sha256 <hex>]`:
//!   detached single-owner IPC supervisor service.

use std::path::PathBuf;
use std::process::ExitCode;

use runtime_core::{is_valid_installation_id, is_valid_sha256_hex, PIPE_PREFIX};
use runtime_windows::harden_dll_search_path;
use supervisor::{
    extract_quarantine_file, plan_drain_file, reconcile_orphans_dir, run_probe_oneshot,
    validate_job_file, validate_manifest_file, SupervisorConfig, SupervisorService,
};

const USAGE: &str = "usage: thefactory-supervisor --probe-json | --validate-manifest <path> | --plan-drain <path> | --validate-job <json-path> | --extract-quarantine <tar-path> <dest-dir> | --reconcile-orphans <staging-dir> | --serve --install-id <id> --data-dir <dir> [--pipe-name <name>] [--manifest-sha256 <hex>]";

#[derive(Debug, PartialEq, Eq)]
enum CliMode {
    ProbeJson,
    ValidateManifest(PathBuf),
    PlanDrain(PathBuf),
    ValidateJob(PathBuf),
    ExtractQuarantine {
        tar_path: PathBuf,
        dest_dir: PathBuf,
    },
    ReconcileOrphans(PathBuf),
    Serve {
        install_id: String,
        data_dir: PathBuf,
        pipe_name: Option<String>,
        manifest_sha256: Option<String>,
    },
}

fn next_flag_value<'a>(
    flag: &str,
    iter: &mut std::slice::Iter<'a, String>,
) -> Result<&'a str, String> {
    let Some(val) = iter.next() else {
        return Err(format!("{flag} requires a value"));
    };
    if val.is_empty() || val.starts_with("--") {
        return Err(format!("{flag} requires a non-flag value, got `{val}`"));
    }
    Ok(val.as_str())
}

fn parse_cli_args(args: &[String]) -> Result<CliMode, String> {
    let Some(mode) = args.first().map(String::as_str) else {
        return Err(USAGE.to_owned());
    };
    match mode {
        "--probe-json" => {
            if args.len() != 1 {
                return Err("--probe-json does not accept extra arguments".to_owned());
            }
            Ok(CliMode::ProbeJson)
        }
        "--validate-manifest" => {
            if args.len() != 2 {
                return Err("--validate-manifest requires exactly one <path>".to_owned());
            }
            let path = args
                .get(1)
                .ok_or_else(|| "--validate-manifest requires <path>".to_owned())?;
            if path.is_empty() || path.starts_with("--") {
                return Err(format!("--validate-manifest requires <path>, got `{path}`"));
            }
            Ok(CliMode::ValidateManifest(PathBuf::from(path)))
        }
        "--plan-drain" => {
            if args.len() != 2 {
                return Err("--plan-drain requires exactly one <path>".to_owned());
            }
            let path = args
                .get(1)
                .ok_or_else(|| "--plan-drain requires <path>".to_owned())?;
            if path.is_empty() || path.starts_with("--") {
                return Err(format!("--plan-drain requires <path>, got `{path}`"));
            }
            Ok(CliMode::PlanDrain(PathBuf::from(path)))
        }
        "--validate-job" => {
            if args.len() != 2 {
                return Err("--validate-job requires exactly one <json-path>".to_owned());
            }
            let path = args
                .get(1)
                .ok_or_else(|| "--validate-job requires <json-path>".to_owned())?;
            if path.is_empty() || path.starts_with("--") {
                return Err(format!("--validate-job requires <json-path>, got `{path}`"));
            }
            Ok(CliMode::ValidateJob(PathBuf::from(path)))
        }
        "--extract-quarantine" => {
            if args.len() != 3 {
                return Err(
                    "--extract-quarantine requires exactly <tar-path> <dest-dir>".to_owned(),
                );
            }
            let tar_path = args
                .get(1)
                .ok_or_else(|| "--extract-quarantine requires <tar-path>".to_owned())?;
            let dest_dir = args
                .get(2)
                .ok_or_else(|| "--extract-quarantine requires <dest-dir>".to_owned())?;
            if tar_path.is_empty() || tar_path.starts_with("--") {
                return Err(format!(
                    "--extract-quarantine requires <tar-path>, got `{tar_path}`"
                ));
            }
            if dest_dir.is_empty() || dest_dir.starts_with("--") {
                return Err(format!(
                    "--extract-quarantine requires <dest-dir>, got `{dest_dir}`"
                ));
            }
            Ok(CliMode::ExtractQuarantine {
                tar_path: PathBuf::from(tar_path),
                dest_dir: PathBuf::from(dest_dir),
            })
        }
        "--reconcile-orphans" => {
            if args.len() != 2 {
                return Err("--reconcile-orphans requires exactly one <staging-dir>".to_owned());
            }
            let path = args
                .get(1)
                .ok_or_else(|| "--reconcile-orphans requires <staging-dir>".to_owned())?;
            if path.is_empty() || path.starts_with("--") {
                return Err(format!(
                    "--reconcile-orphans requires <staging-dir>, got `{path}`"
                ));
            }
            Ok(CliMode::ReconcileOrphans(PathBuf::from(path)))
        }
        "--serve" => parse_serve_args(args.get(1..).unwrap_or(&[])),
        _ => Err(
            "unknown mode; expected --probe-json, --validate-manifest, --plan-drain, --validate-job, --extract-quarantine, --reconcile-orphans, or --serve"
                .to_owned(),
        ),
    }
}

fn parse_serve_args(rest: &[String]) -> Result<CliMode, String> {
    let mut install_id: Option<String> = None;
    let mut data_dir: Option<PathBuf> = None;
    let mut pipe_name: Option<String> = None;
    let mut manifest_sha256: Option<String> = None;

    let mut iter = rest.iter();
    while let Some(flag) = iter.next() {
        match flag.as_str() {
            "--install-id" => {
                if install_id.is_some() {
                    return Err("duplicate --install-id flag".to_owned());
                }
                install_id = Some(next_flag_value("--install-id", &mut iter)?.to_owned());
            }
            "--data-dir" => {
                if data_dir.is_some() {
                    return Err("duplicate --data-dir flag".to_owned());
                }
                data_dir = Some(PathBuf::from(next_flag_value("--data-dir", &mut iter)?));
            }
            "--pipe-name" => {
                if pipe_name.is_some() {
                    return Err("duplicate --pipe-name flag".to_owned());
                }
                let name = next_flag_value("--pipe-name", &mut iter)?;
                let Some(suffix) = name.strip_prefix(PIPE_PREFIX) else {
                    return Err(format!(
                        "--pipe-name must start with {PIPE_PREFIX}, got `{name}`"
                    ));
                };
                if !is_valid_installation_id(suffix) {
                    return Err(format!(
                        "--pipe-name suffix must be a valid installation_id, got `{name}`"
                    ));
                }
                pipe_name = Some(name.to_owned());
            }
            "--manifest-sha256" => {
                if manifest_sha256.is_some() {
                    return Err("duplicate --manifest-sha256 flag".to_owned());
                }
                let digest = next_flag_value("--manifest-sha256", &mut iter)?;
                if !is_valid_sha256_hex(digest) {
                    return Err("--manifest-sha256 must be 64 lowercase hex characters".to_owned());
                }
                manifest_sha256 = Some(digest.to_owned());
            }
            other => {
                return Err(format!("unknown argument: {other}"));
            }
        }
    }

    let (Some(id), Some(dir)) = (install_id, data_dir) else {
        return Err("--serve requires --install-id <id> and --data-dir <dir>".to_owned());
    };
    Ok(CliMode::Serve {
        install_id: id,
        data_dir: dir,
        pipe_name,
        manifest_sha256,
    })
}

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
    let _ = harden_dll_search_path();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mode = match parse_cli_args(&args) {
        Ok(m) => m,
        Err(err) => {
            eprintln!("{err}");
            return ExitCode::from(2);
        }
    };

    match mode {
        CliMode::ProbeJson => {
            let probe_dir = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
            let resp = run_probe_oneshot(&probe_dir);
            emit_json(serde_json::to_string_pretty(&resp), "probe response")
        }
        CliMode::ValidateManifest(path) => match validate_manifest_file(&path) {
            Ok(summary) => emit_json(serde_json::to_string_pretty(&summary), "manifest summary"),
            Err(err) => {
                eprintln!("manifest validation failed: {err}");
                ExitCode::FAILURE
            }
        },
        CliMode::PlanDrain(path) => match plan_drain_file(&path) {
            Ok(plan) => emit_json(serde_json::to_string_pretty(&plan), "drain plan"),
            Err(err) => {
                eprintln!("drain plan failed: {err}");
                ExitCode::FAILURE
            }
        },
        CliMode::ValidateJob(path) => match validate_job_file(&path) {
            Ok(descriptor) => {
                emit_json(serde_json::to_string_pretty(&descriptor), "job descriptor")
            }
            Err(err) => {
                eprintln!("job validation failed: {err}");
                ExitCode::FAILURE
            }
        },
        CliMode::ExtractQuarantine { tar_path, dest_dir } => {
            match extract_quarantine_file(&tar_path, &dest_dir) {
                Ok(receipt) => {
                    emit_json(serde_json::to_string_pretty(&receipt), "quarantine receipt")
                }
                Err(err) => {
                    eprintln!("quarantine extraction failed: {err}");
                    ExitCode::FAILURE
                }
            }
        }
        CliMode::ReconcileOrphans(path) => match reconcile_orphans_dir(&path) {
            Ok(report) => emit_json(
                serde_json::to_string_pretty(&report),
                "orphan reconciliation report",
            ),
            Err(err) => {
                eprintln!("orphan reconciliation failed: {err}");
                ExitCode::FAILURE
            }
        },
        CliMode::Serve {
            install_id,
            data_dir,
            pipe_name,
            manifest_sha256,
        } => {
            let mut config = SupervisorConfig::new(install_id, data_dir);
            if let Some(custom_pipe) = pipe_name {
                config.pipe_name = custom_pipe;
            }
            config.expected_manifest_sha256 = manifest_sha256;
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
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    fn s(items: &[&str]) -> Vec<String> {
        items.iter().map(|v| (*v).to_owned()).collect()
    }

    #[test]
    fn cli_arg_matrix_validates_strictly() {
        assert_eq!(
            parse_cli_args(&s(&["--probe-json"])),
            Ok(CliMode::ProbeJson)
        );
        assert!(parse_cli_args(&s(&["--probe-json", "extra"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-manifest"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-manifest", "a.json", "b.json"])).is_err());
        assert!(parse_cli_args(&s(&["--plan-drain", "a.json", "extra"])).is_err());
        assert!(parse_cli_args(&s(&["--plan-drain", "--serve"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-job"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-job", "a.json", "b.json"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-job", "--serve"])).is_err());
        assert!(parse_cli_args(&s(&["--extract-quarantine", "a.tar"])).is_err());
        assert!(parse_cli_args(&s(&["--extract-quarantine", "a.tar", "--bad"])).is_err());
        assert!(parse_cli_args(&s(&["--reconcile-orphans"])).is_err());
        assert!(parse_cli_args(&s(&["--reconcile-orphans", "dir1", "dir2"])).is_err());
        assert_eq!(
            parse_cli_args(&s(&["--validate-job", "job.json"])),
            Ok(CliMode::ValidateJob(PathBuf::from("job.json")))
        );
        assert_eq!(
            parse_cli_args(&s(&["--extract-quarantine", "a.tar", "dest"])),
            Ok(CliMode::ExtractQuarantine {
                tar_path: PathBuf::from("a.tar"),
                dest_dir: PathBuf::from("dest"),
            })
        );
        assert_eq!(
            parse_cli_args(&s(&["--reconcile-orphans", "staging"])),
            Ok(CliMode::ReconcileOrphans(PathBuf::from("staging")))
        );

        // Missing value / flag-as-value / trailing --pipe-name.
        assert!(parse_cli_args(&s(&["--serve", "--install-id", "--data-dir", r"C:\tmp"])).is_err());
        assert!(parse_cli_args(&s(&[
            "--serve",
            "--install-id",
            "inst-1",
            "--data-dir",
            r"C:\tmp",
            "--pipe-name"
        ]))
        .is_err());
        assert!(parse_cli_args(&s(&[
            "--serve",
            "--install-id",
            "inst-1",
            "--data-dir",
            r"C:\tmp",
            "--pipe-name",
            r"\\.\pipe\rogue-pipe"
        ]))
        .is_err());
        assert!(parse_cli_args(&s(&[
            "--serve",
            "--install-id",
            "inst-1",
            "--data-dir",
            r"C:\tmp",
            "--manifest-sha256",
            "NOTHEX"
        ]))
        .is_err());

        let valid_sha = "a".repeat(64);
        let parsed = parse_cli_args(&s(&[
            "--serve",
            "--install-id",
            "inst-1",
            "--data-dir",
            r"C:\tmp",
            "--pipe-name",
            r"\\.\pipe\thefactory-runtime-inst-1",
            "--manifest-sha256",
            &valid_sha,
        ]))
        .unwrap();
        assert_eq!(
            parsed,
            CliMode::Serve {
                install_id: "inst-1".to_owned(),
                data_dir: PathBuf::from(r"C:\tmp"),
                pipe_name: Some(r"\\.\pipe\thefactory-runtime-inst-1".to_owned()),
                manifest_sha256: Some(valid_sha),
            }
        );
    }

    #[test]
    fn rejects_invalid_pipe_name_suffixes() {
        for bad_pipe in [
            r"\\.\pipe\thefactory-runtime-../evil",
            r"\\.\pipe\thefactory-runtime-a\b",
            r"\\.\pipe\thefactory-runtime-bad id",
            r"\\.\pipe\thefactory-runtime-",
        ] {
            assert!(
                parse_cli_args(&s(&[
                    "--serve",
                    "--install-id",
                    "inst-1",
                    "--data-dir",
                    r"C:\tmp",
                    "--pipe-name",
                    bad_pipe
                ]))
                .is_err(),
                "expected rejection for `{bad_pipe}`"
            );
        }
    }
}
