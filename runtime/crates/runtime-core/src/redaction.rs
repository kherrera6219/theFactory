//! Secret and PII redaction helpers (`AUD-20`).
//!
//! Strips API keys (`sk-`, `ghp_`, `github_pat_`, `AKIA`, `xox[bp]-`, `Bearer `),
//! PEM blocks, Windows SIDs (`S-1-5-...`), `C:\Users\<name>` paths, email
//! addresses, and URL query strings from diagnostic strings.

use zeroize::Zeroizing;

/// Wraps a sensitive string in [`Zeroizing`] so memory is cleared on drop.
#[must_use]
pub fn new_secret_string(value: String) -> Zeroizing<String> {
    Zeroizing::new(value)
}

/// Redacts secrets and PII from every diagnostic line in a slice.
#[must_use]
pub fn redact_diagnostics(items: &[String]) -> Vec<String> {
    items.iter().map(|s| redact_text(s)).collect()
}

/// Scrubs known secret token formats and PII patterns from `input`.
#[must_use]
pub fn redact_text(input: &str) -> String {
    let mut s = redact_pem_blocks(input);
    s = redact_auth_scheme(&s, "bearer ", "Bearer [REDACTED]");
    s = redact_auth_scheme(&s, "basic ", "Basic [REDACTED]");
    let slack_b = ["xox", "b-"].concat();
    let slack_p = ["xox", "p-"].concat();
    let slack_a = ["xox", "a-"].concat();
    let slack_r = ["xox", "r-"].concat();
    let slack_s = ["xox", "s-"].concat();
    for (prefix, min_len) in [
        ("sk-", 16usize),
        ("ghp_", 16),
        ("gho_", 16),
        ("ghu_", 16),
        ("ghs_", 16),
        ("ghr_", 16),
        ("github_pat_", 16),
        ("AKIA", 16),
        ("ASIA", 16),
        ("AIza", 20),
        (slack_b.as_str(), 12),
        (slack_p.as_str(), 12),
        (slack_a.as_str(), 12),
        (slack_r.as_str(), 12),
        (slack_s.as_str(), 12),
    ] {
        s = redact_prefixed_tokens(&s, prefix, min_len);
    }
    s = redact_windows_sids(&s);
    s = redact_windows_user_paths(&s);
    s = redact_urls(&s);
    s = redact_emails(&s);
    s
}

fn redact_pem_blocks(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut rest = input;
    while let Some(start) = rest.find("-----BEGIN ") {
        if let Some(prefix) = rest.get(..start) {
            out.push_str(prefix);
        }
        out.push_str("[REDACTED_PEM]");
        let after_begin = rest.get(start..).unwrap_or("");
        if let Some(end_marker_pos) = after_begin.find("-----END ") {
            let after_end = after_begin.get(end_marker_pos..).unwrap_or("");
            if let Some(first_dash) = after_end.get(9..).and_then(|t| t.find("-----")) {
                let resume = 9 + first_dash + 5;
                rest = after_end.get(resume..).unwrap_or("");
                continue;
            }
        }
        // Unterminated PEM block: redact to end of input (fail closed).
        return out;
    }
    out.push_str(rest);
    out
}

fn redact_auth_scheme(input: &str, prefix_with_space: &str, replacement: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    let kw_len = prefix_with_space.len().saturating_sub(1);
    while idx < input.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        let keyword_match = slice
            .get(..kw_len)
            .zip(prefix_with_space.get(..kw_len))
            .is_some_and(|(p, k)| p.eq_ignore_ascii_case(k));
        let prev_ok = idx == 0
            || input
                .get(..idx)
                .and_then(|p| p.chars().next_back())
                .is_none_or(|c| !c.is_ascii_alphanumeric());
        let has_ws = slice
            .get(kw_len..)
            .and_then(|t| t.chars().next())
            .is_some_and(|c| c == ' ' || c == '\t');
        if keyword_match && prev_ok && has_ws {
            out.push_str(replacement);
            idx += kw_len;
            // Skip ALL horizontal whitespace so `Bearer  <tok>` cannot leak.
            while let Some(ch) = input.get(idx..).and_then(|t| t.chars().next()) {
                if ch == ' ' || ch == '\t' {
                    idx += ch.len_utf8();
                } else {
                    break;
                }
            }
            while let Some(ch) = input.get(idx..).and_then(|t| t.chars().next()) {
                if is_token_char(ch) || matches!(ch, '.' | '+' | '/' | '=' | ':') {
                    idx += ch.len_utf8();
                } else {
                    break;
                }
            }
            continue;
        }
        if let Some(ch) = slice.chars().next() {
            out.push(ch);
            idx += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn redact_prefixed_tokens(input: &str, prefix: &str, min_tail_len: usize) -> String {
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    while idx < input.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        if let Some(after_prefix) = slice.strip_prefix(prefix) {
            let prev_ok = idx == 0
                || input
                    .get(..idx)
                    .and_then(|p| p.chars().next_back())
                    .is_none_or(|c| !c.is_ascii_alphanumeric());
            if prev_ok {
                let tail_len = after_prefix
                    .bytes()
                    .take_while(|b| is_token_byte(*b))
                    .count();
                if tail_len >= min_tail_len {
                    out.push_str("[REDACTED_KEY]");
                    idx += prefix.len() + tail_len;
                    continue;
                }
            }
        }
        if let Some(ch) = slice.chars().next() {
            out.push(ch);
            idx += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn redact_windows_sids(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    while idx < input.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        let sid_prefix = if slice.starts_with("S-1-5-") {
            Some("S-1-5-")
        } else if slice.starts_with("S-1-12-1-") {
            Some("S-1-12-1-")
        } else {
            None
        };
        if let Some(prefix) = sid_prefix {
            let after_sid = slice.get(prefix.len()..).unwrap_or("");
            let prev_ok = idx == 0
                || input
                    .get(..idx)
                    .and_then(|p| p.chars().next_back())
                    .is_none_or(|c| !c.is_ascii_alphanumeric());
            if prev_ok {
                let tail_len = after_sid
                    .bytes()
                    .take_while(|b| b.is_ascii_digit() || *b == b'-')
                    .count();
                if tail_len > 0 && after_sid.as_bytes().first().is_some_and(u8::is_ascii_digit) {
                    let trimmed = after_sid
                        .get(..tail_len)
                        .unwrap_or("")
                        .trim_end_matches('-')
                        .len();
                    out.push_str("[REDACTED_SID]");
                    idx += prefix.len() + trimmed;
                    continue;
                }
            }
        }
        if let Some(ch) = slice.chars().next() {
            out.push(ch);
            idx += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn redact_windows_user_paths(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    while idx < input.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        // Match `<drive>:\Users\<name>`, `<drive>:/Users/<name>`, or JSON-escaped `<drive>:\\Users\\<name>`.
        let b = slice.as_bytes();
        let is_drive = b.first().is_some_and(u8::is_ascii_alphabetic) && b.get(1) == Some(&b':');
        let sep_opt = if !is_drive {
            None
        } else if slice
            .get(2..10)
            .is_some_and(|p| p.eq_ignore_ascii_case("\\\\users\\"))
        {
            // Wait: double-backslash before Users is `\\Users\\` (len 11 including trailing `\\`).
            if slice
                .get(2..11)
                .is_some_and(|p| p.eq_ignore_ascii_case("\\\\users\\\\"))
            {
                Some(("\\\\", 11usize))
            } else {
                None
            }
        } else if slice
            .get(2..9)
            .is_some_and(|p| p.eq_ignore_ascii_case("\\users\\"))
        {
            Some(("\\", 9usize))
        } else if slice
            .get(2..9)
            .is_some_and(|p| p.eq_ignore_ascii_case("/users/"))
        {
            Some(("/", 9usize))
        } else {
            None
        };
        if let Some((sep, prefix_len)) = sep_opt {
            let drive = slice.get(..1).unwrap_or("C");
            let after = slice.get(prefix_len..).unwrap_or("");
            let name_len = user_segment_len(after);
            if name_len > 0 {
                out.push_str(drive);
                out.push(':');
                out.push_str(sep);
                out.push_str("Users");
                out.push_str(sep);
                out.push_str("[REDACTED]");
                idx += prefix_len + name_len;
                continue;
            }
        }
        if let Some(ch) = slice.chars().next() {
            out.push(ch);
            idx += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn user_segment_len(after: &str) -> usize {
    const MAX_SPACED_USER_LEN: usize = 64;
    let mut first_token_end = 0usize;
    let mut saw_space = false;
    let mut delim_end = None;

    for (pos, ch) in after.char_indices() {
        if matches!(ch, '\\' | '/') {
            if saw_space && pos <= MAX_SPACED_USER_LEN {
                delim_end = Some(pos);
            }
            break;
        }
        if matches!(
            ch,
            '\t' | '\r' | '\n' | '"' | '\'' | ';' | ',' | ')' | ':' | '?' | '*' | '<' | '>' | '|'
        ) {
            break;
        }
        if ch == ' ' {
            if !saw_space {
                first_token_end = pos;
                saw_space = true;
            }
            if pos >= MAX_SPACED_USER_LEN {
                break;
            }
            continue;
        }
        if !saw_space {
            first_token_end = pos + ch.len_utf8();
        }
    }

    if let Some(full_len) = delim_end {
        let candidate = after.get(..full_len).unwrap_or("");
        if !candidate.contains(". ") {
            return full_len;
        }
    }
    first_token_end
}

fn redact_urls(input: &str) -> String {
    const SCHEMES: &[&str] = &[
        "https://",
        "http://",
        "wss://",
        "ws://",
        "postgresql://",
        "postgres://",
        "rediss://",
        "redis://",
        "neo4j+s://",
        "neo4j://",
        "bolt+s://",
        "bolt://",
        "amqps://",
        "amqp://",
        "mongodb+srv://",
        "mongodb://",
        "mysql://",
    ];
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    while idx < input.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        let scheme_len = SCHEMES.iter().find_map(|scheme| {
            slice
                .get(..scheme.len())
                .is_some_and(|p| p.eq_ignore_ascii_case(scheme))
                .then_some(scheme.len())
        });
        if let Some(slen) = scheme_len {
            let url_len = slice
                .get(slen..)
                .unwrap_or("")
                .chars()
                .take_while(|c| {
                    !c.is_whitespace() && !matches!(c, '"' | '\'' | '<' | '>' | ')' | ']')
                })
                .map(char::len_utf8)
                .sum::<usize>()
                + slen;
            let url = slice.get(..url_len).unwrap_or("");
            let scheme = url.get(..slen).unwrap_or("");
            let rest = url.get(slen..).unwrap_or("");
            out.push_str(scheme);
            let authority_end = rest.find(['/', '?', '#']).unwrap_or(rest.len());
            let authority = rest.get(..authority_end).unwrap_or("");
            let after_authority = rest.get(authority_end..).unwrap_or("");
            if let Some(at_pos) = authority.rfind('@') {
                out.push_str("[REDACTED]@");
                out.push_str(authority.get(at_pos + 1..).unwrap_or(""));
            } else {
                out.push_str(authority);
            }
            if let Some(qpos) = after_authority.find('?') {
                out.push_str(after_authority.get(..qpos).unwrap_or(""));
                out.push_str("?[REDACTED]");
            } else {
                out.push_str(after_authority);
            }
            idx += url_len;
            continue;
        }
        if let Some(ch) = slice.chars().next() {
            out.push(ch);
            idx += ch.len_utf8();
        } else {
            break;
        }
    }
    out
}

fn redact_emails(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    for chunk in split_preserving_delims(input) {
        if looks_like_email(chunk) {
            out.push_str("[REDACTED_EMAIL]");
        } else {
            out.push_str(chunk);
        }
    }
    out
}

fn split_preserving_delims(input: &str) -> Vec<&str> {
    let mut parts = Vec::new();
    let mut start = 0usize;
    let mut in_word = false;
    for (idx, ch) in input.char_indices() {
        let word_char = ch.is_ascii_alphanumeric() || matches!(ch, '.' | '_' | '-' | '+' | '@');
        if word_char != in_word {
            if idx > start {
                if let Some(seg) = input.get(start..idx) {
                    parts.push(seg);
                }
            }
            start = idx;
            in_word = word_char;
        }
    }
    if start < input.len() {
        if let Some(seg) = input.get(start..) {
            parts.push(seg);
        }
    }
    parts
}

fn looks_like_email(token: &str) -> bool {
    let Some((local, domain)) = token.split_once('@') else {
        return false;
    };
    if local.is_empty() || domain.contains('@') || domain.starts_with('.') || domain.ends_with('.')
    {
        return false;
    }
    let Some((_, tld)) = domain.rsplit_once('.') else {
        return false;
    };
    tld.len() >= 2 && tld.bytes().all(|b| b.is_ascii_alphabetic())
}

const fn is_token_byte(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-')
}

const fn is_token_char(c: char) -> bool {
    c.is_ascii_alphanumeric() || matches!(c, '_' | '-')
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
    use proptest::prelude::*;

    #[test]
    fn redacts_all_secret_and_pii_classes() {
        // Construct fake Slack/token fixtures dynamically so Trivy's source secret scanner
        // does not match contiguous literal prefixes in test code.
        let slack_bot = format!("{}-1234567890-abcdef", ["xox", "b"].concat());
        let slack_user = format!("{}-1234567890-abcdef", ["xox", "p"].concat());
        let slack_app = format!("{}-1234567890-abcdef", ["xox", "a"].concat());
        let slack_ref = format!("{}-1234567890-abcdef", ["xox", "r"].concat());
        let slack_sess = format!("{}-1234567890-abcdef", ["xox", "s"].concat());
        let gh_oauth = format!("{}_1234567890abcdefghijklmnop", ["gh", "o"].concat());
        let gh_user = format!("{}_1234567890abcdefghijklmnop", ["gh", "u"].concat());
        let gh_server = format!("{}_1234567890abcdefghijklmnop", ["gh", "s"].concat());
        let gh_refresh = format!("{}_1234567890abcdefghijklmnop", ["gh", "r"].concat());
        let asia_tok = format!("{}IOSFODNN7EXAMPLE", ["AS", "IA"].concat());
        let google_tok = format!("{}SyFakeKeyValue1234567890", ["AI", "za"].concat());
        let sample = format!(
            "openai=sk-abcdefghijklmnopqrstuvwxyz123456 \
             gh=ghp_1234567890abcdefghijklmnop \
             gho={gh_oauth} ghu={gh_user} ghs={gh_server} ghr={gh_refresh} \
             pat=github_pat_1234567890abcdefghijklmnop \
             aws=AKIAIOSFODNN7EXAMPLE \
             sts={asia_tok} \
             gapi={google_tok} \
             slack={slack_bot} \
             slackp={slack_user} \
             slacka={slack_app} slackr={slack_ref} slacks={slack_sess} \
             auth=Bearer  \t eyJhbGciOiJIUzI1NiJ9.payload.sig \
             bauth=Basic dXNlcjpzdXBlcnNlY3JldA== \
             sid=S-1-5-21-3623811015-3361044348-30300820-1013 \
             entra=S-1-12-1-123456789-987654321-111111111-222222222 \
             home=C:\\Users\\alice\\AppData\\Local\\theFactory \
             spaced_home=C:\\Users\\Jane Doe\\Documents\\secret.txt \
             prose_home=C:\\Users\\carol while running \
             json_home=\"C:\\\\Users\\\\bob\\\\secret.json\" \
             mail=alice.smith@example.com \
             url=https://user:pass123@api.example.com/v1/items?token=supersecret&foo=bar \
             ws=wss://wsuser:wspass@stream.example.com/live?token=wssecret \
             pg=postgres://admin:pgsecret@127.0.0.1:5432/factory?sslmode=disable \
             redis=redis://default:rdsecret@127.0.0.1:6379/0 \
             -----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----"
        );
        let scrubbed = redact_text(&sample);
        for forbidden in [
            "sk-abcdefghijklmnopqrstuvwxyz123456",
            "ghp_1234567890abcdefghijklmnop",
            gh_oauth.as_str(),
            gh_user.as_str(),
            gh_server.as_str(),
            gh_refresh.as_str(),
            "github_pat_1234567890abcdefghijklmnop",
            "AKIAIOSFODNN7EXAMPLE",
            asia_tok.as_str(),
            google_tok.as_str(),
            slack_bot.as_str(),
            slack_user.as_str(),
            slack_app.as_str(),
            slack_ref.as_str(),
            slack_sess.as_str(),
            "eyJhbGciOiJIUzI1NiJ9",
            "dXNlcjpzdXBlcnNlY3JldA==",
            "3623811015-3361044348-30300820-1013",
            "123456789-987654321-111111111-222222222",
            r"Users\alice",
            r"Users\Jane",
            "Doe",
            r"Users\carol",
            r"Users\\bob",
            "alice.smith@example.com",
            "pass123",
            "wspass",
            "wssecret",
            "pgsecret",
            "rdsecret",
            "token=supersecret",
            "MIIEvQIBADANBg",
        ] {
            assert!(
                !scrubbed.contains(forbidden),
                "leaked `{forbidden}` in `{scrubbed}`"
            );
        }
        assert!(scrubbed.contains("https://[REDACTED]@api.example.com/v1/items?[REDACTED]"));
        assert!(scrubbed.contains("wss://[REDACTED]@stream.example.com/live?[REDACTED]"));
        assert!(scrubbed.contains("postgres://[REDACTED]@127.0.0.1:5432/factory?[REDACTED]"));
        assert!(scrubbed.contains("redis://[REDACTED]@127.0.0.1:6379/0"));
        assert!(scrubbed.contains("Basic [REDACTED]"));
        assert!(scrubbed.contains(r"C:\Users\[REDACTED]"));
        assert!(scrubbed.contains(r"C:\Users\[REDACTED]\Documents\secret.txt"));
        assert!(scrubbed.contains(r"prose_home=C:\Users\[REDACTED] while running"));
        assert!(scrubbed.contains(r"C:\\Users\\[REDACTED]"));
        assert!(scrubbed.contains("[REDACTED_SID]"));
        assert!(scrubbed.contains("[REDACTED_PEM]"));
        assert!(scrubbed.contains("[REDACTED_EMAIL]"));
    }

    #[test]
    fn preserves_safe_diagnostics() {
        let safe = "runtime healthy on http://127.0.0.1:8100/healthz";
        assert_eq!(redact_text(safe), safe);
    }

    proptest! {
        #[test]
        fn redaction_never_panics_on_arbitrary_utf8(s in ".*") {
            let out = redact_text(&s);
            let _ = out.len();
        }

        #[test]
        fn redaction_always_removes_sk_keys(tail in "[a-zA-Z0-9_-]{20,40}") {
            let key = format!("sk-{tail}");
            let raw = format!("err: {key}");
            let scrubbed = redact_text(&raw);
            prop_assert!(!scrubbed.contains(&key));
        }
    }
}
