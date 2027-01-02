//! PKI certificate policy and dual-CA rotation state evaluator (`GAP-21`).

use serde::{Deserialize, Serialize};
use thiserror::Error;

/// Required serial number byte length (128-bit positive CSPRNG integer).
pub const REQUIRED_SERIAL_BYTES: usize = 16;
/// Minimum allowed leaf certificate lifetime (days).
pub const MIN_LEAF_TTL_DAYS: u32 = 90;
/// Maximum allowed leaf certificate lifetime (days).
pub const MAX_LEAF_TTL_DAYS: u32 = 365;
/// Threshold (days remaining) below which dual-CA overlap rotation begins.
pub const ROTATION_OVERLAP_THRESHOLD_DAYS: u32 = 30;

/// Supported certificate key algorithm classifications.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum KeyAlgorithm {
    EcdsaP256,
    Rsa2048,
    Rsa4096,
    Ed25519,
    Other(String),
}

/// Extended Key Usage (EKU) OID labels.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ExtendedKeyUsage {
    ServerAuth,
    ClientAuth,
    CodeSigning,
    EmailProtection,
    Other(String),
}

/// Input parameters describing a leaf certificate and export request.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct CertPolicyInput {
    pub algorithm: KeyAlgorithm,
    pub serial_bytes: Vec<u8>,
    pub extended_key_usages: Vec<ExtendedKeyUsage>,
    pub total_ttl_days: u32,
    pub days_remaining: u32,
    pub root_ca_export_requested: bool,
}

/// Rotation state derived from remaining leaf validity.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum RotationState {
    Valid,
    DualCaOverlapRequired { days_remaining: u32 },
    Expired,
}

/// Outcome of evaluating a certificate against Phase 03 PKI policy.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct PkiEvaluation {
    pub rotation_state: RotationState,
    pub dual_ca_overlap_active: bool,
}

/// Policy violations rejected by [`evaluate_pki_policy`].
#[derive(Debug, Error, PartialEq, Eq)]
pub enum PkiPolicyError {
    #[error("Root CA private key export is strictly forbidden")]
    RootCaExportForbidden,
    #[error("unsupported key algorithm; ECDSA P-256 is required")]
    InvalidAlgorithm,
    #[error("serial number must be exactly {REQUIRED_SERIAL_BYTES} bytes, got {0}")]
    InvalidSerialLength(usize),
    #[error("serial number must be a positive ASN.1 integer (MSB must be 0)")]
    NonPositiveSerial,
    #[error("serial number must be non-zero CSPRNG output")]
    ZeroSerial,
    #[error("leaf certificate must include both serverAuth and clientAuth EKU")]
    MissingRequiredEku,
    #[error("leaf TTL ({0} days) must be within {MIN_LEAF_TTL_DAYS}..={MAX_LEAF_TTL_DAYS} days")]
    InvalidLeafTtl(u32),
    #[error("days_remaining ({remaining}) exceeds total_ttl_days ({total_ttl})")]
    RemainingExceedsTtl { remaining: u32, total_ttl: u32 },
    #[error("unexpected EKU on leaf certificate; only serverAuth and clientAuth are permitted")]
    UnexpectedEku,
}

/// Evaluates a leaf certificate against the `GAP-21` PKI policy and returns the
/// required rotation state.
///
/// # Errors
///
/// Returns [`PkiPolicyError`] if any mandatory security invariant is violated.
pub fn evaluate_pki_policy(input: &CertPolicyInput) -> Result<PkiEvaluation, PkiPolicyError> {
    if input.root_ca_export_requested {
        return Err(PkiPolicyError::RootCaExportForbidden);
    }
    if input.algorithm != KeyAlgorithm::EcdsaP256 {
        return Err(PkiPolicyError::InvalidAlgorithm);
    }
    if input.serial_bytes.len() != REQUIRED_SERIAL_BYTES {
        return Err(PkiPolicyError::InvalidSerialLength(
            input.serial_bytes.len(),
        ));
    }
    let Some(&msb) = input.serial_bytes.first() else {
        return Err(PkiPolicyError::InvalidSerialLength(0));
    };
    if msb & 0x80 != 0 {
        return Err(PkiPolicyError::NonPositiveSerial);
    }
    if input.serial_bytes.iter().all(|&b| b == 0) {
        return Err(PkiPolicyError::ZeroSerial);
    }

    let has_server_auth = input
        .extended_key_usages
        .contains(&ExtendedKeyUsage::ServerAuth);
    let has_client_auth = input
        .extended_key_usages
        .contains(&ExtendedKeyUsage::ClientAuth);
    if !(has_server_auth && has_client_auth) {
        return Err(PkiPolicyError::MissingRequiredEku);
    }
    if input.extended_key_usages.iter().any(|eku| {
        !matches!(
            eku,
            ExtendedKeyUsage::ServerAuth | ExtendedKeyUsage::ClientAuth
        )
    }) {
        return Err(PkiPolicyError::UnexpectedEku);
    }

    if !(MIN_LEAF_TTL_DAYS..=MAX_LEAF_TTL_DAYS).contains(&input.total_ttl_days) {
        return Err(PkiPolicyError::InvalidLeafTtl(input.total_ttl_days));
    }
    if input.days_remaining > input.total_ttl_days {
        return Err(PkiPolicyError::RemainingExceedsTtl {
            remaining: input.days_remaining,
            total_ttl: input.total_ttl_days,
        });
    }

    let (rotation_state, dual_ca_overlap_active) = if input.days_remaining == 0 {
        (RotationState::Expired, true)
    } else if input.days_remaining < ROTATION_OVERLAP_THRESHOLD_DAYS {
        (
            RotationState::DualCaOverlapRequired {
                days_remaining: input.days_remaining,
            },
            true,
        )
    } else {
        (RotationState::Valid, false)
    };

    Ok(PkiEvaluation {
        rotation_state,
        dual_ca_overlap_active,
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

    fn valid_input(days_remaining: u32) -> CertPolicyInput {
        let mut serial = vec![0x42u8; REQUIRED_SERIAL_BYTES];
        serial[0] = 0x1A; // MSB clear -> positive integer
        CertPolicyInput {
            algorithm: KeyAlgorithm::EcdsaP256,
            serial_bytes: serial,
            extended_key_usages: vec![ExtendedKeyUsage::ServerAuth, ExtendedKeyUsage::ClientAuth],
            total_ttl_days: 180,
            days_remaining,
            root_ca_export_requested: false,
        }
    }

    #[test]
    fn valid_cert_and_dual_ca_overlap_thresholds() {
        let ok = evaluate_pki_policy(&valid_input(45)).unwrap();
        assert_eq!(ok.rotation_state, RotationState::Valid);
        assert!(!ok.dual_ca_overlap_active);

        let rot = evaluate_pki_policy(&valid_input(29)).unwrap();
        assert_eq!(
            rot.rotation_state,
            RotationState::DualCaOverlapRequired { days_remaining: 29 }
        );
        assert!(rot.dual_ca_overlap_active);

        let exp = evaluate_pki_policy(&valid_input(0)).unwrap();
        assert_eq!(exp.rotation_state, RotationState::Expired);
        assert!(exp.dual_ca_overlap_active);
    }

    #[test]
    fn rejects_policy_violations() {
        let mut export = valid_input(90);
        export.root_ca_export_requested = true;
        assert_eq!(
            evaluate_pki_policy(&export),
            Err(PkiPolicyError::RootCaExportForbidden)
        );

        let mut algo = valid_input(90);
        algo.algorithm = KeyAlgorithm::Rsa2048;
        assert_eq!(
            evaluate_pki_policy(&algo),
            Err(PkiPolicyError::InvalidAlgorithm)
        );

        let mut neg_serial = valid_input(90);
        neg_serial.serial_bytes[0] = 0x80;
        assert_eq!(
            evaluate_pki_policy(&neg_serial),
            Err(PkiPolicyError::NonPositiveSerial)
        );

        let mut zero_serial = valid_input(90);
        zero_serial.serial_bytes = vec![0u8; REQUIRED_SERIAL_BYTES];
        assert_eq!(
            evaluate_pki_policy(&zero_serial),
            Err(PkiPolicyError::ZeroSerial)
        );

        let mut short_serial = valid_input(90);
        short_serial.serial_bytes = vec![0x01; 8];
        assert_eq!(
            evaluate_pki_policy(&short_serial),
            Err(PkiPolicyError::InvalidSerialLength(8))
        );

        let mut missing_eku = valid_input(90);
        missing_eku.extended_key_usages = vec![ExtendedKeyUsage::ServerAuth];
        assert_eq!(
            evaluate_pki_policy(&missing_eku),
            Err(PkiPolicyError::MissingRequiredEku)
        );

        let mut short_ttl = valid_input(60);
        short_ttl.total_ttl_days = 60;
        assert_eq!(
            evaluate_pki_policy(&short_ttl),
            Err(PkiPolicyError::InvalidLeafTtl(60))
        );

        let mut long_ttl = valid_input(400);
        long_ttl.total_ttl_days = 400;
        assert_eq!(
            evaluate_pki_policy(&long_ttl),
            Err(PkiPolicyError::InvalidLeafTtl(400))
        );

        let mut remaining_gt_ttl = valid_input(200);
        remaining_gt_ttl.total_ttl_days = 180;
        assert_eq!(
            evaluate_pki_policy(&remaining_gt_ttl),
            Err(PkiPolicyError::RemainingExceedsTtl {
                remaining: 200,
                total_ttl: 180,
            })
        );

        let mut extra_eku = valid_input(90);
        extra_eku
            .extended_key_usages
            .push(ExtendedKeyUsage::CodeSigning);
        assert_eq!(
            evaluate_pki_policy(&extra_eku),
            Err(PkiPolicyError::UnexpectedEku)
        );
    }
}
