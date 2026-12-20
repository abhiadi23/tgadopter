// SPDX-License-Identifier: MIT OR Apache-2.0

use async_trait::async_trait;
use bytes::Bytes;
use pyo3::prelude::*;
use rangeway::{Fault, Raw};
use tokio::sync::oneshot;

use crate::done::Done;
use crate::fault::{fatal, fault_of};

/// Aligned reads served by a Python coroutine function that runs on a given
/// asyncio loop. A read that is dropped cancels its coroutine.
pub struct PyRaw {
    fetch: Py<PyAny>,
    lp: Py<PyAny>,
}

struct Cancel(Option<Py<PyAny>>);

impl Drop for Cancel {
    fn drop(&mut self) {
        if let Some(fut) = self.0.take() {
            Python::with_gil(|py| {
                let _ = fut.call_method0(py, "cancel");
            });
        }
    }
}

impl PyRaw {
    pub fn new(fetch: Py<PyAny>, lp: Py<PyAny>) -> Self {
        Self { fetch, lp }
    }

    fn start(&self, offset: u64, limit: u32, done: Done) -> Result<Py<PyAny>, Fault> {
        Python::with_gil(|py| {
            let run = || -> PyResult<Py<PyAny>> {
                let coro = self.fetch.call1(py, (offset, limit))?;
                let asyncio = py.import_bound("asyncio")?;
                let fut = asyncio.call_method1("run_coroutine_threadsafe", (coro, &self.lp))?;
                fut.call_method1("add_done_callback", (done,))?;
                Ok(fut.unbind())
            };
            run().map_err(|e| fault_of(py, &e))
        })
    }
}

#[async_trait]
impl Raw for PyRaw {
    async fn fetch(&self, offset: u64, limit: u32) -> Result<Bytes, Fault> {
        let (tx, rx) = oneshot::channel();
        let fut = self.start(offset, limit, Done::new(tx))?;
        let _cancel = Cancel(Some(fut));
        rx.await
            .unwrap_or_else(|_| Err(fatal("the read was dropped before it finished")))
    }
}
