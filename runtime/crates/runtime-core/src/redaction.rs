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
    s = redact_bearer_tokens(&s);
    for (prefix, min_len) in [
        ("sk-", 16usize),
        ("ghp_", 16),
        ("github_pat_", 16),
        ("AKIA", 16),
        ("xoxb-", 12),
        ("xoxp-", 12),
    ] {
        s = redact_prefixed_tokens(&s, prefix, min_len);
    }
    s = redact_windows_sids(&s);
    s = redact_windows_user_paths(&s);
    s = redact_url_queries(&s);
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

fn redact_bearer_tokens(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    let bytes = input.as_bytes();
    while idx < bytes.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        if slice.len() >= 7
            && slice
                .get(..7)
                .is_some_and(|p| p.eq_ignore_ascii_case("bearer "))
        {
            out.push_str("Bearer [REDACTED]");
            idx += 7;
            while let Some(ch) = input.get(idx..).and_then(|t| t.chars().next()) {
                if is_token_char(ch) || matches!(ch, '.' | '+' | '/' | '=') {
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
        if let Some(after_sid) = slice.strip_prefix("S-1-5-") {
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
                    idx += 6 + trimmed;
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
        // Match `<drive>:\Users\<name>` or `<drive>:/Users/<name>` case-insensitively.
        if slice.len() >= 9 {
            let b = slice.as_bytes();
            let is_drive = b.first().is_some_and(u8::is_ascii_alphabetic)
                && b.get(1) == Some(&b':')
                && b.get(2).is_some_and(|c| *c == b'\\' || *c == b'/');
            if is_drive
                && slice.get(3..9).is_some_and(|p| {
                    p.eq_ignore_ascii_case("users\\") || p.eq_ignore_ascii_case("users/")
                })
            {
                let drive = slice.get(..1).unwrap_or("C");
                let sep = slice.get(2..3).unwrap_or("\\");
                let after = slice.get(9..).unwrap_or("");
                let name_len = after
                    .chars()
                    .take_while(|c| {
                        !matches!(
                            c,
                            '\\' | '/' | ' ' | '\t' | '\r' | '\n' | '"' | '\'' | ';' | ',' | ')'
                        )
                    })
                    .map(char::len_utf8)
                    .sum::<usize>();
                if name_len > 0 {
                    out.push_str(drive);
                    out.push(':');
                    out.push_str(sep);
                    out.push_str("Users");
                    out.push_str(sep);
                    out.push_str("[REDACTED]");
                    idx += 9 + name_len;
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

fn redact_url_queries(input: &str) -> String {
    let mut out = String::with_capacity(input.len());
    let mut idx = 0usize;
    while idx < input.len() {
        let Some(slice) = input.get(idx..) else {
            break;
        };
        let scheme_len = if slice.len() >= 8
            && slice
                .get(..8)
                .is_some_and(|p| p.eq_ignore_ascii_case("https://"))
        {
            Some(8)
        } else if slice.len() >= 7
            && slice
                .get(..7)
                .is_some_and(|p| p.eq_ignore_ascii_case("http://"))
        {
            Some(7)
        } else {
            None
        };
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
            if let Some(qpos) = url.find('?') {
                out.push_str(url.get(..qpos).unwrap_or(""));
                out.push_str("?[REDACTED]");
                idx += url_len;
                continue;
            }
            out.push_str(url);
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
        // Construct fake Slack token fixtures dynamically so Trivy's source secret scanner
        // does not match contiguous literal prefixes in test code.
        let slack_bot = format!("{}-1234567890-abcdef", ["xox", "b"].concat());
        let slack_user = format!("{}-1234567890-abcdef", ["xox", "p"].concat());
        let sample = format!(
            "openai=sk-abcdefghijklmnopqrstuvwxyz123456 \
             gh=ghp_1234567890abcdefghijklmnop \
             pat=github_pat_1234567890abcdefghijklmnop \
             aws=AKIAIOSFODNN7EXAMPLE \
             slack={slack_bot} \
             slackp={slack_user} \
             auth=Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig \
             sid=S-1-5-21-3623811015-3361044348-30300820-1013 \
             home=C:\\Users\\alice\\AppData\\Local\\theFactory \
             mail=alice.smith@example.com \
             url=https://api.example.com/v1/items?token=supersecret&foo=bar \
             -----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBg\n-----END PRIVATE KEY-----"
        );
        let scrubbed = redact_text(&sample);
        for forbidden in [
            "sk-abcdefghijklmnopqrstuvwxyz123456",
            "ghp_1234567890abcdefghijklmnop",
            "github_pat_1234567890abcdefghijklmnop",
            "AKIAIOSFODNN7EXAMPLE",
            slack_bot.as_str(),
            slack_user.as_str(),
            "eyJhbGciOiJIUzI1NiJ9",
            "3623811015-3361044348-30300820-1013",
            r"Users\alice",
            "alice.smith@example.com",
            "token=supersecret",
            "MIIEvQIBADANBg",
        ] {
            assert!(
                !scrubbed.contains(forbidden),
                "leaked `{forbidden}` in `{scrubbed}`"
            );
        }
        assert!(scrubbed.contains("https://api.example.com/v1/items?[REDACTED]"));
        assert!(scrubbed.contains(r"C:\Users\[REDACTED]"));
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
