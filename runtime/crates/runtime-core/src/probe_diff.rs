//! Strangler-Fig shadow-mode probe comparator (`02.3`, `AUD-40`).
//!
//! Compares a Rust [`ProbeSnapshot`] against a recorded TypeScript probe
//! summary so parity can be verified with zero unexplained diffs.

use serde::{Deserialize, Serialize};

use crate::protocol::ProbeSnapshot;

/// Subset of fields emitted by the legacy TypeScript host probe.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct TsProbeSummary {
    pub os_caption: String,
    pub arch: String,
    pub is_admin: bool,
    pub whpx_available: bool,
    pub hcs_status: String,
    pub hyperv_wmi_status: String,
    pub recommended_backend: String,
    pub port_conflicts: Vec<u16>,
}

/// Classification of a single field difference between Rust and TS probes.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProbeDiffKind {
    Unexplained,
    ExpectedVbsFix,
}

/// A single field-level discrepancy between the Rust and TypeScript probes.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct ProbeDiff {
    pub field: String,
    pub rust_value: String,
    pub ts_value: String,
    pub kind: ProbeDiffKind,
}

/// Compares a native Rust [`ProbeSnapshot`] against a legacy [`TsProbeSummary`].
///
/// Under VBS/Hyper-V where WMI may report differently from `WHvGetCapability`,
/// a `whpx_available` flip from `false` (TS) to `true` (Rust) is tagged as
/// [`ProbeDiffKind::ExpectedVbsFix`] rather than unexplained.
#[must_use]
pub fn compare_probes(rust: &ProbeSnapshot, ts: &TsProbeSummary) -> Vec<ProbeDiff> {
    let mut diffs = Vec::new();
    push_diff(&mut diffs, "arch", &rust.arch, &ts.arch);
    push_diff(
        &mut diffs,
        "is_admin",
        &rust.is_admin.to_string(),
        &ts.is_admin.to_string(),
    );
    if rust.whpx_available != ts.whpx_available {
        let kind = if rust.whpx_available && !ts.whpx_available {
            ProbeDiffKind::ExpectedVbsFix
        } else {
            ProbeDiffKind::Unexplained
        };
        diffs.push(ProbeDiff {
            field: "whpx_available".to_owned(),
            rust_value: rust.whpx_available.to_string(),
            ts_value: ts.whpx_available.to_string(),
            kind,
        });
    }
    push_diff(&mut diffs, "hcs_status", &rust.hcs_status, &ts.hcs_status);
    push_diff(
        &mut diffs,
        "hyperv_wmi_status",
        &rust.hyperv_wmi_status,
        &ts.hyperv_wmi_status,
    );
    push_diff(
        &mut diffs,
        "recommended_backend",
        &rust.recommended_backend,
        &ts.recommended_backend,
    );

    let mut rust_ports = rust.port_conflicts.clone();
    rust_ports.sort_unstable();
    let mut ts_ports = ts.port_conflicts.clone();
    ts_ports.sort_unstable();
    if rust_ports != ts_ports {
        diffs.push(ProbeDiff {
            field: "port_conflicts".to_owned(),
            rust_value: format!("{rust_ports:?}"),
            ts_value: format!("{ts_ports:?}"),
            kind: ProbeDiffKind::Unexplained,
        });
    }
    diffs
}

fn push_diff(diffs: &mut Vec<ProbeDiff>, field: &str, rust_val: &str, ts_val: &str) {
    if rust_val != ts_val {
        diffs.push(ProbeDiff {
            field: field.to_owned(),
            rust_value: rust_val.to_owned(),
            ts_value: ts_val.to_owned(),
            kind: ProbeDiffKind::Unexplained,
        });
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    fn sample_rust() -> ProbeSnapshot {
        ProbeSnapshot {
            os_caption: "Microsoft Windows 11".to_owned(),
            arch: "x86_64".to_owned(),
            is_admin: false,
            whpx_available: true,
            hcs_status: "available".to_owned(),
            hyperv_wmi_status: "unavailable".to_owned(),
            recommended_backend: "whpx".to_owned(),
            free_ram_mb: 16384.0,
            free_disk_gb: 120.0,
            port_conflicts: vec![8100],
            excluded_port_ranges: vec![],
        }
    }

    #[test]
    fn identical_probe_reports_zero_diffs() {
        let rust = sample_rust();
        let ts = TsProbeSummary {
            os_caption: rust.os_caption.clone(),
            arch: rust.arch.clone(),
            is_admin: rust.is_admin,
            whpx_available: rust.whpx_available,
            hcs_status: rust.hcs_status.clone(),
            hyperv_wmi_status: rust.hyperv_wmi_status.clone(),
            recommended_backend: rust.recommended_backend.clone(),
            port_conflicts: rust.port_conflicts.clone(),
        };
        assert_eq!(compare_probes(&rust, &ts), []);
    }

    #[test]
    fn tags_vbs_whpx_improvement_and_flags_other_diffs() {
        let rust = sample_rust();
        let ts = TsProbeSummary {
            os_caption: "Microsoft Windows 11".to_owned(),
            arch: "x86_64".to_owned(),
            is_admin: false,
            whpx_available: false,
            hcs_status: "available".to_owned(),
            hyperv_wmi_status: "unavailable".to_owned(),
            recommended_backend: "none".to_owned(),
            port_conflicts: vec![],
        };
        let diffs = compare_probes(&rust, &ts);
        assert_eq!(diffs.len(), 3);
        assert_eq!(diffs.first().unwrap().kind, ProbeDiffKind::ExpectedVbsFix);
        assert!(diffs
            .iter()
            .filter(|d| d.field != "whpx_available")
            .all(|d| d.kind == ProbeDiffKind::Unexplained));
    }
}
