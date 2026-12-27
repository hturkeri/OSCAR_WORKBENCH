// SPDX-License-Identifier: MIT
//! `make_parametric` and `import_parametric`: bodies without history, such
//! as a STEP file's, made again as sketches, features and parameters
//! (`mitcad-recognize`), working in this document.

use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde::Deserialize;
use serde_json::{Value, json};

use mitcad_model::{Cancelled, RecomputeMonitor, monitor};
use mitcad_model_api::{ApiError, DocumentApi};
use mitcad_recognize::{Cad, Event, Planned, Progress, convert_planned, plan_ahead};

use crate::Document;
use crate::kernel::OcctKernel;

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(deny_unknown_fields)]
struct Options {
    /// `import_parametric`: the file.
    #[serde(default)]
    path: Option<String>,
    /// `make_parametric`: the bodies, all solids when left out.
    #[serde(default)]
    bodies: Vec<String>,
    /// Keep the bodies without history in the design.
    #[serde(default)]
    keep_reference: bool,
    /// Also write the report to this file, as JSON.
    #[serde(default)]
    report_path: Option<String>,
    /// The seconds the conversion may take, 0 or left out: as long as it
    /// needs. When they are over a body is ended with what was recognised
    /// (the rest as plain solids) or stays as imported, and the report
    /// says so.
    #[serde(default)]
    seconds: f64,
    /// The seconds one body may take at most, 0 or left out: its share of
    /// `seconds`.
    #[serde(default)]
    body_seconds: f64,
    /// `import_parametric`: how many documents plan the file's bodies side
    /// by side, each with the file imported (1 when left out). Of use in
    /// a new design only: elsewhere the bodies get other names than in
    /// the documents beside, and this one plans alone, as
    /// `make_parametric` always does.
    #[serde(default)]
    jobs: usize,
}

type Model = mitcad_model::Document<OcctKernel>;

/// The document the conversion works in. Each command runs under a
/// monitor of its own: cancelled with the job's (the user's Cancel) and
/// once the time the conversion gives the command is over, so that also a
/// kernel call that does not return is given up. An undo runs under none:
/// it must bring the document back whatever was cancelled.
struct Here<'a> {
    doc: &'a mut Model,
    job: Option<Arc<RecomputeMonitor>>,
    limit: Option<f64>,
}

impl Cad for Here<'_> {
    fn command(&mut self, command: &Value) -> Result<Value, String> {
        let free = command["cmd"] == "undo" || (self.job.is_none() && self.limit.is_none());
        let monitor = (!free).then(|| {
            Arc::new(RecomputeMonitor::within(
                self.job.iter().cloned().collect(),
                self.limit
                    .map(|s| monitor::now() + Duration::from_secs_f64(s.max(0.0))),
            ))
        });
        self.doc.set_monitor(monitor);
        let text = self.doc.command(&command.to_string());
        self.doc.set_monitor(None);
        serde_json::from_str(&text.map_err(|e| e.to_string())?).map_err(|e| e.to_string())
    }
    fn query(&mut self, query: &Value) -> Result<Value, String> {
        let text = self
            .doc
            .query(&query.to_string())
            .map_err(|e| e.to_string())?;
        serde_json::from_str(&text).map_err(|e| e.to_string())
    }
    fn brep(&mut self, body: &str) -> Result<Vec<u8>, String> {
        // Several documents may export at once (`jobs`).
        static NEXT: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
        let file = std::env::temp_dir().join(format!(
            "mitcad-parametric-{}-{}.brep",
            std::process::id(),
            NEXT.fetch_add(1, std::sync::atomic::Ordering::Relaxed)
        ));
        let made = self
            .command(&json!({"cmd": "export", "path": file, "format": "brep", "bodies": [body]}));
        let bytes = made.and_then(|_| std::fs::read(&file).map_err(|e| e.to_string()));
        let _ = std::fs::remove_file(&file);
        bytes
    }
    fn limit(&mut self, seconds: Option<f64>) {
        self.limit = seconds;
    }
}

/// What the progress dialog shows of the conversion, in the job's
/// monitor: the body and its number of all in place of the feature and
/// its place in the timeline, the phase and the seconds.
fn shown(job: &Arc<RecomputeMonitor>) -> Progress {
    let job = Arc::clone(job);
    Progress(Arc::new(move |e: &Event| {
        let phase = match e.phase.split('.').next().unwrap_or_default() {
            "read" => "reading the bodies",
            "plan" => "looking for its features",
            "build" => "making its features",
            "loose" => "keeping what is left as plain solids",
            "fillets" => "rounding its edges",
            "check" => "comparing with the imported body",
            "retire" => "taking the imported bodies out",
            _ => "",
        };
        let time = if e.budget > 0.0 {
            format!("{:.0} of {:.0} s", e.seconds, e.budget)
        } else {
            format!("{:.0} s", e.seconds)
        };
        let text = match (e.body.is_empty(), phase.is_empty()) {
            (true, true) => time,
            (true, false) => format!("{phase}, {time}"),
            (false, true) => format!("{}, {time}", e.body),
            (false, false) => format!("{}: {phase}, {time}", e.body),
        };
        // Its answer is the cancel, asked below.
        let _ = job.enter(e.index.saturating_sub(1), e.of);
        job.evaluating(&text);
        !job.is_cancelled()
    }))
}

/// The file's bodies as a document of its own has them after the import.
fn imported(doc: &mut Model, path: &str) -> Result<Vec<String>, ApiError> {
    let made = doc.command(
        &json!({"cmd": "import_file", "path": path, "structure": "base", "wrap": false})
            .to_string(),
    )?;
    let made: Value = serde_json::from_str(&made).map_err(|e| ApiError(e.to_string()))?;
    Ok(made["bodies"]
        .as_array()
        .map(|l| {
            l.iter()
                .filter_map(|b| b["uid"].as_str().map(str::to_owned))
                .collect()
        })
        .unwrap_or_default())
}

/// Plans of the file's bodies made side by side: `jobs` - 1 documents of
/// their own import the file and plan beside this one. Their plans count
/// only where their bodies are named as here, since a plan names faces. A
/// document that fails plans nothing, and its bodies are planned where
/// they are built.
fn planned_beside(
    here: &mut Here,
    path: &str,
    bodies: &[String],
    options: &mitcad_recognize::Options,
    jobs: usize,
) -> Vec<Option<Planned>> {
    let queue: Mutex<Option<Vec<usize>>> = Mutex::new(None);
    let take = |count: usize| -> Option<usize> {
        let mut queue = queue.lock().unwrap_or_else(|p| p.into_inner());
        queue
            .get_or_insert_with(|| (0..count).rev().collect())
            .pop()
    };
    // The others tell no progress: one line is shown.
    let quiet = mitcad_recognize::Options {
        progress: None,
        ..options.clone()
    };
    let job = here.job.clone();
    let mut plans: Vec<Option<Planned>> = Vec::new();
    let mut keep = |list: Vec<(usize, Planned)>| {
        for (k, p) in list {
            if plans.len() <= k {
                plans.resize_with(k + 1, || None);
            }
            plans[k] = Some(p);
        }
    };
    std::thread::scope(|scope| {
        let others: Vec<_> = (1..jobs)
            .filter_map(|_| {
                let (quiet, job, take) = (&quiet, job.clone(), &take);
                std::thread::Builder::new()
                    .name("mitcad-parametric".to_owned())
                    .stack_size(crate::f3d_import::IMPORT_STACK)
                    .spawn_scoped(scope, move || -> Result<Vec<(usize, Planned)>, String> {
                        crate::kernel::exchange::ffi::catch_occt_crashes();
                        let mut doc = Model::new(OcctKernel);
                        let own = imported(&mut doc, path).map_err(|e| e.to_string())?;
                        if own != bodies {
                            return Err("its bodies have other names".to_owned());
                        }
                        let mut cad = Here {
                            doc: &mut doc,
                            job,
                            limit: None,
                        };
                        plan_ahead(&mut cad, quiet, &mut |count| take(count))
                    })
                    .ok()
            })
            .collect();
        if let Ok(list) = plan_ahead(here, options, &mut |count| take(count)) {
            keep(list);
        }
        for o in others {
            if let Ok(Ok(list)) = o.join() {
                keep(list);
            }
        }
    });
    plans
}

impl Document {
    /// One undo step, or none when nothing could be converted.
    pub(crate) fn parametric_command(&mut self, mut command: Value) -> Result<Value, ApiError> {
        let import = command["cmd"] == "import_parametric";
        if let Some(map) = command.as_object_mut() {
            map.remove("cmd");
        }
        let options: Options = serde_json::from_value(command)
            .map_err(|e| ApiError(format!("invalid options: {e}")))?;
        if import != options.path.is_some() {
            return Err(ApiError(if import {
                "import_parametric needs a \"path\"".to_owned()
            } else {
                "make_parametric takes no \"path\"".to_owned()
            }));
        }
        for (name, seconds) in [
            ("seconds", options.seconds),
            ("body_seconds", options.body_seconds),
        ] {
            if !seconds.is_finite() || seconds < 0.0 {
                return Err(ApiError(format!(
                    "\"{name}\" is a number of seconds, 0 for no limit"
                )));
            }
        }
        let depth = self.0.undo_depth();
        let label = if import {
            "Import as Features"
        } else {
            "Make Parametric"
        };
        // The job's monitor (the application's progress and Cancel) is
        // taken off the document while it is converted: the commands run
        // under monitors of their own (`Here`), the job's shows where the
        // conversion is, and what brings the document back after a cancel
        // is not cancelled with it.
        let job = self.0.monitor().cloned();
        let report = self.0.all_or_nothing(|doc| -> Result<_, ApiError> {
            let mut bodies = options.bodies.clone();
            if let Some(path) = &options.path {
                bodies = imported(doc, path)?;
            }
            doc.set_monitor(None);
            let convert = mitcad_recognize::Options {
                keep_reference: options.keep_reference,
                bodies,
                seconds: options.seconds,
                body_seconds: options.body_seconds,
                progress: job.as_ref().map(shown),
                file: options.path.as_deref().and_then(|p| {
                    std::path::Path::new(p)
                        .file_stem()
                        .map(|s| s.to_string_lossy().into_owned())
                }),
            };
            let mut here = Here {
                doc,
                job: job.clone(),
                limit: None,
            };
            let started = std::time::Instant::now();
            let plans = match &options.path {
                Some(path) if options.jobs > 1 => planned_beside(
                    &mut here,
                    path,
                    &convert.bodies,
                    &convert,
                    options.jobs.min(64),
                ),
                _ => Vec::new(),
            };
            let beside = !plans.is_empty();
            let ahead = started.elapsed().as_secs_f64();
            let rest = mitcad_recognize::Options {
                // The time the plans took is gone.
                seconds: if convert.seconds > 0.0 && beside {
                    (convert.seconds - ahead).max(1.0)
                } else {
                    convert.seconds
                },
                ..convert.clone()
            };
            let mut report = convert_planned(&mut here, &rest, plans).map_err(|e| {
                ApiError(if job.as_ref().is_some_and(|j| j.is_cancelled()) {
                    Cancelled::MESSAGE.to_owned()
                } else {
                    e
                })
            })?;
            if beside {
                report.seconds += ahead;
                report.budget = convert.seconds;
                report.jobs = options.jobs.min(64);
            }
            Ok(report)
        });
        self.0.set_monitor(job);
        let report = report?;
        self.0.merge_undo(depth, label);
        let text = report.text();
        let value = serde_json::to_value(&report).expect("the report serializes");
        if let Some(path) = &options.report_path {
            let shown = serde_json::to_string_pretty(&value).expect("the report prints");
            std::fs::write(path, shown + "\n")
                .map_err(|e| ApiError(format!("cannot write {path}: {e}")))?;
        }
        Ok(json!({"text": text, "report": value}))
    }
}
