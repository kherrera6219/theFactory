//! Loopback endpoint validation, Hyper-V excluded port-range parsing, and
//! stable-default-then-dynamic port allocation (`GAP-18`).

use thiserror::Error;

use crate::protocol::{ExcludedPortRange, RuntimeEndpoints};

/// Default API gateway port.
pub const DEFAULT_API_GATEWAY_PORT: u16 = 8100;
/// Default orchestrator port.
pub const DEFAULT_ORCHESTRATOR_PORT: u16 = 8101;
/// Default protocol bus port.
pub const DEFAULT_PROTOCOL_BUS_PORT: u16 = 8102;
/// Default embedded UI port.
pub const DEFAULT_EMBEDDED_UI_PORT: u16 = 47631;
/// Default live preview ephemeral base port.
pub const DEFAULT_LIVE_PREVIEW_BASE_PORT: u16 = 48000;

/// Errors returned by endpoint validation or port allocation.
#[derive(Debug, Error, PartialEq, Eq)]
pub enum EndpointError {
    #[error("non-loopback endpoint URL rejected: {0}")]
    NonLoopbackUrl(String),
    #[error("no available loopback port found starting near {preferred}")]
    PortConflict { preferred: u16 },
}

/// Validates that `url` is strictly an `http://127.0.0.1` or `https://127.0.0.1` loopback URL.
#[must_use]
pub fn validate_loopback_url(url: &str) -> bool {
    let rest = if let Some(r) = url.strip_prefix("http://127.0.0.1") {
        r
    } else if let Some(r) = url.strip_prefix("https://127.0.0.1") {
        r
    } else {
        return false;
    };
    if rest.is_empty() || rest.starts_with('/') {
        return true;
    }
    if let Some(after_colon) = rest.strip_prefix(':') {
        let port_str: String = after_colon
            .chars()
            .take_while(char::is_ascii_digit)
            .collect();
        if port_str.is_empty() || port_str.len() > 5 {
            return false;
        }
        if let Ok(port) = port_str.parse::<u16>() {
            if port == 0 {
                return false;
            }
            let remainder = after_colon.get(port_str.len()..).unwrap_or("");
            return remainder.is_empty() || remainder.starts_with('/');
        }
    }
    false
}

/// Validates every URL inside [`RuntimeEndpoints`] is bound to `127.0.0.1`.
///
/// # Errors
///
/// Returns [`EndpointError::NonLoopbackUrl`] on the first non-loopback URL.
pub fn validate_endpoints(endpoints: &RuntimeEndpoints) -> Result<(), EndpointError> {
    for url in [
        &endpoints.api_gateway_url,
        &endpoints.orchestrator_url,
        &endpoints.protocol_bus_url,
        &endpoints.embedded_ui_url,
        &endpoints.live_preview_ephemeral_base,
    ] {
        if !validate_loopback_url(url) {
            return Err(EndpointError::NonLoopbackUrl(url.clone()));
        }
    }
    Ok(())
}

/// Parses output from `netsh int ipv4 show excludedportrange tcp`.
///
/// Accepts both plain rows (`51152  51251`) and administered rows with a
/// trailing asterisk (`50000  50059  *`).
#[must_use]
pub fn parse_excluded_port_ranges(output: &str) -> Vec<ExcludedPortRange> {
    let mut ranges = Vec::new();
    for line in output.lines() {
        let mut parts = line.split_whitespace();
        let (Some(start_s), Some(end_s)) = (parts.next(), parts.next()) else {
            continue;
        };
        let extra = parts.next();
        if extra.is_some_and(|e| e != "*") || parts.next().is_some() {
            continue;
        }
        if let (Ok(start), Ok(end)) = (start_s.parse::<u16>(), end_s.parse::<u16>()) {
            if start >= 1 && end >= start {
                ranges.push(ExcludedPortRange { start, end });
            }
        }
    }
    ranges
}

/// Returns `true` if `port` lies inside any OS-excluded range.
#[must_use]
pub fn is_port_excluded(port: u16, excluded: &[ExcludedPortRange]) -> bool {
    excluded.iter().any(|r| port >= r.start && port <= r.end)
}

/// Allocates `preferred` if free and not excluded, otherwise scans forward
/// inside the unprivileged loopback port range (`1024..=65535`).
///
/// # Errors
///
/// Returns [`EndpointError::PortConflict`] if no candidate port satisfies the probe.
pub fn allocate_port<F>(
    preferred: u16,
    excluded: &[ExcludedPortRange],
    reserved: &[u16],
    mut is_available: F,
) -> Result<u16, EndpointError>
where
    F: FnMut(u16) -> bool,
{
    if preferred >= 1024
        && !is_port_excluded(preferred, excluded)
        && !reserved.contains(&preferred)
        && is_available(preferred)
    {
        return Ok(preferred);
    }

    // First try nearby ports above preferred, then wrap across 20000..=49999.
    let start = preferred.saturating_add(1).max(1024);
    for candidate in (start..=65535).chain(20_000..=49_999) {
        if !is_port_excluded(candidate, excluded)
            && !reserved.contains(&candidate)
            && is_available(candidate)
        {
            return Ok(candidate);
        }
    }
    Err(EndpointError::PortConflict { preferred })
}

/// Allocates all five loopback endpoints using stable defaults first, then
/// dynamic fallback avoiding OS-excluded and busy ports.
///
/// # Errors
///
/// Returns [`EndpointError`] if any port cannot be allocated or fails validation.
pub fn allocate_endpoints<F>(
    excluded: &[ExcludedPortRange],
    mut is_available: F,
) -> Result<RuntimeEndpoints, EndpointError>
where
    F: FnMut(u16) -> bool,
{
    let mut reserved = Vec::with_capacity(5);
    let gw = allocate_port(
        DEFAULT_API_GATEWAY_PORT,
        excluded,
        &reserved,
        &mut is_available,
    )?;
    reserved.push(gw);
    let orch = allocate_port(
        DEFAULT_ORCHESTRATOR_PORT,
        excluded,
        &reserved,
        &mut is_available,
    )?;
    reserved.push(orch);
    let bus = allocate_port(
        DEFAULT_PROTOCOL_BUS_PORT,
        excluded,
        &reserved,
        &mut is_available,
    )?;
    reserved.push(bus);
    let ui = allocate_port(
        DEFAULT_EMBEDDED_UI_PORT,
        excluded,
        &reserved,
        &mut is_available,
    )?;
    reserved.push(ui);
    let preview = allocate_port(
        DEFAULT_LIVE_PREVIEW_BASE_PORT,
        excluded,
        &reserved,
        &mut is_available,
    )?;

    let endpoints = RuntimeEndpoints {
        api_gateway_url: format!("http://127.0.0.1:{gw}"),
        orchestrator_url: format!("http://127.0.0.1:{orch}"),
        protocol_bus_url: format!("http://127.0.0.1:{bus}"),
        embedded_ui_url: format!("http://127.0.0.1:{ui}"),
        live_preview_ephemeral_base: format!("http://127.0.0.1:{preview}"),
    };
    validate_endpoints(&endpoints)?;
    Ok(endpoints)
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

    #[test]
    fn parses_real_netsh_output() {
        let sample = "\
Protocol tcp Port Exclusion Ranges

Start Port    End Port
----------    --------
      2869        2869
      8884        8884
     50000       50059     *
     51152       51251

* - Administered port exclusions.
";
        let ranges = parse_excluded_port_ranges(sample);
        assert_eq!(
            ranges,
            vec![
                ExcludedPortRange {
                    start: 2869,
                    end: 2869
                },
                ExcludedPortRange {
                    start: 8884,
                    end: 8884
                },
                ExcludedPortRange {
                    start: 50000,
                    end: 50059
                },
                ExcludedPortRange {
                    start: 51152,
                    end: 51251
                },
            ]
        );
    }

    #[test]
    fn loopback_validation_rejects_non_loopback() {
        assert!(validate_loopback_url("http://127.0.0.1:8100"));
        assert!(validate_loopback_url("https://127.0.0.1:8100/api"));
        assert!(!validate_loopback_url("http://0.0.0.0:8100"));
        assert!(!validate_loopback_url("http://localhost:8100"));
        assert!(!validate_loopback_url("http://127.0.0.1.evil.com:8100"));
        assert!(!validate_loopback_url("http://127.0.0.1:0"));
    }

    #[test]
    fn allocate_endpoints_skips_excluded_and_busy_ports() {
        let excluded = vec![ExcludedPortRange {
            start: 8100,
            end: 8101,
        }];
        let ep = allocate_endpoints(&excluded, |p| p != 47631).unwrap();
        assert_eq!(ep.api_gateway_url, "http://127.0.0.1:8102");
        assert_eq!(ep.orchestrator_url, "http://127.0.0.1:8103");
        assert_eq!(ep.protocol_bus_url, "http://127.0.0.1:8104");
        assert_eq!(ep.embedded_ui_url, "http://127.0.0.1:47632");
        assert_eq!(ep.live_preview_ephemeral_base, "http://127.0.0.1:48000");
        validate_endpoints(&ep).unwrap();
    }
}
