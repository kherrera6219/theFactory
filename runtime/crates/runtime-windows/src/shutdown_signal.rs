//! Native Win32 console/OS shutdown signal handler (`03.4`).
//!
//! Installs a `SetConsoleCtrlHandler` callback that marks a process-wide
//! `AtomicBool` on `CTRL_C_EVENT`, `CTRL_CLOSE_EVENT`, or
//! `CTRL_SHUTDOWN_EVENT` so the detached supervisor loop can exit gracefully.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Once;

use windows_sys::Win32::Foundation::BOOL;
use windows_sys::Win32::System::Console::{
    SetConsoleCtrlHandler, CTRL_CLOSE_EVENT, CTRL_C_EVENT, CTRL_SHUTDOWN_EVENT,
};

static SHUTDOWN_REQUESTED: AtomicBool = AtomicBool::new(false);
static HANDLER_REGISTERED: AtomicBool = AtomicBool::new(false);
static REGISTER_ONCE: Once = Once::new();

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

/// Registers the process-wide Win32 console control handler once for graceful shutdown.
///
/// Returns `true` if Windows accepted the handler registration.
#[must_use]
pub fn install_shutdown_handler() -> bool {
    REGISTER_ONCE.call_once(|| {
        // SAFETY: `console_ctrl_handler` matches `PHANDLER_ROUTINE`, only writes to
        // a lock-free static `AtomicBool`, performs no allocation, and is safe to
        // invoke from Windows' control-handler thread.
        let ok = unsafe { SetConsoleCtrlHandler(Some(console_ctrl_handler), 1) != 0 };
        HANDLER_REGISTERED.store(ok, Ordering::SeqCst);
    });
    HANDLER_REGISTERED.load(Ordering::SeqCst)
}

/// Clears the process-wide shutdown flag at the start of a new serve lifecycle.
pub fn reset_shutdown_flag() {
    SHUTDOWN_REQUESTED.store(false, Ordering::SeqCst);
}

/// Requests graceful shutdown of the active supervisor loop.
pub fn request_shutdown() {
    SHUTDOWN_REQUESTED.store(true, Ordering::SeqCst);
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
    fn shutdown_handler_installs_once_and_resets_cleanly() {
        assert!(install_shutdown_handler());
        assert!(install_shutdown_handler());
        reset_shutdown_flag();
        assert!(!is_shutdown_requested());
        request_shutdown();
        assert!(is_shutdown_requested());
        reset_shutdown_flag();
        assert!(!is_shutdown_requested());
    }

    #[test]
    fn console_handler_ignores_unknown_event_codes() {
        // SAFETY: Direct unit test calling our signal-safe handler with an
        // unrecognized event code that does not mutate global state.
        let handled = unsafe { console_ctrl_handler(99) };
        assert_eq!(handled, 0);
    }
}
