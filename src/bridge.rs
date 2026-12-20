// SPDX-License-Identifier: MIT OR Apache-2.0

use std::collections::HashMap;
use std::path::Path;
use std::sync::{Arc, Mutex};

use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use rangeway::{Aligned, Downloader, Gate, Guarded, Link, Meta, Policy, Registry};
use tokio::runtime::{Builder, Runtime};

use crate::raw::PyRaw;

type Tg = Aligned<Guarded<PyRaw>>;

/// The local HTTP server. One shared gate caps the reads in flight for every
/// file it serves, and a throttle stalls all of them.
#[pyclass]
pub struct Bridge {
    inner: Option<rangeway::Bridge>,
    rt: Option<Runtime>,
    gate: Arc<Gate>,
    policy: Policy,
    links: Mutex<HashMap<String, Link>>,
}

impl Bridge {
    fn parts(&self) -> PyResult<(&rangeway::Bridge, &Runtime)> {
        match (&self.inner, &self.rt) {
            (Some(b), Some(rt)) => Ok((b, rt)),
            _ => Err(PyRuntimeError::new_err("the bridge is closed")),
        }
    }

    fn source(
        &self,
        fetch: Py<PyAny>,
        lp: Py<PyAny>,
        name: &str,
        mime: &str,
        size: u64,
        tag: Option<String>,
    ) -> Tg {
        let raw = PyRaw::new(fetch, lp);
        let raw = Guarded::shared(raw, self.gate.clone(), self.policy.clone());
        let meta = Meta::new(name, mime, size);
        let meta = match tag {
            Some(tag) => meta.tagged(tag),
            None => meta,
        };
        Aligned::new(raw, meta)
    }
}

#[pymethods]
impl Bridge {
    #[new]
    #[pyo3(signature = (slots=8, ahead=2, tries=6))]
    fn new(slots: usize, ahead: usize, tries: u32) -> PyResult<Self> {
        if slots == 0 {
            return Err(PyValueError::new_err("slots must be at least 1"));
        }
        let rt = Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()?;
        let inner = rt.block_on(rangeway::Bridge::with(Registry::with_ahead(ahead)))?;
        let policy = Policy {
            tries,
            ..Policy::default()
        };
        Ok(Self {
            inner: Some(inner),
            rt: Some(rt),
            gate: Arc::new(Gate::new(slots)),
            policy,
            links: Mutex::default(),
        })
    }

    fn port(&self) -> PyResult<u16> {
        Ok(self.parts()?.0.port())
    }

    /// Serve a file whose aligned reads come from `fetch(offset, limit)`, a
    /// coroutine function that runs on the asyncio loop `lp`. Returns the URL.
    #[pyo3(signature = (fetch, lp, name, mime, size, tag=None))]
    fn add(
        &self,
        fetch: Py<PyAny>,
        lp: Py<PyAny>,
        name: &str,
        mime: &str,
        size: u64,
        tag: Option<String>,
    ) -> PyResult<String> {
        let (bridge, _) = self.parts()?;
        let link = bridge.add(self.source(fetch, lp, name, mime, size, tag));
        let url = link.url.clone();
        self.links
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .insert(url.clone(), link);
        Ok(url)
    }

    fn remove(&self, url: &str) -> PyResult<bool> {
        let (bridge, _) = self.parts()?;
        let link = self
            .links
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .remove(url);
        Ok(link.is_some_and(|l| bridge.del(&l)))
    }

    /// Serve the file, run the downloader against it and return the path.
    /// Blocks until the download ends, so call it from a worker thread, never
    /// from the event loop that answers the reads.
    #[pyo3(signature = (fetch, lp, name, mime, size, tag, fork, out_dir, threads=16, conns=8, block_mib=4, prefetch=2))]
    #[allow(clippy::too_many_arguments)]
    fn download(
        &self,
        py: Python<'_>,
        fetch: Py<PyAny>,
        lp: Py<PyAny>,
        name: &str,
        mime: &str,
        size: u64,
        tag: Option<String>,
        fork: &str,
        out_dir: &str,
        threads: u32,
        conns: u32,
        block_mib: u32,
        prefetch: u32,
    ) -> PyResult<String> {
        let (bridge, rt) = self.parts()?;
        let mut dl = Downloader::new(fork);
        dl.threads = threads;
        dl.conns = conns;
        dl.block_mib = block_mib;
        dl.prefetch = prefetch;
        let src = self.source(fetch, lp, name, mime, size, tag);
        let dir = Path::new(out_dir);
        let out = py.allow_threads(|| rt.block_on(rangeway::download(bridge, &dl, src, dir)))?;
        Ok(out.to_string_lossy().into_owned())
    }

    fn close(&mut self) {
        self.inner = None;
        if let Some(rt) = self.rt.take() {
            rt.shutdown_background();
        }
    }
}

impl Drop for Bridge {
    fn drop(&mut self) {
        self.close();
    }
}
