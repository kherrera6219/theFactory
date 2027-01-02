//! Native Win32 console/OS shutdown signal handler (`03.4`).
//!
//! Installs a `SetConsoleCtrlHandler` callback that marks a process-wide
//! `AtomicBool` on `CTRL_C_EVENT`, `CTRL_CLOSE_EVENT`, or
//! `CTRL_SHUTDOWN_EVENT` so the detached supervisor loop can exit gracefully.

use std::sync::atomic::{AtomicBool, Ordering};

use windows_sys::Win32::Foundation::BOOL;
use windows_sys::Win32::System::Console::{
    SetConsoleCtrlHandler, CTRL_CLOSE_EVENT, CTRL_C_EVENT, CTRL_SHUTDOWN_EVENT,
};

static SHUTDOWN_REQUESTED: AtomicBool = AtomicBool::new(false);

unsafe extern "system" fn console_ctrl_handler(ctrl_type: u32) -> BOOL {
    if matches!(
        ctrl_type,
        CTRL_C_EVENT | CTRL_CLOSE_EVENT | CTRL_SHUTDOWN_EVENT
    ) {
        SHUTDOWN_REQUESTED.store(true, Ordering::SeqCst);
        return 1;
    }
    0
}

/// Registers the process-wide Win32 console control handler for graceful shutdown.
///
/// Returns `true` if Windows accepted the handler registration.
#[must_use]
pub fn install_shutdown_handler() -> bool {
    // SAFETY: `console_ctrl_handler` matches `PHANDLER_ROUTINE`, only writes to
    // a lock-free static `AtomicBool`, performs no allocation, and is safe to
    // invoke from Windows' control-handler thread.
    unsafe { SetConsoleCtrlHandler(Some(console_ctrl_handler), 1) != 0 }
}

/// Returns `true` once a shutdown signal (`CTRL_C`, `CTRL_CLOSE`, or
/// `CTRL_SHUTDOWN`) has been received.
#[must_use]
pub fn is_shutdown_requested() -> bool {
    SHUTDOWN_REQUESTED.load(Ordering::SeqCst)
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn shutdown_handler_installs_and_reads_flag() {
        let installed = install_shutdown_handler();
        assert!(installed);
        let _ = is_shutdown_requested();
    }

    #[test]
    fn console_handler_ignores_unknown_event_codes() {
        // SAFETY: Direct unit test calling our signal-safe handler with an
        // unrecognized event code that does not mutate global state.
        let handled = unsafe { console_ctrl_handler(99) };
        assert_eq!(handled, 0);
    }
}
