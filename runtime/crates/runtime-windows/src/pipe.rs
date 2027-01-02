//! Native Win32 Named Pipe server and client with explicit SDDL ACLs (`AUD-03`).
//!
//! Server pipes are created with:
//! - `FILE_FLAG_FIRST_PIPE_INSTANCE | FILE_FLAG_OVERLAPPED`
//! - `PIPE_REJECT_REMOTE_CLIENTS`
//! - Explicit SDDL `D:P(A;;GA;;;SY)(A;;GRGW;;;<owner-user-SID>)`
//! - Per-connection caller verification via `GetNamedPipeClientProcessId`,
//!   `TOKEN_USER` SID equality, and `QueryFullProcessImageNameW`.

use std::io::{self, Read, Write};
use std::ptr;
use std::time::{Duration, Instant};

use runtime_core::PIPE_PREFIX;
use thiserror::Error;
use windows_sys::Win32::Foundation::{
    CloseHandle, GetLastError, LocalFree, ERROR_BROKEN_PIPE, ERROR_INSUFFICIENT_BUFFER,
    ERROR_IO_PENDING, ERROR_PIPE_BUSY, ERROR_PIPE_CONNECTED, ERROR_PIPE_NOT_CONNECTED,
    GENERIC_READ, GENERIC_WRITE, HANDLE, INVALID_HANDLE_VALUE, WAIT_OBJECT_0, WAIT_TIMEOUT,
};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, TokenUser, SECURITY_ATTRIBUTES, TOKEN_QUERY, TOKEN_USER,
};
use windows_sys::Win32::Storage::FileSystem::FlushFileBuffers;
use windows_sys::Win32::Storage::FileSystem::{
    CreateFileW, ReadFile, WriteFile, FILE_FLAG_FIRST_PIPE_INSTANCE, FILE_FLAG_OVERLAPPED,
    OPEN_EXISTING, PIPE_ACCESS_DUPLEX, SECURITY_IDENTIFICATION, SECURITY_SQOS_PRESENT,
};
use windows_sys::Win32::System::Pipes::{
    ConnectNamedPipe, CreateNamedPipeW, DisconnectNamedPipe, GetNamedPipeClientProcessId,
    GetNamedPipeServerProcessId, WaitNamedPipeW, PIPE_READMODE_BYTE, PIPE_REJECT_REMOTE_CLIENTS,
    PIPE_TYPE_BYTE, PIPE_WAIT,
};
use windows_sys::Win32::System::Threading::{
    CreateEventW, GetCurrentProcess, GetCurrentThreadId, OpenProcess, OpenProcessToken, OpenThread,
    QueryFullProcessImageNameW, WaitForSingleObject, INFINITE, PROCESS_QUERY_LIMITED_INFORMATION,
    THREAD_TERMINATE,
};
use windows_sys::Win32::System::IO::{
    CancelIoEx, CancelSynchronousIo, GetOverlappedResult, OVERLAPPED,
};

use crate::shutdown_signal::is_shutdown_requested;
use crate::to_wide_null;

const PIPE_BUFFER_BYTES: u32 = 65_536;
const PIPE_DEFAULT_TIMEOUT_MS: u32 = 5_000;
const PIPE_MAX_INSTANCES: u32 = 1;
const IO_POLL_SLICE_MS: u32 = 100;
const DEFAULT_IO_TIMEOUT: Duration = Duration::from_secs(30);
const DEFAULT_FLUSH_TIMEOUT: Duration = Duration::from_millis(500);
const FLUSH_CANCEL_RETRY_INTERVAL: Duration = Duration::from_millis(10);
const FLUSH_CANCEL_BUDGET: Duration = Duration::from_millis(500);
/// Well-known Windows `LocalSystem` SID.
pub const SYSTEM_SID: &str = "S-1-5-18";

/// Returns `true` if a named-pipe server SID matches the current user or `SYSTEM`.
#[must_use]
pub fn is_authorized_server_sid(server_sid: &str, current_user_sid: &str) -> bool {
    server_sid == current_user_sid || server_sid == SYSTEM_SID
}

/// Resolves the outcome of `WaitForSingleObject` for a pending `ConnectNamedPipe`.
///
/// Guarantees that on ANY non-`WAIT_OBJECT_0` result (including `WAIT_FAILED`),
/// the caller captures the last error immediately (on failure) and cancels +
/// drains the overlapped operation BEFORE closing the event or returning.
///
/// Returns `Ok(true)` when a client is connected, `Ok(false)` on clean timeout,
/// or `Err` on wait / `GetOverlappedResult` failure.
fn resolve_connect_wait(
    wait_res: u32,
    capture_wait_err: impl FnOnce() -> PipeError,
    cancel_and_drain: impl FnOnce() -> bool,
    get_completed_result: impl FnOnce() -> Result<(), PipeError>,
) -> Result<bool, PipeError> {
    if wait_res == WAIT_OBJECT_0 {
        get_completed_result()?;
        Ok(true)
    } else if wait_res == WAIT_TIMEOUT {
        // If the client connected right before CancelIoEx completed, keep the connection.
        Ok(cancel_and_drain())
    } else {
        // Capture GetLastError() BEFORE CancelIoEx/GetOverlappedResult overwrite it.
        let err = capture_wait_err();
        let _ = cancel_and_drain();
        Err(err)
    }
}

/// Cancels a pending overlapped operation and waits for completion so the stack
/// `OVERLAPPED` structure is never touched after returning.
///
/// Returns `true` if the operation actually completed successfully.
unsafe fn cancel_and_drain_overlapped(handle: HANDLE, overlapped: &OVERLAPPED) -> Option<usize> {
    // SAFETY: Caller guarantees `handle` and `overlapped` remain valid until return.
    unsafe {
        let _ = CancelIoEx(handle, overlapped);
        let mut transferred = 0u32;
        let done = GetOverlappedResult(handle, overlapped, &raw mut transferred, 1);
        (done != 0).then_some(transferred as usize)
    }
}

/// Errors returned by named-pipe setup, connection, and caller verification.
#[derive(Debug, Error)]
pub enum PipeError {
    #[error("unauthorized caller: {0}")]
    UnauthorizedCaller(String),
    #[error("pipe operation `{op}` failed with Win32 error {win32_error}")]
    Win32 { op: &'static str, win32_error: u32 },
    #[error("I/O error: {0}")]
    Io(#[from] io::Error),
}

/// Verified identity metadata for a connected named-pipe client process.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ClientIdentity {
    pub pid: u32,
    pub sid: String,
    pub image_path: String,
}

/// Computes the canonical pipe name for `installation_id`.
#[must_use]
pub fn pipe_name_for_install(installation_id: &str) -> String {
    format!("{PIPE_PREFIX}{installation_id}")
}

/// Builds the fail-closed SDDL protecting the named pipe.
#[must_use]
pub fn build_pipe_sddl(owner_user_sid: &str) -> String {
    format!("D:P(A;;GA;;;SY)(A;;GRGW;;;{owner_user_sid})")
}

/// Returns the string SID (`S-1-5-...`) of the current process token user.
///
/// # Errors
///
/// Returns [`PipeError::Win32`] if token inspection or SID conversion fails.
pub fn current_user_sid_string() -> Result<String, PipeError> {
    let mut token: HANDLE = ptr::null_mut();
    // SAFETY: `GetCurrentProcess` returns a pseudo-handle valid for this call;
    // `token` receives an owned token handle closed below.
    let ok = unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &raw mut token) };
    if ok == 0 {
        return Err(last_err("OpenProcessToken"));
    }
    let res = token_user_sid_string(token);
    // SAFETY: `token` is a valid handle returned by `OpenProcessToken`.
    unsafe {
        CloseHandle(token);
    }
    res
}

fn token_user_sid_string(token: HANDLE) -> Result<String, PipeError> {
    let mut needed: u32 = 0;
    // SAFETY: Probing required buffer size with null pointer is documented Win32 behavior.
    let _ = unsafe { GetTokenInformation(token, TokenUser, ptr::null_mut(), 0, &raw mut needed) };
    // SAFETY: Reads last error after buffer-size probe.
    let probe_err = unsafe { GetLastError() };
    if needed == 0 || (probe_err != ERROR_INSUFFICIENT_BUFFER && probe_err != 0) {
        return Err(PipeError::Win32 {
            op: "GetTokenInformation(size)",
            win32_error: probe_err,
        });
    }

    let mut buffer = vec![0u64; (needed as usize).div_ceil(8)];
    // SAFETY: `buffer` is 8-byte aligned and at least `needed` bytes long.
    let ok = unsafe {
        GetTokenInformation(
            token,
            TokenUser,
            buffer.as_mut_ptr().cast(),
            needed,
            &raw mut needed,
        )
    };
    if ok == 0 {
        return Err(last_err("GetTokenInformation(TokenUser)"));
    }

    // SAFETY: `GetTokenInformation(TokenUser)` initializes a `TOKEN_USER` at
    // the start of the aligned buffer.
    let token_user = unsafe { &*(buffer.as_ptr().cast::<TOKEN_USER>()) };
    let mut sid_str_ptr: *mut u16 = ptr::null_mut();
    // SAFETY: `token_user.User.Sid` is valid for the lifetime of `buffer`.
    let ok = unsafe { ConvertSidToStringSidW(token_user.User.Sid, &raw mut sid_str_ptr) };
    if ok == 0 || sid_str_ptr.is_null() {
        return Err(last_err("ConvertSidToStringSidW"));
    }

    let sid = wide_ptr_to_string(sid_str_ptr);
    // SAFETY: `sid_str_ptr` was allocated by `ConvertSidToStringSidW` and must
    // be released with `LocalFree`.
    unsafe {
        LocalFree(sid_str_ptr.cast());
    }
    Ok(sid)
}

fn wide_ptr_to_string(ptr: *const u16) -> String {
    let mut len = 0usize;
    // SAFETY: Win32 `ConvertSidToStringSidW` guarantees a null-terminated UTF-16 string.
    unsafe {
        while *ptr.add(len) != 0 {
            len += 1;
        }
        String::from_utf16_lossy(std::slice::from_raw_parts(ptr, len))
    }
}

fn query_process_image_path(process: HANDLE) -> String {
    let mut buf = vec![0u16; 1024];
    let mut size = u32::try_from(buf.len()).unwrap_or(1024);
    // SAFETY: `buf` is writable for `size` UTF-16 code units.
    let ok = unsafe { QueryFullProcessImageNameW(process, 0, buf.as_mut_ptr(), &raw mut size) };
    if ok == 0 {
        return String::new();
    }
    let len = usize::try_from(size).unwrap_or(0).min(buf.len());
    String::from_utf16_lossy(buf.get(..len).unwrap_or(&[]))
}

fn last_err(op: &'static str) -> PipeError {
    // SAFETY: Reads thread last-error code immediately after a failed Win32 call.
    let win32_error = unsafe { GetLastError() };
    PipeError::Win32 { op, win32_error }
}

/// Owned handle to a single-instance, user-SID ACL'd Windows named pipe server.
#[derive(Debug)]
pub struct PipeServer {
    handle: HANDLE,
    pipe_name: String,
    owner_sid: String,
}

// SAFETY: The named-pipe handle is uniquely owned and only accessed through `&self`/`&mut self`.
unsafe impl Send for PipeServer {}

impl PipeServer {
    /// Creates a new exclusive named-pipe server protected by an explicit SDDL
    /// granting access only to `SYSTEM` and the current user SID.
    ///
    /// Fails if another server instance already owns `pipe_name`
    /// (`FILE_FLAG_FIRST_PIPE_INSTANCE`).
    ///
    /// # Errors
    ///
    /// Returns [`PipeError::Win32`] if SID lookup, SDDL parsing, or pipe creation fails.
    pub fn bind(pipe_name: &str) -> Result<Self, PipeError> {
        let owner_sid = current_user_sid_string()?;
        let sddl = build_pipe_sddl(&owner_sid);
        let wide_sddl = to_wide_null(&sddl);
        let mut sd = ptr::null_mut();
        // SAFETY: `wide_sddl` is null-terminated; `sd` receives a `LocalAlloc`
        // security descriptor freed below after `CreateNamedPipeW` copies it.
        let ok = unsafe {
            ConvertStringSecurityDescriptorToSecurityDescriptorW(
                wide_sddl.as_ptr(),
                SDDL_REVISION_1,
                &raw mut sd,
                ptr::null_mut(),
            )
        };
        if ok == 0 || sd.is_null() {
            return Err(last_err(
                "ConvertStringSecurityDescriptorToSecurityDescriptorW",
            ));
        }

        let sa = SECURITY_ATTRIBUTES {
            nLength: u32::try_from(std::mem::size_of::<SECURITY_ATTRIBUTES>()).unwrap_or(0),
            lpSecurityDescriptor: sd,
            bInheritHandle: 0,
        };
        let wide_name = to_wide_null(pipe_name);
        // SAFETY: `wide_name` is null-terminated, `sa.lpSecurityDescriptor` is valid
        // for this call, and `FILE_FLAG_FIRST_PIPE_INSTANCE` enforces single ownership.
        let handle = unsafe {
            CreateNamedPipeW(
                wide_name.as_ptr(),
                PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE | FILE_FLAG_OVERLAPPED,
                PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
                PIPE_MAX_INSTANCES,
                PIPE_BUFFER_BYTES,
                PIPE_BUFFER_BYTES,
                PIPE_DEFAULT_TIMEOUT_MS,
                &raw const sa,
            )
        };
        // SAFETY: `sd` was allocated by `ConvertStringSecurityDescriptorToSecurityDescriptorW`.
        unsafe {
            LocalFree(sd);
        }
        if handle == INVALID_HANDLE_VALUE {
            return Err(last_err("CreateNamedPipeW"));
        }

        Ok(Self {
            handle,
            pipe_name: pipe_name.to_owned(),
            owner_sid,
        })
    }

    /// Returns the bound pipe name.
    #[must_use]
    pub fn pipe_name(&self) -> &str {
        &self.pipe_name
    }

    /// Returns the owning Windows user SID string.
    #[must_use]
    pub fn owner_sid(&self) -> &str {
        &self.owner_sid
    }

    /// Waits for a client connection (up to `timeout_ms`, or infinite if `None`),
    /// verifies the caller's PID/SID/image, and returns a borrowed [`PipeSession`].
    ///
    /// Returns `Ok(None)` if `timeout_ms` elapsed before a client connected.
    ///
    /// # Errors
    ///
    /// Returns [`PipeError::UnauthorizedCaller`] if the connected client's user
    /// SID does not match the server's owning user SID, or [`PipeError::Win32`].
    pub fn accept_verified(
        &mut self,
        timeout_ms: Option<u32>,
    ) -> Result<Option<(PipeSession<'_>, ClientIdentity)>, PipeError> {
        let event = create_manual_event()?;
        // SAFETY: `OVERLAPPED` is a plain C struct where all-zeros is the
        // documented initial state.
        let mut overlapped: OVERLAPPED = unsafe { std::mem::zeroed() };
        overlapped.hEvent = event;

        // SAFETY: `self.handle` is a valid overlapped named-pipe server handle
        // and `overlapped` remains pinned on this stack frame until completion.
        let connected = unsafe { ConnectNamedPipe(self.handle, &raw mut overlapped) };
        if connected == 0 {
            // SAFETY: Reads last error immediately after `ConnectNamedPipe`.
            let err = unsafe { GetLastError() };
            if err == ERROR_PIPE_CONNECTED {
                // Client connected between CreateNamedPipeW and ConnectNamedPipe.
            } else if err == ERROR_IO_PENDING {
                let wait_ms = timeout_ms.unwrap_or(INFINITE);
                // SAFETY: `event` is a valid event handle created above.
                let wait_res = unsafe { WaitForSingleObject(event, wait_ms) };
                let connected_res = resolve_connect_wait(
                    wait_res,
                    || last_err("WaitForSingleObject(ConnectNamedPipe)"),
                    || {
                        // SAFETY: `self.handle` and `overlapped` remain live until
                        // `cancel_and_drain_overlapped` returns.
                        unsafe { cancel_and_drain_overlapped(self.handle, &overlapped) }.is_some()
                    },
                    || {
                        let mut transferred = 0u32;
                        // SAFETY: Wait completed with `WAIT_OBJECT_0`; retrieving final result.
                        let res = unsafe {
                            GetOverlappedResult(
                                self.handle,
                                &raw const overlapped,
                                &raw mut transferred,
                                0,
                            )
                        };
                        if res == 0 {
                            Err(last_err("GetOverlappedResult(ConnectNamedPipe)"))
                        } else {
                            Ok(())
                        }
                    },
                );
                // SAFETY: Pending overlapped I/O is guaranteed complete/cancelled before closing.
                unsafe {
                    CloseHandle(event);
                }
                match connected_res {
                    Ok(true) => {
                        return self.finalize_verified_session();
                    }
                    Ok(false) => {
                        return Ok(None);
                    }
                    Err(e) => {
                        return Err(e);
                    }
                }
            } else {
                // SAFETY: Closing event owned by this function.
                unsafe {
                    CloseHandle(event);
                }
                return Err(PipeError::Win32 {
                    op: "ConnectNamedPipe",
                    win32_error: err,
                });
            }
        }
        // SAFETY: Closing event owned by this function.
        unsafe {
            CloseHandle(event);
        }

        self.finalize_verified_session()
    }

    fn finalize_verified_session(
        &mut self,
    ) -> Result<Option<(PipeSession<'_>, ClientIdentity)>, PipeError> {
        match self.verify_connected_client() {
            Ok(identity) => Ok(Some((
                PipeSession {
                    handle: self.handle,
                    io_timeout: DEFAULT_IO_TIMEOUT,
                    has_unflushed_write: false,
                    _marker: std::marker::PhantomData,
                },
                identity,
            ))),
            Err(err) => {
                // Fail closed: immediately disconnect unauthorized caller.
                // SAFETY: `self.handle` is a valid connected server pipe handle.
                unsafe {
                    DisconnectNamedPipe(self.handle);
                }
                Err(err)
            }
        }
    }

    fn verify_connected_client(&self) -> Result<ClientIdentity, PipeError> {
        let mut pid: u32 = 0;
        // SAFETY: `self.handle` is a valid connected server pipe handle.
        let ok = unsafe { GetNamedPipeClientProcessId(self.handle, &raw mut pid) };
        if ok == 0 || pid == 0 {
            return Err(PipeError::UnauthorizedCaller(
                "unable to query client PID".to_owned(),
            ));
        }

        // SAFETY: Opening caller process strictly for limited token inspection.
        let proc_handle = unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid) };
        if proc_handle.is_null() {
            return Err(PipeError::UnauthorizedCaller(
                "unable to inspect caller process".to_owned(),
            ));
        }

        let image_path = query_process_image_path(proc_handle);
        let mut token: HANDLE = ptr::null_mut();
        // SAFETY: `proc_handle` is a valid handle with `PROCESS_QUERY_LIMITED_INFORMATION`.
        let tok_ok = unsafe { OpenProcessToken(proc_handle, TOKEN_QUERY, &raw mut token) };
        // SAFETY: Closing `proc_handle` immediately after use.
        unsafe {
            CloseHandle(proc_handle);
        }
        if tok_ok == 0 {
            return Err(PipeError::UnauthorizedCaller(
                "unable to inspect caller token".to_owned(),
            ));
        }

        let sid_res = token_user_sid_string(token);
        // SAFETY: Closing `token` immediately after inspection.
        unsafe {
            CloseHandle(token);
        }
        let sid = sid_res.map_err(|_| {
            PipeError::UnauthorizedCaller("unable to extract caller SID".to_owned())
        })?;
        if sid != self.owner_sid {
            return Err(PipeError::UnauthorizedCaller(
                "caller user SID does not match runtime owner".to_owned(),
            ));
        }

        Ok(ClientIdentity {
            pid,
            sid,
            image_path,
        })
    }
}

impl Drop for PipeServer {
    fn drop(&mut self) {
        if self.handle != INVALID_HANDLE_VALUE && !self.handle.is_null() {
            // SAFETY: `self.handle` is uniquely owned and closed once on drop.
            unsafe {
                DisconnectNamedPipe(self.handle);
                CloseHandle(self.handle);
            }
            self.handle = INVALID_HANDLE_VALUE;
        }
    }
}

/// Active client session on a [`PipeServer`]. Automatically disconnects the
/// client on drop while keeping the single-instance server handle bound.
#[derive(Debug)]
pub struct PipeSession<'a> {
    handle: HANDLE,
    io_timeout: Duration,
    has_unflushed_write: bool,
    _marker: std::marker::PhantomData<&'a mut PipeServer>,
}

impl PipeSession<'_> {
    /// Overrides the bounded per-operation I/O timeout for this session.
    pub fn set_io_timeout(&mut self, timeout: Duration) {
        self.io_timeout = timeout;
    }
}

impl Read for PipeSession<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        read_overlapped(self.handle, buf, self.io_timeout, is_shutdown_requested)
    }
}

impl Write for PipeSession<'_> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        let n = write_overlapped(self.handle, buf, self.io_timeout, is_shutdown_requested)?;
        if n > 0 {
            self.has_unflushed_write = true;
        }
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> {
        // Keep `flush()` non-blocking; bounded drain runs once on disconnect
        // (in `Drop`) only when bytes were actually written.
        Ok(())
    }
}

/// Flushes a named-pipe handle with a strict upper bound so a normal client
/// always receives its final response (e.g. `Stop` / `PayloadTooLarge`) before
/// `DisconnectNamedPipe`, while a non-reading client can never wedge drop.
fn flush_pipe_bounded(handle: HANDLE, timeout: Duration) {
    let raw_handle = handle as usize;
    flush_pipe_bounded_inner(timeout, Duration::ZERO, move || {
        // SAFETY: `raw_handle` remains open until the worker exits or cancel finishes.
        unsafe {
            let _ = FlushFileBuffers(raw_handle as HANDLE);
        }
    });
}

fn flush_pipe_bounded_inner(
    timeout: Duration,
    pre_flush_delay: Duration,
    flush_op: impl FnOnce() + Send + 'static,
) -> bool {
    let (done_tx, done_rx) = std::sync::mpsc::channel::<()>();
    let (tid_tx, tid_rx) = std::sync::mpsc::channel::<u32>();
    let cancel_flag = std::sync::Arc::new(std::sync::atomic::AtomicBool::new(false));
    let worker_cancel = std::sync::Arc::clone(&cancel_flag);

    let spawn_res = std::thread::Builder::new()
        .name("pipe-flush".to_owned())
        .spawn(move || {
            // SAFETY: Retrieve this worker thread's Win32 ID for bounded cancellation.
            let tid = unsafe { GetCurrentThreadId() };
            let _ = tid_tx.send(tid);
            if !pre_flush_delay.is_zero() {
                std::thread::sleep(pre_flush_delay);
            }
            if worker_cancel.load(std::sync::atomic::Ordering::Acquire) {
                let _ = done_tx.send(());
                return;
            }
            flush_op();
            let _ = done_tx.send(());
        });

    let Ok(join) = spawn_res else {
        // Never panic/abort inside `Drop` on thread creation failure.
        return false;
    };

    let mut finished = done_rx.recv_timeout(timeout).is_ok();
    if !finished {
        // Timed out (non-reading client): signal cancellation and retry
        // `CancelSynchronousIo` in a bounded loop so a worker delayed between
        // `tid_tx.send(tid)` and `FlushFileBuffers` cannot deadlock drop.
        cancel_flag.store(true, std::sync::atomic::Ordering::Release);
        let cancel_deadline = Instant::now() + FLUSH_CANCEL_BUDGET;
        let tid = tid_rx.recv_timeout(Duration::from_millis(50)).ok();
        let th = tid.map_or(ptr::null_mut(), |thread_id| {
            // SAFETY: Open our own worker thread with `THREAD_TERMINATE`, which
            // is required by `CancelSynchronousIo`.
            unsafe { OpenThread(THREAD_TERMINATE, 0, thread_id) }
        });
        loop {
            if !th.is_null() {
                // SAFETY: `th` is valid; cancels blocking `FlushFileBuffers`.
                unsafe {
                    let _ = CancelSynchronousIo(th);
                }
            }
            match done_rx.recv_timeout(FLUSH_CANCEL_RETRY_INTERVAL) {
                Ok(()) | Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => {
                    finished = true;
                    break;
                }
                Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {
                    if Instant::now() >= cancel_deadline {
                        break;
                    }
                }
            }
        }
        if !th.is_null() {
            // SAFETY: `th` was returned by `OpenThread`.
            unsafe {
                CloseHandle(th);
            }
        }
    }
    if finished {
        let _ = join.join();
    }
    finished
}

impl Drop for PipeSession<'_> {
    fn drop(&mut self) {
        if self.has_unflushed_write {
            // Give a responsive client a bounded window to read the final
            // response before `DisconnectNamedPipe` discards unread buffer bytes.
            flush_pipe_bounded(self.handle, DEFAULT_FLUSH_TIMEOUT);
        }
        // SAFETY: Keep the server handle alive so `FILE_FLAG_FIRST_PIPE_INSTANCE`
        // continuously guards the pipe name.
        unsafe {
            DisconnectNamedPipe(self.handle);
        }
    }
}

/// Connected client end of a Windows named pipe.
#[derive(Debug)]
pub struct PipeConnection {
    handle: HANDLE,
}

// SAFETY: Uniquely owned Win32 pipe handle.
unsafe impl Send for PipeConnection {}

impl PipeConnection {
    /// Connects to an existing named pipe server at `pipe_name`, enforces
    /// `SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION`, and verifies that the
    /// server process token SID matches the current user or `SYSTEM`.
    ///
    /// Retries briefly via `WaitNamedPipeW` if the single-instance server is
    /// momentarily disconnecting the previous client (`ERROR_PIPE_BUSY`).
    ///
    /// # Errors
    ///
    /// Returns [`PipeError::UnauthorizedCaller`] if server SID verification fails,
    /// or [`PipeError::Win32`] if connection fails.
    pub fn connect(pipe_name: &str) -> Result<Self, PipeError> {
        let current_sid = current_user_sid_string()?;
        let wide_name = to_wide_null(pipe_name);
        let deadline = Instant::now() + Duration::from_secs(2);
        loop {
            // SAFETY: `wide_name` is null-terminated; opens existing local pipe
            // with overlapped I/O and identification-level SQOS (prevents rogue
            // server impersonation).
            let handle = unsafe {
                CreateFileW(
                    wide_name.as_ptr(),
                    GENERIC_READ | GENERIC_WRITE,
                    0,
                    ptr::null(),
                    OPEN_EXISTING,
                    FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION,
                    ptr::null_mut(),
                )
            };
            if handle != INVALID_HANDLE_VALUE {
                if let Err(err) = verify_pipe_server(handle, &current_sid) {
                    // SAFETY: Close untrusted pipe handle immediately.
                    unsafe {
                        CloseHandle(handle);
                    }
                    return Err(err);
                }
                return Ok(Self { handle });
            }
            // SAFETY: Reads thread last-error immediately after failed `CreateFileW`.
            let err = unsafe { GetLastError() };
            if err == ERROR_PIPE_BUSY && Instant::now() < deadline {
                // SAFETY: `wide_name` is null-terminated; waits up to 250ms for
                // the server instance to become available.
                unsafe {
                    let _ = WaitNamedPipeW(wide_name.as_ptr(), 250);
                }
                std::thread::sleep(Duration::from_millis(10));
                continue;
            }
            return Err(PipeError::Win32 {
                op: "CreateFileW(pipe client)",
                win32_error: err,
            });
        }
    }
}

fn verify_pipe_server(handle: HANDLE, current_user_sid: &str) -> Result<(), PipeError> {
    let mut pid: u32 = 0;
    // SAFETY: `handle` is a valid connected client pipe handle.
    let ok = unsafe { GetNamedPipeServerProcessId(handle, &raw mut pid) };
    if ok == 0 || pid == 0 {
        return Err(PipeError::UnauthorizedCaller(
            "unable to query pipe server PID".to_owned(),
        ));
    }

    // SAFETY: Opening server process strictly for limited token inspection.
    let proc_handle = unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, pid) };
    if proc_handle.is_null() {
        return Err(PipeError::UnauthorizedCaller(
            "unable to inspect pipe server process".to_owned(),
        ));
    }

    let mut token: HANDLE = ptr::null_mut();
    // SAFETY: `proc_handle` is valid with `PROCESS_QUERY_LIMITED_INFORMATION`.
    let tok_ok = unsafe { OpenProcessToken(proc_handle, TOKEN_QUERY, &raw mut token) };
    // SAFETY: Closing `proc_handle` immediately after use.
    unsafe {
        CloseHandle(proc_handle);
    }
    if tok_ok == 0 {
        return Err(PipeError::UnauthorizedCaller(
            "unable to inspect pipe server token".to_owned(),
        ));
    }

    let sid_res = token_user_sid_string(token);
    // SAFETY: Closing `token` immediately after inspection.
    unsafe {
        CloseHandle(token);
    }
    let server_sid = sid_res.map_err(|_| {
        PipeError::UnauthorizedCaller("unable to extract pipe server SID".to_owned())
    })?;
    if !is_authorized_server_sid(&server_sid, current_user_sid) {
        return Err(PipeError::UnauthorizedCaller(
            "pipe server user SID does not match current user or SYSTEM".to_owned(),
        ));
    }
    Ok(())
}

impl Read for PipeConnection {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        read_overlapped(self.handle, buf, DEFAULT_IO_TIMEOUT, || false)
    }
}

impl Write for PipeConnection {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        write_overlapped(self.handle, buf, DEFAULT_IO_TIMEOUT, || false)
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

impl Drop for PipeConnection {
    fn drop(&mut self) {
        if self.handle != INVALID_HANDLE_VALUE && !self.handle.is_null() {
            // SAFETY: `self.handle` is uniquely owned and closed once on drop.
            unsafe {
                CloseHandle(self.handle);
            }
            self.handle = INVALID_HANDLE_VALUE;
        }
    }
}

fn create_manual_event() -> Result<HANDLE, PipeError> {
    // SAFETY: Creates an unnamed, manual-reset, non-signaled event object.
    let event = unsafe { CreateEventW(ptr::null(), 1, 0, ptr::null()) };
    if event.is_null() {
        return Err(last_err("CreateEventW"));
    }
    Ok(event)
}

fn wait_overlapped_bounded(
    handle: HANDLE,
    event: HANDLE,
    overlapped: &OVERLAPPED,
    timeout: Duration,
    check_shutdown: impl Fn() -> bool,
) -> io::Result<usize> {
    let deadline = Instant::now() + timeout;
    loop {
        if check_shutdown() {
            // SAFETY: `handle` and `overlapped` stay valid until drained.
            if let Some(n) = unsafe { cancel_and_drain_overlapped(handle, overlapped) } {
                return Ok(n);
            }
            return Err(io::Error::new(
                io::ErrorKind::Interrupted,
                "pipe I/O interrupted by shutdown signal",
            ));
        }
        let now = Instant::now();
        if now >= deadline {
            // SAFETY: `handle` and `overlapped` stay valid until drained.
            if let Some(n) = unsafe { cancel_and_drain_overlapped(handle, overlapped) } {
                return Ok(n);
            }
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "pipe I/O timed out",
            ));
        }
        let remaining_ms = u32::try_from((deadline - now).as_millis()).unwrap_or(u32::MAX);
        let slice_ms = remaining_ms.clamp(1, IO_POLL_SLICE_MS);
        // SAFETY: `event` is a valid manual-reset event handle.
        let wait_res = unsafe { WaitForSingleObject(event, slice_ms) };
        if wait_res == WAIT_TIMEOUT {
            continue;
        }
        if wait_res != WAIT_OBJECT_0 {
            // Capture GetLastError BEFORE CancelIoEx overwrites it.
            // SAFETY: Reads thread last-error immediately after failed wait.
            let wait_err = unsafe { GetLastError() };
            // SAFETY: `handle` and `overlapped` stay valid until drained.
            let _ = unsafe { cancel_and_drain_overlapped(handle, overlapped) };
            return map_pipe_io_error(wait_err);
        }
        let mut transferred = 0u32;
        // SAFETY: Event signaled; retrieve final overlapped completion status.
        let done = unsafe { GetOverlappedResult(handle, overlapped, &raw mut transferred, 0) };
        if done != 0 {
            return Ok(transferred as usize);
        }
        // SAFETY: Reads last error immediately after `GetOverlappedResult`.
        let io_err = unsafe { GetLastError() };
        return map_pipe_io_error(io_err);
    }
}

fn read_overlapped(
    handle: HANDLE,
    buf: &mut [u8],
    timeout: Duration,
    check_shutdown: impl Fn() -> bool,
) -> io::Result<usize> {
    if buf.is_empty() {
        return Ok(0);
    }
    let event = create_manual_event().map_err(io::Error::other)?;
    // SAFETY: `OVERLAPPED` is a plain C struct where all-zeros is valid.
    let mut overlapped: OVERLAPPED = unsafe { std::mem::zeroed() };
    overlapped.hEvent = event;
    let len = u32::try_from(buf.len()).unwrap_or(u32::MAX);
    let mut read_bytes = 0u32;

    // SAFETY: `handle` is an overlapped pipe handle, `buf` is writable for `len`
    // bytes, and `overlapped` lives until `wait_overlapped_bounded` completes.
    let ok = unsafe {
        ReadFile(
            handle,
            buf.as_mut_ptr(),
            len,
            &raw mut read_bytes,
            &raw mut overlapped,
        )
    };
    let result = if ok != 0 {
        Ok(read_bytes as usize)
    } else {
        // SAFETY: Reads last error immediately after `ReadFile`.
        let err = unsafe { GetLastError() };
        if err == ERROR_IO_PENDING {
            wait_overlapped_bounded(handle, event, &overlapped, timeout, check_shutdown)
        } else {
            map_pipe_io_error(err)
        }
    };
    // SAFETY: Pending overlapped I/O is guaranteed complete/cancelled before closing.
    unsafe {
        CloseHandle(event);
    }
    result
}

fn write_overlapped(
    handle: HANDLE,
    buf: &[u8],
    timeout: Duration,
    check_shutdown: impl Fn() -> bool,
) -> io::Result<usize> {
    if buf.is_empty() {
        return Ok(0);
    }
    let event = create_manual_event().map_err(io::Error::other)?;
    // SAFETY: `OVERLAPPED` is a plain C struct where all-zeros is valid.
    let mut overlapped: OVERLAPPED = unsafe { std::mem::zeroed() };
    overlapped.hEvent = event;
    let len = u32::try_from(buf.len()).unwrap_or(u32::MAX);
    let mut written_bytes = 0u32;

    // SAFETY: `handle` is an overlapped pipe handle, `buf` is readable for `len`
    // bytes, and `overlapped` lives until `wait_overlapped_bounded` completes.
    let ok = unsafe {
        WriteFile(
            handle,
            buf.as_ptr(),
            len,
            &raw mut written_bytes,
            &raw mut overlapped,
        )
    };
    let result = if ok != 0 {
        Ok(written_bytes as usize)
    } else {
        // SAFETY: Reads last error immediately after `WriteFile`.
        let err = unsafe { GetLastError() };
        if err == ERROR_IO_PENDING {
            wait_overlapped_bounded(handle, event, &overlapped, timeout, check_shutdown)
        } else {
            map_pipe_io_error(err)
        }
    };
    // SAFETY: Pending overlapped I/O is guaranteed complete/cancelled before closing.
    unsafe {
        CloseHandle(event);
    }
    result
}

fn map_pipe_io_error(win32_error: u32) -> io::Result<usize> {
    if win32_error == ERROR_BROKEN_PIPE || win32_error == ERROR_PIPE_NOT_CONNECTED {
        return Err(io::Error::new(
            io::ErrorKind::BrokenPipe,
            format!("pipe closed (win32 {win32_error})"),
        ));
    }
    Err(io::Error::from_raw_os_error(
        i32::try_from(win32_error).unwrap_or(-1),
    ))
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;
    use runtime_core::{
        read_frame, write_frame, ErrorCode, ProbePayload, ProtocolError, RequestPayload,
        ResponseStatus, RuntimeRequest, RuntimeResponse, RuntimeState, RuntimeStateMachine,
        MAX_FRAME_BYTES,
    };

    fn unique_pipe_name() -> String {
        pipe_name_for_install(&format!("test-{}", uuid::Uuid::new_v4()))
    }

    #[test]
    fn duplicate_server_is_rejected() {
        let name = unique_pipe_name();
        let _first = PipeServer::bind(&name).unwrap();
        let second = PipeServer::bind(&name);
        assert!(second.is_err(), "duplicate pipe server must fail closed");
    }

    #[test]
    fn resolve_connect_wait_cancels_on_failure_and_keeps_timeout_race() {
        // WAIT_FAILED must capture error first AND cancel/drain before returning Err.
        let events = std::cell::RefCell::new(Vec::new());
        let res = resolve_connect_wait(
            0xFFFF_FFFF,
            || {
                events.borrow_mut().push("capture_err");
                PipeError::Win32 {
                    op: "wait",
                    win32_error: 6,
                }
            },
            || {
                events.borrow_mut().push("cancel_and_drain");
                false
            },
            || {
                events.borrow_mut().push("get_result");
                Ok(())
            },
        );
        assert!(matches!(
            res,
            Err(PipeError::Win32 {
                op: "wait",
                win32_error: 6
            })
        ));
        assert_eq!(*events.borrow(), vec!["capture_err", "cancel_and_drain"]);

        // WAIT_TIMEOUT where GetOverlappedResult succeeded keeps the connection.
        let race = resolve_connect_wait(
            WAIT_TIMEOUT,
            || panic!("should not capture error on timeout"),
            || true,
            || panic!("should not call get_result on timeout"),
        );
        assert!(matches!(race, Ok(true)));

        // Clean WAIT_TIMEOUT returns Ok(false).
        let clean = resolve_connect_wait(
            WAIT_TIMEOUT,
            || panic!("should not capture error on timeout"),
            || false,
            || panic!("should not call get_result on timeout"),
        );
        assert!(matches!(clean, Ok(false)));
    }

    #[test]
    fn server_sid_verification_accepts_owner_or_system_and_rejects_mismatch() {
        assert!(is_authorized_server_sid(
            "S-1-5-21-1-2-3-1000",
            "S-1-5-21-1-2-3-1000"
        ));
        assert!(is_authorized_server_sid(SYSTEM_SID, "S-1-5-21-1-2-3-1000"));
        assert!(!is_authorized_server_sid(
            "S-1-5-21-9-9-9-1001",
            "S-1-5-21-1-2-3-1000"
        ));
    }

    #[test]
    fn idle_client_read_times_out_without_blocking_forever() {
        let name = unique_pipe_name();
        let mut server = PipeServer::bind(&name).unwrap();
        let client_name = name.clone();
        let client_thread = std::thread::spawn(move || {
            let _client = PipeConnection::connect(&client_name).unwrap();
            std::thread::sleep(Duration::from_millis(400));
        });

        let (mut session, _id) = server.accept_verified(Some(5_000)).unwrap().unwrap();
        session.set_io_timeout(Duration::from_millis(120));
        let mut buf = [0u8; 16];
        let start = Instant::now();
        let err = session.read(&mut buf).unwrap_err();
        assert_eq!(err.kind(), io::ErrorKind::TimedOut);
        assert!(start.elapsed() < Duration::from_secs(2));
        drop(session);
        client_thread.join().unwrap();
    }

    #[test]
    fn non_reading_client_does_not_block_session_drop_forever() {
        let name = unique_pipe_name();
        let mut server = PipeServer::bind(&name).unwrap();
        let client_name = name.clone();
        let client_thread = std::thread::spawn(move || {
            // Connect and deliberately never read the server's response bytes.
            let _client = PipeConnection::connect(&client_name).unwrap();
            std::thread::sleep(Duration::from_secs(1));
        });

        let (mut session, _id) = server.accept_verified(Some(5_000)).unwrap().unwrap();
        session.write_all(b"unread-response").unwrap();
        let drop_start = Instant::now();
        drop(session);
        assert!(
            drop_start.elapsed() < Duration::from_secs(2),
            "non-reading client must not wedge PipeSession::drop"
        );
        client_thread.join().unwrap();
    }

    #[test]
    fn flush_pipe_bounded_retries_and_cancels_delayed_flush_worker() {
        let entered_flush = std::sync::Arc::new(std::sync::atomic::AtomicBool::new(false));
        let entered_clone = std::sync::Arc::clone(&entered_flush);
        let start = Instant::now();
        let finished = flush_pipe_bounded_inner(
            Duration::from_millis(20),
            Duration::from_millis(80),
            move || {
                entered_clone.store(true, std::sync::atomic::Ordering::SeqCst);
            },
        );
        assert!(finished);
        assert!(
            !entered_flush.load(std::sync::atomic::Ordering::SeqCst),
            "delayed worker must observe cancel flag and skip flush after timeout"
        );
        assert!(start.elapsed() < Duration::from_secs(1));
    }

    #[test]
    fn live_pipe_roundtrip_rejects_v2_and_oversized_frame() {
        let name = unique_pipe_name();
        let mut server = PipeServer::bind(&name).unwrap();
        let client_name = name.clone();

        let handle = std::thread::spawn(move || {
            let mut client = PipeConnection::connect(&client_name).unwrap();

            // 1. Send valid v1 probe request.
            let probe = RuntimeRequest::with_payload(
                "inst-test",
                "req-1",
                5_000,
                1,
                &RequestPayload::Probe(ProbePayload {}),
            )
            .unwrap();
            write_frame(&mut client, &serde_json::to_vec(&probe).unwrap()).unwrap();
            let raw_resp = read_frame(&mut client).unwrap();
            let resp: RuntimeResponse = serde_json::from_slice(&raw_resp).unwrap();
            assert_eq!(resp.status, ResponseStatus::Ok);

            // 2. Send unsupported v2.0 request -> rejected_version.
            let mut v2 = probe;
            v2.protocol_major = 2;
            v2.request_id = "req-2".to_owned();
            write_frame(&mut client, &serde_json::to_vec(&v2).unwrap()).unwrap();
            let raw_resp2 = read_frame(&mut client).unwrap();
            let resp2: RuntimeResponse = serde_json::from_slice(&raw_resp2).unwrap();
            assert_eq!(resp2.status, ResponseStatus::RejectedVersion);
            assert_eq!(resp2.error_code, ErrorCode::UnsupportedProtocolVersion);

            // 3. Send oversized (> 1 MiB) frame header directly.
            let oversized_hdr = (u32::try_from(MAX_FRAME_BYTES + 1).unwrap()).to_be_bytes();
            client.write_all(&oversized_hdr).unwrap();
            client.flush().unwrap();
            let raw_resp3 = read_frame(&mut client).unwrap();
            let resp3: RuntimeResponse = serde_json::from_slice(&raw_resp3).unwrap();
            assert_eq!(resp3.error_code, ErrorCode::PayloadTooLarge);
        });

        let owner_sid = server.owner_sid().to_owned();
        let (mut session, identity) = server.accept_verified(Some(5_000)).unwrap().unwrap();
        assert_eq!(identity.pid, std::process::id());
        assert_eq!(identity.sid, owner_sid);

        let mut sm = RuntimeStateMachine::new("inst-test");
        for _ in 0..3 {
            match read_frame(&mut session) {
                Ok(raw) => {
                    let req = runtime_core::parse_request_bytes(&raw).unwrap();
                    let tr = sm.handle_request(&req, true);
                    write_frame(&mut session, &serde_json::to_vec(&tr.response).unwrap()).unwrap();
                }
                Err(ProtocolError::PayloadTooLarge { .. }) => {
                    let resp = RuntimeResponse::error(
                        "oversized",
                        "inst-test",
                        sm.fencing_epoch(),
                        sm.state(),
                        ErrorCode::PayloadTooLarge,
                        false,
                        vec!["frame exceeded max_frame_bytes".to_owned()],
                    );
                    write_frame(&mut session, &serde_json::to_vec(&resp).unwrap()).unwrap();
                }
                Err(other) => panic!("unexpected frame error: {other}"),
            }
        }
        drop(session);
        handle.join().unwrap();
        assert_eq!(sm.state(), RuntimeState::Stopped);
    }
}
