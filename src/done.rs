// SPDX-License-Identifier: MIT OR Apache-2.0

use std::borrow::Cow;
use std::sync::Mutex;

use bytes::Bytes;
use pyo3::prelude::*;
use rangeway::Fault;
use tokio::sync::oneshot;

use crate::fault::{fatal, fault_of};

pub type Reply = Result<Bytes, Fault>;

/// Done callback of one Python read. Sends the bytes, or the fault the
/// exception stands for, back to the waiting Rust future.
#[pyclass]
pub struct Done {
    tx: Mutex<Option<oneshot::Sender<Reply>>>,
}

impl Done {
    pub fn new(tx: oneshot::Sender<Reply>) -> Self {
        Self {
            tx: Mutex::new(Some(tx)),
        }
    }
}

#[pymethods]
impl Done {
    fn __call__(&self, fut: &Bound<'_, PyAny>) {
        let py = fut.py();
        let out = match fut.call_method0("result") {
            Ok(v) => match v.extract::<Cow<[u8]>>() {
                Ok(b) => Ok(Bytes::copy_from_slice(&b)),
                Err(_) => Err(fatal("the read must return bytes")),
            },
            Err(e) => Err(fault_of(py, &e)),
        };
        let tx = self.tx.lock().unwrap_or_else(|e| e.into_inner()).take();
        if let Some(tx) = tx {
            let _ = tx.send(out);
        }
    }
}
