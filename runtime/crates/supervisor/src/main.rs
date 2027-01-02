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
//! - `--validate-migration-state <json-path>`: validate a Phase 05 migration state checkpoint JSON file.
//! - `--check-workspace-fence <fence-path> <owner> <min-epoch>`: verify a v3/v4 workspace fencing lock permits a write.
//! - `--wrap-dek-dpapi <in-hex-file> <out-file>`: wrap a 32-byte hex DEK using current-user Windows DPAPI.
//! - `--unwrap-dek-dpapi <in-file> <out-hex-file>`: unwrap a current-user Windows DPAPI DEK blob to hex.
//! - `--serve --install-id <id> --data-dir <dir> [--pipe-name <name>] [--manifest-sha256 <hex>]`:
//!   detached single-owner IPC supervisor service.

use std::path::PathBuf;
use std::process::ExitCode;
use std::str::FromStr;

use runtime_core::{is_valid_installation_id, is_valid_sha256_hex, FenceOwner, PIPE_PREFIX};
use runtime_windows::harden_dll_search_path;
use supervisor::{
    check_workspace_fence_file, extract_quarantine_file, plan_drain_file, reconcile_orphans_dir,
    run_probe_oneshot, unwrap_dek_dpapi_file, validate_job_file, validate_manifest_file,
    validate_migration_state_file, wrap_dek_dpapi_file, SupervisorConfig, SupervisorService,
};

const USAGE: &str = "usage: thefactory-supervisor --probe-json | --validate-manifest <path> | --plan-drain <path> | --validate-job <json-path> | --extract-quarantine <tar-path> <dest-dir> | --reconcile-orphans <staging-dir> | --validate-migration-state <json-path> | --check-workspace-fence <fence-path> <owner> <min-epoch> | --wrap-dek-dpapi <in-hex-file> <out-file> | --unwrap-dek-dpapi <in-file> <out-hex-file> | --serve --install-id <id> --data-dir <dir> [--pipe-name <name>] [--manifest-sha256 <hex>]";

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
    ValidateMigrationState(PathBuf),
    CheckWorkspaceFence {
        fence_path: PathBuf,
        owner: FenceOwner,
        min_epoch: u64,
    },
    WrapDekDpapi {
        in_hex_path: PathBuf,
        out_path: PathBuf,
    },
    UnwrapDekDpapi {
        in_path: PathBuf,
        out_hex_path: PathBuf,
    },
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

fn parse_one_path_mode(
    args: &[String],
    flag: &str,
    label: &str,
    ctor: fn(PathBuf) -> CliMode,
) -> Result<CliMode, String> {
    if args.len() != 2 {
        return Err(format!("{flag} requires exactly one {label}"));
    }
    let path = require_non_flag_arg(args, 1, &format!("{flag} {label}"))?;
    Ok(ctor(PathBuf::from(path)))
}

fn parse_two_path_mode(
    args: &[String],
    flag: &str,
    first_label: &str,
    second_label: &str,
    ctor: fn(PathBuf, PathBuf) -> CliMode,
) -> Result<CliMode, String> {
    if args.len() != 3 {
        return Err(format!(
            "{flag} requires exactly {first_label} {second_label}"
        ));
    }
    let first = require_non_flag_arg(args, 1, &format!("{flag} {first_label}"))?;
    let second = require_non_flag_arg(args, 2, &format!("{flag} {second_label}"))?;
    Ok(ctor(PathBuf::from(first), PathBuf::from(second)))
}

fn parse_check_fence_args(args: &[String]) -> Result<CliMode, String> {
    if args.len() != 4 {
        return Err(
            "--check-workspace-fence requires exactly <fence-path> <owner> <min-epoch>".to_owned(),
        );
    }
    let fence_path = require_non_flag_arg(args, 1, "--check-workspace-fence <fence-path>")?;
    let owner_raw = require_non_flag_arg(args, 2, "--check-workspace-fence <owner>")?;
    let epoch_raw = require_non_flag_arg(args, 3, "--check-workspace-fence <min-epoch>")?;
    let owner = FenceOwner::from_str(owner_raw).map_err(|err| err.to_string())?;
    if !epoch_raw.bytes().all(|b| b.is_ascii_digit()) {
        return Err(format!(
            "--check-workspace-fence <min-epoch> must be an unsigned integer, got `{epoch_raw}`"
        ));
    }
    let min_epoch = epoch_raw.parse::<u64>().map_err(|_| {
        format!("--check-workspace-fence <min-epoch> must fit in u64, got `{epoch_raw}`")
    })?;
    Ok(CliMode::CheckWorkspaceFence {
        fence_path: PathBuf::from(fence_path),
        owner,
        min_epoch,
    })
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
            parse_one_path_mode(args, mode, "<path>", CliMode::ValidateManifest)
        }
        "--plan-drain" => parse_one_path_mode(args, mode, "<path>", CliMode::PlanDrain),
        "--validate-job" => parse_one_path_mode(args, mode, "<json-path>", CliMode::ValidateJob),
        "--extract-quarantine" => {
            parse_two_path_mode(args, mode, "<tar-path>", "<dest-dir>", |tar_path, dest_dir| {
                CliMode::ExtractQuarantine { tar_path, dest_dir }
            })
        }
        "--reconcile-orphans" => {
            parse_one_path_mode(args, mode, "<staging-dir>", CliMode::ReconcileOrphans)
        }
        "--validate-migration-state" => {
            parse_one_path_mode(args, mode, "<json-path>", CliMode::ValidateMigrationState)
        }
        "--check-workspace-fence" => parse_check_fence_args(args),
        "--wrap-dek-dpapi" => parse_two_path_mode(
            args,
            mode,
            "<in-hex-file>",
            "<out-file>",
            |in_hex_path, out_path| CliMode::WrapDekDpapi {
                in_hex_path,
                out_path,
            },
        ),
        "--unwrap-dek-dpapi" => parse_two_path_mode(
            args,
            mode,
            "<in-file>",
            "<out-hex-file>",
            |in_path, out_hex_path| CliMode::UnwrapDekDpapi {
                in_path,
                out_hex_path,
            },
        ),
        "--serve" => parse_serve_args(args.get(1..).unwrap_or(&[])),
        _ => Err(
            "unknown mode; expected --probe-json, --validate-manifest, --plan-drain, --validate-job, --extract-quarantine, --reconcile-orphans, --validate-migration-state, --check-workspace-fence, --wrap-dek-dpapi, --unwrap-dek-dpapi, or --serve"
                .to_owned(),
        ),
    }
}

fn require_non_flag_arg<'a>(
    args: &'a [String],
    idx: usize,
    label: &str,
) -> Result<&'a str, String> {
    let val = args
        .get(idx)
        .ok_or_else(|| format!("{label} is required"))?;
    if val.is_empty() || val.starts_with("--") {
        return Err(format!("{label} must be a non-flag value, got `{val}`"));
    }
    Ok(val.as_str())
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

fn emit_result(
    result: Result<Result<String, serde_json::Error>, supervisor::SupervisorError>,
    err_prefix: &str,
    label: &str,
) -> ExitCode {
    match result {
        Ok(serialized) => emit_json(serialized, label),
        Err(err) => {
            eprintln!("{err_prefix}: {err}");
            ExitCode::FAILURE
        }
    }
}

fn dispatch_dpapi_receipt(
    result: Result<usize, supervisor::SupervisorError>,
    operation: &str,
    err_prefix: &str,
    label: &str,
) -> ExitCode {
    match result {
        Ok(bytes_written) => {
            let receipt = serde_json::json!({
                "status": "ok",
                "operation": operation,
                "bytes_written": bytes_written,
            });
            emit_json(serde_json::to_string_pretty(&receipt), label)
        }
        Err(err) => {
            eprintln!("{err_prefix}: {err}");
            ExitCode::FAILURE
        }
    }
}

fn run_serve(
    install_id: String,
    data_dir: PathBuf,
    pipe_name: Option<String>,
    manifest_sha256: Option<String>,
) -> ExitCode {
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

fn collect_cli_args(
    raw: impl IntoIterator<Item = std::ffi::OsString>,
) -> Result<Vec<String>, String> {
    raw.into_iter()
        .enumerate()
        .map(|(idx, arg)| {
            arg.into_string()
                .map_err(|_| format!("CLI argument {idx} is not valid UTF-8"))
        })
        .collect()
}

fn main() -> ExitCode {
    let _ = harden_dll_search_path();
    let args = match collect_cli_args(std::env::args_os().skip(1)) {
        Ok(a) => a,
        Err(err) => {
            eprintln!("{err}");
            return ExitCode::from(2);
        }
    };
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
        CliMode::ValidateManifest(path) => emit_result(
            validate_manifest_file(&path).map(|v| serde_json::to_string_pretty(&v)),
            "manifest validation failed",
            "manifest summary",
        ),
        CliMode::PlanDrain(path) => emit_result(
            plan_drain_file(&path).map(|v| serde_json::to_string_pretty(&v)),
            "drain plan failed",
            "drain plan",
        ),
        CliMode::ValidateJob(path) => emit_result(
            validate_job_file(&path).map(|v| serde_json::to_string_pretty(&v)),
            "job validation failed",
            "job descriptor",
        ),
        CliMode::ExtractQuarantine { tar_path, dest_dir } => emit_result(
            extract_quarantine_file(&tar_path, &dest_dir).map(|v| serde_json::to_string_pretty(&v)),
            "quarantine extraction failed",
            "quarantine receipt",
        ),
        CliMode::ReconcileOrphans(path) => emit_result(
            reconcile_orphans_dir(&path).map(|v| serde_json::to_string_pretty(&v)),
            "orphan reconciliation failed",
            "orphan reconciliation report",
        ),
        CliMode::ValidateMigrationState(path) => emit_result(
            validate_migration_state_file(&path).map(|v| serde_json::to_string_pretty(&v)),
            "migration state validation failed",
            "migration state record",
        ),
        CliMode::CheckWorkspaceFence {
            fence_path,
            owner,
            min_epoch,
        } => emit_result(
            check_workspace_fence_file(&fence_path, owner, min_epoch).map(|lock| {
                serde_json::to_string_pretty(&serde_json::json!({
                    "allowed": true,
                    "workspace_id": lock.workspace_id,
                    "owner": lock.owner,
                    "cutover_epoch": lock.cutover_epoch,
                    "min_epoch": min_epoch,
                }))
            }),
            "workspace fence check failed",
            "workspace fence check result",
        ),
        CliMode::WrapDekDpapi {
            in_hex_path,
            out_path,
        } => dispatch_dpapi_receipt(
            wrap_dek_dpapi_file(&in_hex_path, &out_path),
            "wrap_dek_dpapi",
            "DPAPI DEK wrap failed",
            "DPAPI wrap receipt",
        ),
        CliMode::UnwrapDekDpapi {
            in_path,
            out_hex_path,
        } => dispatch_dpapi_receipt(
            unwrap_dek_dpapi_file(&in_path, &out_hex_path),
            "unwrap_dek_dpapi",
            "DPAPI DEK unwrap failed",
            "DPAPI unwrap receipt",
        ),
        CliMode::Serve {
            install_id,
            data_dir,
            pipe_name,
            manifest_sha256,
        } => run_serve(install_id, data_dir, pipe_name, manifest_sha256),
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
    fn phase5_cli_arg_matrix_validates_strictly() {
        assert_eq!(
            parse_cli_args(&s(&["--validate-migration-state", "state.json"])),
            Ok(CliMode::ValidateMigrationState(PathBuf::from("state.json")))
        );
        assert!(parse_cli_args(&s(&["--validate-migration-state"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-migration-state", "--bad"])).is_err());
        assert!(parse_cli_args(&s(&["--validate-migration-state", "a.json", "b.json"])).is_err());
        assert_eq!(
            parse_cli_args(&s(&["--check-workspace-fence", "fence.json", "v4", "3"])),
            Ok(CliMode::CheckWorkspaceFence {
                fence_path: PathBuf::from("fence.json"),
                owner: FenceOwner::V4,
                min_epoch: 3,
            })
        );
        assert!(parse_cli_args(&s(&["--check-workspace-fence", "fence.json", "v4"])).is_err());
        assert!(parse_cli_args(&s(&["--check-workspace-fence", "fence.json", "v5", "0"])).is_err());
        assert!(
            parse_cli_args(&s(&["--check-workspace-fence", "fence.json", "v3", "-1"])).is_err()
        );
        assert!(
            parse_cli_args(&s(&["--check-workspace-fence", "fence.json", "v3", "+1"])).is_err()
        );
        assert_eq!(
            parse_cli_args(&s(&["--wrap-dek-dpapi", "dek.hex", "dek.dpapi"])),
            Ok(CliMode::WrapDekDpapi {
                in_hex_path: PathBuf::from("dek.hex"),
                out_path: PathBuf::from("dek.dpapi"),
            })
        );
        assert!(parse_cli_args(&s(&["--wrap-dek-dpapi", "dek.hex"])).is_err());
        assert!(parse_cli_args(&s(&["--wrap-dek-dpapi", "dek.hex", "--out"])).is_err());
        assert_eq!(
            parse_cli_args(&s(&["--unwrap-dek-dpapi", "dek.dpapi", "dek.hex"])),
            Ok(CliMode::UnwrapDekDpapi {
                in_path: PathBuf::from("dek.dpapi"),
                out_hex_path: PathBuf::from("dek.hex"),
            })
        );
        assert!(parse_cli_args(&s(&["--unwrap-dek-dpapi", "dek.dpapi"])).is_err());
        assert!(parse_cli_args(&s(&["--unwrap-dek-dpapi", "--in", "dek.hex"])).is_err());
    }

    #[test]
    fn collect_cli_args_rejects_invalid_utf8_cleanly() {
        assert_eq!(
            collect_cli_args([std::ffi::OsString::from("--probe-json")]),
            Ok(vec!["--probe-json".to_owned()])
        );
        #[cfg(windows)]
        {
            use std::os::windows::ffi::OsStringExt;
            let invalid = std::ffi::OsString::from_wide(&[0xD800]);
            assert!(collect_cli_args([invalid]).is_err());
        }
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
