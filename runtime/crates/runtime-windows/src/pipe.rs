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
use windows_sys::Win32::Storage::FileSystem::{
    CreateFileW, FlushFileBuffers, ReadFile, WriteFile, FILE_FLAG_FIRST_PIPE_INSTANCE,
    FILE_FLAG_OVERLAPPED, OPEN_EXISTING, PIPE_ACCESS_DUPLEX,
};
use windows_sys::Win32::System::Pipes::{
    ConnectNamedPipe, CreateNamedPipeW, DisconnectNamedPipe, GetNamedPipeClientProcessId,
    WaitNamedPipeW, PIPE_READMODE_BYTE, PIPE_REJECT_REMOTE_CLIENTS, PIPE_TYPE_BYTE, PIPE_WAIT,
};
use windows_sys::Win32::System::Threading::{
    CreateEventW, GetCurrentProcess, OpenProcess, OpenProcessToken, QueryFullProcessImageNameW,
    WaitForSingleObject, INFINITE, PROCESS_QUERY_LIMITED_INFORMATION,
};
use windows_sys::Win32::System::IO::{GetOverlappedResult, OVERLAPPED};

use crate::to_wide_null;

const PIPE_BUFFER_BYTES: u32 = 65_536;
const PIPE_DEFAULT_TIMEOUT_MS: u32 = 5_000;
const PIPE_MAX_INSTANCES: u32 = 1;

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
                if wait_res == WAIT_TIMEOUT {
                    // Cancel pending overlapped operation before returning so
                    // `overlapped` is not written after this frame returns.
                    // SAFETY: `self.handle` and `overlapped` are still valid.
                    unsafe {
                        let _ = windows_sys::Win32::System::IO::CancelIoEx(
                            self.handle,
                            &raw const overlapped,
                        );
                        let mut transferred = 0u32;
                        let _ = GetOverlappedResult(
                            self.handle,
                            &raw const overlapped,
                            &raw mut transferred,
                            1,
                        );
                        CloseHandle(event);
                    }
                    return Ok(None);
                }
                if wait_res != WAIT_OBJECT_0 {
                    // SAFETY: Closing event owned by this function.
                    unsafe {
                        CloseHandle(event);
                    }
                    return Err(last_err("WaitForSingleObject(ConnectNamedPipe)"));
                }
                let mut transferred = 0u32;
                // SAFETY: Wait completed with `WAIT_OBJECT_0`; retrieving final result.
                let res = unsafe {
                    GetOverlappedResult(self.handle, &raw const overlapped, &raw mut transferred, 0)
                };
                if res == 0 {
                    let e = last_err("GetOverlappedResult(ConnectNamedPipe)");
                    // SAFETY: Closing event owned by this function.
                    unsafe {
                        CloseHandle(event);
                    }
                    return Err(e);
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

        match self.verify_connected_client() {
            Ok(identity) => Ok(Some((
                PipeSession {
                    handle: self.handle,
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
    _marker: std::marker::PhantomData<&'a mut PipeServer>,
}

impl Read for PipeSession<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        read_overlapped(self.handle, buf)
    }
}

impl Write for PipeSession<'_> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        write_overlapped(self.handle, buf)
    }

    fn flush(&mut self) -> io::Result<()> {
        // SAFETY: `self.handle` is a valid connected server pipe handle.
        let ok = unsafe { FlushFileBuffers(self.handle) };
        if ok == 0 {
            // Ignore already-disconnected clients during flush.
            // SAFETY: Reads thread last-error immediately after `FlushFileBuffers`.
            let err = unsafe { GetLastError() };
            if err != ERROR_BROKEN_PIPE && err != ERROR_PIPE_NOT_CONNECTED {
                return Err(io::Error::from_raw_os_error(
                    i32::try_from(err).unwrap_or(-1),
                ));
            }
        }
        Ok(())
    }
}

impl Drop for PipeSession<'_> {
    fn drop(&mut self) {
        // SAFETY: Flush any queued response bytes so the client can read them
        // before disconnecting, while keeping the server handle alive so
        // `FILE_FLAG_FIRST_PIPE_INSTANCE` continuously guards the pipe name.
        unsafe {
            FlushFileBuffers(self.handle);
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
    /// Connects to an existing named pipe server at `pipe_name`.
    ///
    /// Retries briefly via `WaitNamedPipeW` if the single-instance server is
    /// momentarily disconnecting the previous client (`ERROR_PIPE_BUSY`).
    ///
    /// # Errors
    ///
    /// Returns [`PipeError::Win32`] if connection fails.
    pub fn connect(pipe_name: &str) -> Result<Self, PipeError> {
        let wide_name = to_wide_null(pipe_name);
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(2);
        loop {
            // SAFETY: `wide_name` is null-terminated; opens existing local pipe
            // with overlapped I/O enabled.
            let handle = unsafe {
                CreateFileW(
                    wide_name.as_ptr(),
                    GENERIC_READ | GENERIC_WRITE,
                    0,
                    ptr::null(),
                    OPEN_EXISTING,
                    FILE_FLAG_OVERLAPPED,
                    ptr::null_mut(),
                )
            };
            if handle != INVALID_HANDLE_VALUE {
                return Ok(Self { handle });
            }
            // SAFETY: Reads thread last-error immediately after failed `CreateFileW`.
            let err = unsafe { GetLastError() };
            if err == ERROR_PIPE_BUSY && std::time::Instant::now() < deadline {
                // SAFETY: `wide_name` is null-terminated; waits up to 250ms for
                // the server instance to become available.
                unsafe {
                    let _ = WaitNamedPipeW(wide_name.as_ptr(), 250);
                }
                std::thread::sleep(std::time::Duration::from_millis(10));
                continue;
            }
            return Err(PipeError::Win32 {
                op: "CreateFileW(pipe client)",
                win32_error: err,
            });
        }
    }
}

impl Read for PipeConnection {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        read_overlapped(self.handle, buf)
    }
}

impl Write for PipeConnection {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        write_overlapped(self.handle, buf)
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

fn read_overlapped(handle: HANDLE, buf: &mut [u8]) -> io::Result<usize> {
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
    // bytes, and `overlapped` lives until `GetOverlappedResult` completes below.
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
            let mut transferred = 0u32;
            // SAFETY: Waits synchronously for this function's overlapped read.
            let done = unsafe {
                GetOverlappedResult(handle, &raw const overlapped, &raw mut transferred, 1)
            };
            if done != 0 {
                Ok(transferred as usize)
            } else {
                // SAFETY: Reads last error immediately after `GetOverlappedResult`.
                let wait_err = unsafe { GetLastError() };
                map_pipe_io_error(wait_err)
            }
        } else {
            map_pipe_io_error(err)
        }
    };
    // SAFETY: Closing event owned by this function.
    unsafe {
        CloseHandle(event);
    }
    result
}

fn write_overlapped(handle: HANDLE, buf: &[u8]) -> io::Result<usize> {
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
    // bytes, and `overlapped` lives until `GetOverlappedResult` completes below.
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
            let mut transferred = 0u32;
            // SAFETY: Waits synchronously for this function's overlapped write.
            let done = unsafe {
                GetOverlappedResult(handle, &raw const overlapped, &raw mut transferred, 1)
            };
            if done != 0 {
                Ok(transferred as usize)
            } else {
                // SAFETY: Reads last error immediately after `GetOverlappedResult`.
                let wait_err = unsafe { GetLastError() };
                map_pipe_io_error(wait_err)
            }
        } else {
            map_pipe_io_error(err)
        }
    };
    // SAFETY: Closing event owned by this function.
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
