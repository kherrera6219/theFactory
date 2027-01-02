//! Five-phase ordered shutdown drain planner totaling `<= 30_000 ms`
//! (`03.4`, `AUD-36`).

use std::collections::HashMap;

use serde::{Deserialize, Serialize};
use thiserror::Error;

use crate::protocol::TopologyProfile;
use crate::service_manifest::{validate_manifest, ManifestError, ServiceEntry, ServiceManifest};

/// Maximum total shutdown drain window across all five phases (milliseconds).
pub const TOTAL_SHUTDOWN_BUDGET_MS: u64 = 30_000;

/// Reserve window left for `SIGKILL` escalation inside a service's deadline.
const SIGKILL_RESERVE_MS: u64 = 200;

/// Canonical metadata for a single shutdown phase.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PhaseSpec {
    pub phase: u8,
    pub name: &'static str,
    pub description: &'static str,
    pub budget_ms: u64,
}

/// Ordered 5-phase shutdown schedule totaling exactly `30_000 ms`.
pub const CANONICAL_SHUTDOWN_PHASES: &[PhaseSpec; 5] = &[
    PhaseSpec {
        phase: 1,
        name: "api_intake_stop",
        description: "Return HTTP 503 with Retry-After: 5 and drain active API gateway/UI requests",
        budget_ms: 1_000,
    },
    PhaseSpec {
        phase: 2,
        name: "redis_intake_stop",
        description: "Stop Redis intake and pause PEL claiming across MCP and pod workers",
        budget_ms: 5_000,
    },
    PhaseSpec {
        phase: 3,
        name: "job_vm_drain_and_destroy",
        description: "Drain or cancel ephemeral Job VMs and destroy their scratch disks",
        budget_ms: 12_000,
    },
    PhaseSpec {
        phase: 4,
        name: "spend_audit_otel_flush",
        description: "Settle or mark ambiguous spend records and flush audit and OTEL buffers",
        budget_ms: 5_000,
    },
    PhaseSpec {
        phase: 5,
        name: "store_flush_and_shutdown",
        description: "Flush and cleanly shut down persistent stores and observability backends",
        budget_ms: 7_000,
    },
];

/// Per-service deterministic `SIGTERM` -> `SIGKILL` drain step.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DrainServiceStep {
    pub service_name: String,
    pub enabled: bool,
    pub signal_sequence: Vec<String>,
    pub sigterm_grace_ms: u64,
    pub sigkill_after_ms: u64,
}

/// Plan for one of the five ordered shutdown phases.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DrainPhasePlan {
    pub phase: u8,
    pub name: String,
    pub description: String,
    pub budget_ms: u64,
    pub cumulative_deadline_ms: u64,
    pub services: Vec<DrainServiceStep>,
}

/// Complete deterministic 5-phase drain schedule for a [`ServiceManifest`].
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DrainPlan {
    pub profile: TopologyProfile,
    pub total_budget_ms: u64,
    pub max_budget_ms: u64,
    pub retry_after_seconds: u64,
    pub phases: Vec<DrainPhasePlan>,
}

/// Errors emitted while constructing a [`DrainPlan`].
#[derive(Debug, Error, PartialEq, Eq)]
pub enum ShutdownPlanError {
    #[error("invalid manifest: {0}")]
    InvalidManifest(#[from] ManifestError),
    #[error(
        "service `{service}` shutdown_deadline_ms ({deadline_ms} ms) exceeds phase {phase} budget ({budget_ms} ms)"
    )]
    ServiceExceedsPhaseBudget {
        service: String,
        phase: u8,
        deadline_ms: u64,
        budget_ms: u64,
    },
    #[error(
        "service `{service}` (phase {service_phase}) depends on `{dependency}` (phase {dependency_phase}); dependent must stop at or before dependency"
    )]
    CrossPhaseDependencyOrder {
        service: String,
        service_phase: u8,
        dependency: String,
        dependency_phase: u8,
    },
    #[error(
        "phase {phase} critical-path serial shutdown ({critical_path_ms} ms) exceeds budget ({budget_ms} ms)"
    )]
    PhaseCriticalPathExceeded {
        phase: u8,
        critical_path_ms: u64,
        budget_ms: u64,
    },
    #[error("total shutdown budget ({total_ms} ms) exceeds maximum ({max_ms} ms)")]
    TotalBudgetExceeded { total_ms: u64, max_ms: u64 },
}

fn validate_cross_phase_order(
    manifest: &ServiceManifest,
    by_name: &HashMap<&str, &ServiceEntry>,
) -> Result<(), ShutdownPlanError> {
    for svc in &manifest.services {
        for dep_name in &svc.depends_on {
            if let Some(dep) = by_name.get(dep_name.as_str()) {
                if svc.shutdown_phase > dep.shutdown_phase {
                    return Err(ShutdownPlanError::CrossPhaseDependencyOrder {
                        service: svc.name.clone(),
                        service_phase: svc.shutdown_phase,
                        dependency: dep.name.clone(),
                        dependency_phase: dep.shutdown_phase,
                    });
                }
            }
        }
    }
    Ok(())
}

/// Validates per-service and intra-phase critical-path deadlines.
///
/// NOTE: Critical-path validation assumes parallel shutdown of independent
/// services within each phase (dependent chains stop sequentially, while
/// independent services run concurrently). Executors must NOT run all entries
/// in `DrainPhasePlan.services` sequentially if their summed deadlines exceed
/// `DrainPhasePlan.budget_ms`.
fn validate_phase_critical_path(
    spec: &PhaseSpec,
    startup_order: &[String],
    by_name: &HashMap<&str, &ServiceEntry>,
) -> Result<(), ShutdownPlanError> {
    let mut critical_path: HashMap<&str, u64> = HashMap::new();
    let mut max_chain_ms: u64 = 0;
    for name in startup_order {
        let Some(svc) = by_name.get(name.as_str()) else {
            continue;
        };
        if svc.shutdown_phase != spec.phase {
            continue;
        }
        if svc.shutdown_deadline_ms > spec.budget_ms {
            return Err(ShutdownPlanError::ServiceExceedsPhaseBudget {
                service: svc.name.clone(),
                phase: spec.phase,
                deadline_ms: svc.shutdown_deadline_ms,
                budget_ms: spec.budget_ms,
            });
        }
        let dep_max = svc
            .depends_on
            .iter()
            .filter_map(|d| critical_path.get(d.as_str()).copied())
            .max()
            .unwrap_or(0);
        let chain_ms = dep_max.saturating_add(svc.shutdown_deadline_ms);
        critical_path.insert(svc.name.as_str(), chain_ms);
        if chain_ms > max_chain_ms {
            max_chain_ms = chain_ms;
        }
    }
    if max_chain_ms > spec.budget_ms {
        return Err(ShutdownPlanError::PhaseCriticalPathExceeded {
            phase: spec.phase,
            critical_path_ms: max_chain_ms,
            budget_ms: spec.budget_ms,
        });
    }
    Ok(())
}

/// Builds a deterministic 5-phase `<= 30_000 ms` `SIGTERM` -> `SIGKILL` drain
/// plan from a [`ServiceManifest`].
///
/// Within each phase, services are ordered in reverse topological startup order
/// so dependents stop before their dependencies (for example, `pgbouncer` stops
/// before `postgres` in phase 5). Critical-path validation assumes independent
/// services within a phase are shut down in parallel.
///
/// # Errors
///
/// Returns [`ShutdownPlanError`] if the manifest fails validation, violates
/// cross-phase dependency ordering, or exceeds single-service or critical-path
/// phase budgets.
pub fn plan_ordered_drain(manifest: &ServiceManifest) -> Result<DrainPlan, ShutdownPlanError> {
    let summary = validate_manifest(manifest)?;

    let by_name: HashMap<&str, &ServiceEntry> = manifest
        .services
        .iter()
        .map(|s| (s.name.as_str(), s))
        .collect();

    // Enforce cross-phase ordering: dependents must stop at or before their dependencies.
    validate_cross_phase_order(manifest, &by_name)?;

    let mut phases = Vec::with_capacity(CANONICAL_SHUTDOWN_PHASES.len());
    let mut cumulative_deadline_ms: u64 = 0;

    for spec in CANONICAL_SHUTDOWN_PHASES {
        cumulative_deadline_ms = cumulative_deadline_ms.saturating_add(spec.budget_ms);
        validate_phase_critical_path(spec, &summary.startup_order, &by_name)?;

        let mut steps = Vec::new();
        for name in summary.startup_order.iter().rev() {
            let Some(svc) = by_name.get(name.as_str()) else {
                continue;
            };
            if svc.shutdown_phase != spec.phase {
                continue;
            }
            let sigterm_grace_ms = svc
                .shutdown_deadline_ms
                .saturating_sub(SIGKILL_RESERVE_MS.min(svc.shutdown_deadline_ms / 2));
            steps.push(DrainServiceStep {
                service_name: svc.name.clone(),
                enabled: svc.enabled,
                signal_sequence: vec!["SIGTERM".to_owned(), "SIGKILL".to_owned()],
                sigterm_grace_ms,
                sigkill_after_ms: svc.shutdown_deadline_ms,
            });
        }

        phases.push(DrainPhasePlan {
            phase: spec.phase,
            name: spec.name.to_owned(),
            description: spec.description.to_owned(),
            budget_ms: spec.budget_ms,
            cumulative_deadline_ms,
            services: steps,
        });
    }

    if cumulative_deadline_ms > TOTAL_SHUTDOWN_BUDGET_MS {
        return Err(ShutdownPlanError::TotalBudgetExceeded {
            total_ms: cumulative_deadline_ms,
            max_ms: TOTAL_SHUTDOWN_BUDGET_MS,
        });
    }

    Ok(DrainPlan {
        profile: manifest.profile,
        total_budget_ms: cumulative_deadline_ms,
        max_budget_ms: TOTAL_SHUTDOWN_BUDGET_MS,
        retry_after_seconds: 5,
        phases,
    })
}

#[cfg(test)]
#[allow(
    clippy::unwrap_used,
    clippy::expect_used,
    clippy::panic,
    clippy::indexing_slicing
)]
mod tests {
    use super::*;
    use crate::service_manifest::{
        CgroupLimits, ExcludedServiceDisposition, HealthCheckSpec, HealthCheckType,
        HermeticBuildMetadata, RestartPolicy, RetiredOrHostService, ServiceTier,
        PID1_SUPERVISOR_S6,
    };

    fn mk_svc(name: &str, phase: u8, deadline_ms: u64, deps: &[&str]) -> ServiceEntry {
        ServiceEntry {
            name: name.to_owned(),
            tier: ServiceTier::Data,
            executable: format!("/opt/thefactory/bin/{name}"),
            args: vec![],
            version: "1.0.0".to_owned(),
            digest_sha256: "a".repeat(64),
            user: "thefactory".to_owned(),
            group: "thefactory".to_owned(),
            working_dir: "/opt/thefactory".to_owned(),
            data_dir: format!("/var/lib/thefactory/{name}"),
            depends_on: deps.iter().map(|s| (*s).to_owned()).collect(),
            health_check: HealthCheckSpec {
                kind: HealthCheckType::Tcp,
                target: "127.0.0.1:5432".to_owned(),
                interval_ms: 2_000,
                timeout_ms: 500,
                retries: 3,
            },
            cgroup: CgroupLimits {
                memory_max_mb: 256,
                memory_swap_max_bytes: 0,
            },
            restart_policy: RestartPolicy {
                max_restarts: 3,
                window_seconds: 300,
                backoff_ms: 1_000,
            },
            shutdown_phase: phase,
            shutdown_deadline_ms: deadline_ms,
            loopback_only: true,
            enabled: true,
            migration_owner: false,
            scheduler_owner: false,
            env_allowlist: vec![],
        }
    }

    fn mk_manifest() -> ServiceManifest {
        let mut orch = mk_svc("orchestrator", 4, 4_000, &["pgbouncer"]);
        orch.migration_owner = true;
        orch.scheduler_owner = true;
        ServiceManifest {
            profile: TopologyProfile::CompanyLite,
            pid1_supervisor: PID1_SUPERVISOR_S6.to_owned(),
            kernel_and_pid1_overhead_mb: 512,
            headroom_buffer_mb: 192,
            vm_memory_cap_mb: 2_000,
            hard_max_vm_memory_mb: 6_144,
            hermetic_build: HermeticBuildMetadata {
                source_date_epoch: 1_735_689_600,
                normalized_uid_gid: "0:0".to_owned(),
                fixed_fs_uuid: "00000000-0000-4000-8000-000000000001".to_owned(),
                double_build_sha256_verified: true,
                build_a_sha256: "b".repeat(64),
                build_b_sha256: "b".repeat(64),
            },
            retired_or_host_services: vec![RetiredOrHostService {
                name: "docker-proxy".to_owned(),
                disposition: ExcludedServiceDisposition::Retired,
                memory_mb: 0,
                reason: "retired".to_owned(),
            }],
            services: vec![
                mk_svc("api-gateway", 1, 900, &["orchestrator"]),
                mk_svc("pod-a-worker", 2, 4_000, &["orchestrator"]),
                orch,
                mk_svc("pgbouncer", 5, 1_500, &["postgres"]),
                mk_svc("postgres", 5, 4_000, &[]),
            ],
        }
    }

    #[test]
    fn canonical_phases_sum_to_30_seconds_and_reverse_deps() {
        let plan = plan_ordered_drain(&mk_manifest()).unwrap();
        assert_eq!(plan.total_budget_ms, 30_000);
        assert_eq!(plan.max_budget_ms, 30_000);
        assert_eq!(plan.retry_after_seconds, 5);
        assert_eq!(plan.phases.len(), 5);
        assert_eq!(plan.phases[0].budget_ms, 1_000);
        assert_eq!(plan.phases[1].budget_ms, 5_000);
        assert_eq!(plan.phases[2].budget_ms, 12_000);
        assert_eq!(plan.phases[2].services.len(), 0);
        assert_eq!(plan.phases[3].budget_ms, 5_000);
        assert_eq!(plan.phases[4].budget_ms, 7_000);

        let p5_names: Vec<&str> = plan.phases[4]
            .services
            .iter()
            .map(|s| s.service_name.as_str())
            .collect();
        assert_eq!(p5_names, vec!["pgbouncer", "postgres"]);
        assert_eq!(
            plan.phases[0].services[0].signal_sequence,
            vec!["SIGTERM", "SIGKILL"]
        );
        assert!(plan.phases[0].services[0].sigterm_grace_ms < 900);
    }

    #[test]
    fn rejects_service_deadline_exceeding_phase_budget() {
        let mut m = mk_manifest();
        m.services[0].shutdown_deadline_ms = 1_500; // exceeds phase 1's 1_000 ms
        assert!(matches!(
            plan_ordered_drain(&m),
            Err(ShutdownPlanError::ServiceExceedsPhaseBudget {
                phase: 1,
                deadline_ms: 1_500,
                budget_ms: 1_000,
                ..
            })
        ));
    }

    #[test]
    fn rejects_cross_phase_dependency_order_violation() {
        let mut m = mk_manifest();
        // orchestrator (phase 4) depends on pgbouncer (phase 5) -> bump pgbouncer to phase 2
        m.services[3].shutdown_phase = 2;
        assert!(matches!(
            plan_ordered_drain(&m),
            Err(ShutdownPlanError::CrossPhaseDependencyOrder {
                service_phase: 4,
                dependency_phase: 2,
                ..
            })
        ));
    }

    #[test]
    fn rejects_intra_phase_critical_path_exceeding_budget() {
        let mut m = mk_manifest();
        // pgbouncer (4000 ms) + postgres (4000 ms) in phase 5 = 8000 ms > 7000 ms budget
        m.services[3].shutdown_deadline_ms = 4_000;
        assert!(matches!(
            plan_ordered_drain(&m),
            Err(ShutdownPlanError::PhaseCriticalPathExceeded {
                phase: 5,
                critical_path_ms: 8_000,
                budget_ms: 7_000,
            })
        ));
    }
}
