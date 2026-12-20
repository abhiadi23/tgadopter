// SPDX-License-Identifier: MIT OR Apache-2.0

use std::io;
use std::time::Duration;

use pyo3::prelude::*;
use rangeway::Fault;

/// A Python exception carries its verdict in `kind` and, for a throttle,
/// the wait in `seconds`. Anything without a known kind is fatal.
pub fn fault_of(py: Python<'_>, err: &PyErr) -> Fault {
    let value = err.value_bound(py);
    let text = value
        .str()
        .map_or_else(|_| "python error".to_owned(), |s| s.to_string());
    let kind: String = value
        .getattr("kind")
        .and_then(|k| k.extract())
        .unwrap_or_default();
    match kind.as_str() {
        "throttle" => {
            let secs: f64 = value
                .getattr("seconds")
                .and_then(|s| s.extract())
                .unwrap_or(1.0);
            let wait = Duration::try_from_secs_f64(secs).unwrap_or(Duration::from_secs(1));
            Fault::Throttle(wait)
        }
        "stale" => Fault::Stale,
        "net" => Fault::Net(io::Error::other(text)),
        _ => Fault::Fatal(io::Error::other(text)),
    }
}

pub fn fatal(text: &str) -> Fault {
    Fault::Fatal(io::Error::other(text.to_owned()))
}
