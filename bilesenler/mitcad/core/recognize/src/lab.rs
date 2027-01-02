// SPDX-License-Identifier: MIT
//! The document the conversion works in: commands and queries as JSON,
//! trial features that are undone, and the measurements of their bodies.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::arrangement::{P2, Segment};
use crate::curves::Free;
use crate::geom::{Axis, LINEAR, Shape, Surface, Vec3, add, cross, mul, sub, unit};
use crate::plan::Plane;

/// A MitCad document: the model in this process or a server's.
pub trait Cad {
    /// Runs a JSON command (`{"cmd": …}`) and gives its result.
    fn command(&mut self, command: &Value) -> Result<Value, String>;
    /// Answers a JSON query (`{"query": …}`).
    fn query(&mut self, query: &Value) -> Result<Value, String>;
    /// A body as it is: the bytes of a BRep file.
    fn brep(&mut self, body: &str) -> Result<Vec<u8>, String>;
    /// The commands from now on may take this many seconds each, `None`:
    /// as long as they need. A document that can gives up a command that
    /// takes longer, which then fails and changes nothing; one that cannot
    /// lets it run.
    fn limit(&mut self, _seconds: Option<f64>) {}
}

/// Where the conversion is, for whoever shows it.
#[derive(Debug, Clone, Default)]
pub struct Event {
    /// The body being converted, its number from 1 and how many there
    /// are; equal bodies count once. Empty and 0 before the first.
    pub body: String,
    pub index: usize,
    pub of: usize,
    /// The phase it is in: `read`, `plan` (`plan.tools`, …), `build`,
    /// `loose`, `fillets`, `check`, `retire`.
    pub phase: String,
    /// Seconds since the conversion began, and those it was given (0: no
    /// limit).
    pub seconds: f64,
    pub budget: f64,
}

/// Told where the conversion is: at every body and phase, and twice a
/// second in between. `false` stops the conversion, which then fails as
/// [`CANCELLED`].
#[derive(Clone)]
pub struct Progress(pub Arc<dyn Fn(&Event) -> bool + Send + Sync>);

impl std::fmt::Debug for Progress {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("Progress")
    }
}

/// The error of a conversion its [`Progress`] stopped.
pub const CANCELLED: &str = "the conversion was canceled";

/// How often the progress is told between phases.
const TELL: Duration = Duration::from_millis(500);

/// How often it is told while one call of the document runs: a boolean
/// of two whole bodies or the roundings of a body taken off can take a
/// minute, in which whoever shows the progress would see nothing move.
const BEAT: Duration = Duration::from_secs(1);

/// What the conversion and the thread that tells the progress during a
/// long call ([`BEAT`]) share.
struct Pulse {
    /// Where the conversion is, and since when a call of the document
    /// runs. Held while the progress is told: it is never told twice at
    /// once.
    state: Mutex<(Event, Option<Instant>)>,
    progress: Progress,
    started: Instant,
    /// The progress asked to stop, during a call.
    cancelled: AtomicBool,
    /// The conversion is over.
    done: AtomicBool,
}

impl Pulse {
    /// Tells the progress once a second while a call runs, until the
    /// conversion is over.
    fn beat(&self) {
        let mut told = Instant::now();
        while !self.done.load(Ordering::Relaxed) {
            std::thread::park_timeout(BEAT / 4);
            let state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            let Some(since) = state.1 else { continue };
            if since.elapsed() < BEAT || told.elapsed() < BEAT {
                continue;
            }
            told = Instant::now();
            let mut at = state.0.clone();
            at.seconds = self.started.elapsed().as_secs_f64();
            if !(self.progress.0)(&at) {
                self.cancelled.store(true, Ordering::Relaxed);
            }
        }
    }
}

/// What a command may still take once the time is over: enough to end a
/// body in order (undo, the last booleans), a tenth of the time given.
fn grace(budget: f64) -> f64 {
    (0.1 * budget).clamp(5.0, 30.0)
}

/// The share of a body's time in which new work is begun (tools looked
/// for, fillets tried). The rest is kept for ending the body: its
/// features, the check against the imported body, the plain leftovers.
const WORK: f64 = 0.6;

#[derive(Debug, Clone)]
pub struct BodyInfo {
    pub uid: String,
    pub name: String,
    pub volume: f64,
    pub area: f64,
    pub center: Vec3,
    pub solid: bool,
}

/// The document, with its calls counted and timed.
pub struct Meter<'a> {
    inner: &'a mut dyn Cad,
    pub calls: usize,
    pub seconds: f64,
    progress: Option<Progress>,
    at: Event,
    started: Instant,
    told: Instant,
    cancelled: bool,
    /// Tells the progress while a call runs ([`BEAT`]).
    pulse: Option<(Arc<Pulse>, std::thread::JoinHandle<()>)>,
}

impl Drop for Meter<'_> {
    fn drop(&mut self) {
        self.rest();
    }
}

impl Meter<'_> {
    /// Ends the thread that tells the progress during a call.
    fn rest(&mut self) {
        if let Some((pulse, thread)) = self.pulse.take() {
            pulse.done.store(true, Ordering::Relaxed);
            thread.thread().unpark();
            let _ = thread.join();
        }
    }
    /// Starts it, for the progress there is now.
    fn wake(&mut self) {
        self.rest();
        let Some(progress) = self.progress.clone() else {
            return;
        };
        let pulse = Arc::new(Pulse {
            state: Mutex::new((self.at.clone(), None)),
            progress,
            started: self.started,
            cancelled: AtomicBool::new(false),
            done: AtomicBool::new(false),
        });
        let beating = Arc::clone(&pulse);
        // Without the thread the progress is told between calls only.
        if let Ok(thread) = std::thread::Builder::new()
            .name("mitcad-recognize-progress".to_owned())
            .spawn(move || beating.beat())
        {
            self.pulse = Some((pulse, thread));
        }
    }
    /// Notes for the pulse that a call begins (`true`) or ended.
    fn calling(&mut self, on: bool) {
        if let Some((pulse, _)) = &self.pulse {
            let mut state = pulse.state.lock().unwrap_or_else(|p| p.into_inner());
            state.1 = on.then(Instant::now);
            if pulse.cancelled.load(Ordering::Relaxed) {
                self.cancelled = true;
            }
        }
    }
    fn timed<T>(&mut self, call: impl FnOnce(&mut dyn Cad) -> T) -> T {
        let start = Instant::now();
        self.calling(true);
        let out = call(self.inner);
        self.calling(false);
        self.calls += 1;
        self.seconds += start.elapsed().as_secs_f64();
        if self.told.elapsed() > TELL {
            self.tell();
        }
        out
    }
    /// Tells the progress where the conversion is.
    fn tell(&mut self) {
        self.told = Instant::now();
        self.at.seconds = self.started.elapsed().as_secs_f64();
        // The pulse tells the same place from now on, and not meanwhile.
        let held = self.pulse.as_ref().map(|(pulse, _)| {
            let mut state = pulse.state.lock().unwrap_or_else(|p| p.into_inner());
            state.0 = self.at.clone();
            state
        });
        if let Some(p) = &self.progress
            && !(p.0)(&self.at)
        {
            self.cancelled = true;
        }
        drop(held);
    }
    pub fn command(&mut self, command: &Value) -> Result<Value, String> {
        self.timed(|c| c.command(command))
    }
    pub fn query(&mut self, query: &Value) -> Result<Value, String> {
        self.timed(|c| c.query(query))
    }
    pub fn brep(&mut self, body: &str) -> Result<Vec<u8>, String> {
        self.timed(|c| c.brep(body))
    }
}

/// How long a phase of the conversion took, all its runs together and
/// with the phases inside it (`plan` holds `plan.shares`).
#[derive(Debug, Clone, Default, Serialize)]
pub struct Phase {
    pub name: String,
    /// Wall clock, seconds.
    pub seconds: f64,
    /// Commands and queries of the document, and the seconds they took.
    pub calls: usize,
    pub cad_seconds: f64,
}

/// What a plane cuts of a body, in the plane's coordinates.
#[derive(Debug, Clone, Default)]
pub struct Section {
    /// Lines, arcs and whole circles.
    pub curves: Vec<Segment>,
    /// Ellipses and splines, exact.
    pub free: Vec<Free<P2>>,
    /// The areas the curves enclose, as the sketch parts them: an area
    /// inside another is one of its own and a hole in the other. Whether
    /// an area is material the section does not tell.
    pub regions: Vec<Region>,
}

/// An area of a section.
#[derive(Debug, Clone, Copy)]
pub struct Region {
    pub area: f64,
    /// Its centre of area; outside it where it is a ring.
    pub center: P2,
    /// Its outline and the outlines of its holes.
    pub loops: usize,
}

pub struct Lab<'a> {
    pub cad: Meter<'a>,
    /// Commands since the document was handed over, to undo trials.
    depth: usize,
    /// One number for each of those commands, never given twice: the
    /// last one tells the state of the document.
    steps: Vec<u64>,
    stepped: u64,
    /// The faces that could not be taken off, by the state of the
    /// document and the feature's definition, with the kernel's reason:
    /// the same feature on the same document fails again
    /// ([`Lab::feature`]).
    refused: std::collections::HashMap<(u64, String), String>,
    phases: Vec<Phase>,
    /// The phases running now, the outer first.
    stack: Vec<String>,
    /// When the time of the whole run and of the body ends, when no new
    /// work is begun on the body, and the seconds the body was given.
    run_end: Option<Instant>,
    body_end: Option<Instant>,
    work_end: Option<Instant>,
    body_budget: f64,
    /// What the body did not get for lack of time: what, what became of
    /// it, why.
    shortfalls: Vec<(String, &'static str, String)>,
    /// Where the features that stay go ([`Lab::ahead_of`]).
    place: Option<Place>,
    /// The features that stay are being made ([`Lab::built`]).
    building: bool,
    /// A time of its own a part of the conversion has ([`Lab::until`]):
    /// no command of it runs past that, where the document can give one up.
    part_end: Option<Instant>,
    /// `MITCAD_RECOGNIZE_TRACE` is set: the phases are printed as they
    /// begin and end, between the calls the program prints.
    tracing: bool,
    /// The plan being read is only of use if it is simpler than one that
    /// explains the whole body ([`Lab::simpler`]): the volume it may
    /// leave unexplained.
    simpler: Option<f64>,
    /// The cost that plan has to stay under ([`Lab::only_cheaper`]).
    cheaper: Option<usize>,
    /// The name of the file a design of one body came from, where that
    /// is a name ([`crate::convert::names::given_name`]): the body's,
    /// where it has none of its own.
    pub file: Option<String>,
}

/// Where in the timeline the features that stay are put: before the
/// features of the bodies that are converted. The features of MitCad that
/// read every body there is (a pattern of features) then never see those
/// bodies, and so are not computed again when they are deleted.
#[derive(Debug, Default)]
struct Place {
    /// The features whose bodies are converted: none that stays refers to
    /// them.
    apart: Vec<String>,
    /// The number of features before the next that stays.
    index: usize,
    /// The undo depths at which a feature went in at or before `index`.
    steps: Vec<usize>,
    /// The undo depths at which a feature that stays had to go to the end
    /// of the timeline.
    late: Vec<usize>,
}

/// Whether a definition names one of the features: `F1`, a body `F1.b0`,
/// a face or edge `F1:import(3)`, also inside another name. Long texts
/// (a stored solid) are not looked at.
fn names_one_of(def: &Value, features: &[String]) -> bool {
    match def {
        Value::String(s) if s.len() <= 512 => features.iter().any(|f| {
            s.match_indices(f.as_str()).any(|(at, _)| {
                let before = s[..at].chars().next_back();
                let after = s[at + f.len()..].chars().next();
                !before.is_some_and(|c| c.is_ascii_alphanumeric() || c == '_')
                    && !after.is_some_and(|c| c.is_ascii_alphanumeric() || c == '_')
            })
        }),
        Value::Array(list) => list.iter().any(|v| names_one_of(v, features)),
        Value::Object(map) => map.values().any(|v| names_one_of(v, features)),
        _ => false,
    }
}

fn vec3(v: &Value) -> Vec3 {
    let g = |i: usize| v[i].as_f64().unwrap_or(0.0);
    [g(0), g(1), g(2)]
}

fn base64(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for c in bytes.chunks(3) {
        let n = (u32::from(c[0]) << 16)
            | (u32::from(*c.get(1).unwrap_or(&0)) << 8)
            | u32::from(*c.get(2).unwrap_or(&0));
        for k in 0..4 {
            out.push(if k <= c.len() {
                DIGITS[(n >> (18 - 6 * k)) as usize & 63] as char
            } else {
                '='
            });
        }
    }
    out
}

impl<'a> Lab<'a> {
    pub fn new(cad: &'a mut dyn Cad) -> Self {
        Self {
            cad: Meter {
                inner: cad,
                calls: 0,
                seconds: 0.0,
                progress: None,
                at: Event::default(),
                started: Instant::now(),
                told: Instant::now(),
                cancelled: false,
                pulse: None,
            },
            depth: 0,
            steps: Vec::new(),
            stepped: 0,
            refused: Default::default(),
            phases: Vec::new(),
            stack: Vec::new(),
            run_end: None,
            body_end: None,
            work_end: None,
            body_budget: 0.0,
            shortfalls: Vec::new(),
            place: None,
            building: false,
            part_end: None,
            tracing: std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some(),
            simpler: None,
            cheaper: None,
            file: None,
        }
    }
    /// Runs the reading of a plan that is only of use if it is simpler
    /// than one that already explains the whole body. `left`: the volume
    /// it may leave unexplained and still be taken. While it runs
    /// [`Lab::simpler`] tells that volume: the reading ends once more is
    /// left, and a lump is not read as a body of its own (the costliest
    /// tool to look for, and never a simple one).
    pub fn only_simpler<T>(&mut self, left: f64, run: impl FnOnce(&mut Self) -> T) -> T {
        let was = self.simpler.replace(left);
        let out = run(self);
        self.simpler = was;
        out
    }
    /// As [`Lab::only_simpler`], for a base along another direction than
    /// the one whose plan explains the whole body: that plan's cost
    /// ([`crate::plan::Plan::cost`]) is known, so this reading also ends
    /// once its tools cost as much.
    pub fn only_cheaper<T>(
        &mut self,
        left: f64,
        cost: usize,
        run: impl FnOnce(&mut Self) -> T,
    ) -> T {
        let was = self.cheaper.replace(cost);
        let out = self.only_simpler(left, run);
        self.cheaper = was;
        out
    }
    /// The cost the plan being read has to stay under.
    pub fn cheaper(&self) -> Option<usize> {
        self.cheaper
    }
    /// The volume the plan being read may leave unexplained, where only
    /// a simpler plan than one there is is looked for.
    pub fn simpler(&self) -> Option<f64> {
        self.simpler
    }
    /// From now on the features that stay ([`Lab::built`]) go before the
    /// features of the bodies that are converted, where the design allows
    /// it: those features and all after them are imported solids (`base`
    /// features), the marker is at the end. Else, and for a feature that
    /// refers to one of them, they go to the end of the timeline as ever.
    pub fn ahead_of(&mut self, bodies: &[String]) -> Result<(), String> {
        self.place = None;
        let mut apart: Vec<String> = bodies
            .iter()
            .filter_map(|b| b.split('.').next().map(str::to_owned))
            .collect();
        apart.sort_unstable();
        apart.dedup();
        let timeline = self.cad.query(&json!({"query": "timeline"}))?;
        let Some(features) = timeline["features"].as_array() else {
            return Ok(());
        };
        let uid = |f: &Value| f["uid"].as_str().unwrap_or_default().to_owned();
        let Some(index) = features.iter().position(|f| apart.contains(&uid(f))) else {
            return Ok(());
        };
        let at_end = timeline["marker"]
            .as_u64()
            .is_none_or(|m| m as usize == features.len());
        if at_end && features[index..].iter().all(|f| f["type"] == "base") {
            // None of the solids after it is seen by what goes before.
            apart.extend(features[index..].iter().map(uid));
            apart.sort_unstable();
            apart.dedup();
            self.place = Some(Place {
                apart,
                index,
                ..Place::default()
            });
        }
        Ok(())
    }
    /// Runs a part of the conversion whose features stay in the design:
    /// they go where [`Lab::ahead_of`] said. Trials inside it that read
    /// the converted bodies go to the end as ever.
    pub fn built<T>(&mut self, run: impl FnOnce(&mut Self) -> T) -> T {
        let was = std::mem::replace(&mut self.building, true);
        let out = run(self);
        self.building = was;
        out
    }
    /// The same for a part that only tries: its features go to the end.
    fn tried<T>(&mut self, run: impl FnOnce(&mut Self) -> T) -> T {
        let was = std::mem::replace(&mut self.building, false);
        let out = run(self);
        self.building = was;
        out
    }
    /// How many features that stay went to the end of the timeline, after
    /// the bodies that are converted: deleting those computes them again.
    pub fn late(&self) -> Option<usize> {
        self.place.as_ref().map(|p| p.late.len())
    }
    /// The seconds the whole conversion may take (0: as long as it needs)
    /// and who is told where it is.
    pub fn watch(&mut self, seconds: f64, progress: Option<Progress>) {
        self.cad.started = Instant::now();
        self.cad.at.budget = seconds.max(0.0);
        self.cad.progress = progress;
        self.cad.wake();
        self.run_end = (seconds > 0.0).then(|| self.cad.started + Duration::from_secs_f64(seconds));
    }
    /// A body begins: its name, its number from 1 of how many, and the
    /// seconds it may take (0: what the run has left).
    pub fn body(&mut self, name: &str, index: usize, of: usize, seconds: f64) {
        self.cad.at.body = name.to_owned();
        self.cad.at.index = index;
        self.cad.at.of = of;
        self.cad.at.phase.clear();
        self.body_budget = seconds.max(0.0);
        let now = Instant::now();
        self.body_end = (seconds > 0.0).then(|| now + Duration::from_secs_f64(seconds));
        self.work_end = (seconds > 0.0).then(|| now + Duration::from_secs_f64(WORK * seconds));
        self.shortfalls.clear();
        self.cad.tell();
    }
    /// The bodies are done: what follows is for all of them.
    pub fn bodies_done(&mut self) {
        self.cad.at.body.clear();
        self.body_end = None;
        self.work_end = None;
        self.body_budget = 0.0;
    }
    /// The progress asked to stop.
    pub fn cancelled(&self) -> bool {
        self.cad.cancelled
    }
    /// Seconds left for the body, or for the run where the body has no
    /// time of its own; `None` without a limit. Negative once it is over.
    pub fn time_left(&self) -> Option<f64> {
        let now = Instant::now();
        [self.body_end, self.run_end]
            .into_iter()
            .flatten()
            .map(|end| {
                if end > now {
                    (end - now).as_secs_f64()
                } else {
                    -(now - end).as_secs_f64()
                }
            })
            .reduce(f64::min)
    }
    /// Seconds left of the conversion's time, `None` without a limit;
    /// never negative.
    pub fn run_left(&self) -> Option<f64> {
        self.run_end
            .map(|end| end.saturating_duration_since(Instant::now()).as_secs_f64())
    }
    /// The time of the run is over.
    pub fn run_over(&self) -> bool {
        self.cad.cancelled || self.run_end.is_some_and(|end| Instant::now() >= end)
    }
    /// The time for new work is over, or the conversion was stopped:
    /// nothing new is begun, the body is ended with what it has.
    pub fn out_of_time(&self) -> bool {
        let now = Instant::now();
        self.cad.cancelled
            || [self.work_end, self.run_end]
                .into_iter()
                .flatten()
                .any(|end| now >= end)
    }
    /// Why, for the report.
    pub fn time_message(&self) -> String {
        if self.cad.cancelled {
            CANCELLED.to_owned()
        } else if self.run_over() || self.body_budget <= 0.0 {
            format!("the conversion's {:.0} s were over", self.cad.at.budget)
        } else {
            format!("the body's {:.0} s were not enough", self.body_budget)
        }
    }
    /// Notes what the body did not get for lack of time.
    pub fn shortfall(&mut self, what: String, to: &'static str) {
        let why = self.time_message();
        self.shortfalls.push((what, to, why));
    }
    pub fn take_shortfalls(&mut self) -> Vec<(String, &'static str, String)> {
        std::mem::take(&mut self.shortfalls)
    }
    /// The time the next command may take: what is left, and a little
    /// more once that is over, so that the body can be ended in order.
    fn allow(&mut self) {
        let whole = self.time_left().map(|left| {
            let budget = if self.body_budget > 0.0 {
                self.body_budget
            } else {
                self.cad.at.budget
            };
            left.max(grace(budget))
        });
        // A part's own time: one command may take half of what is left
        // of it, so that one the kernel does not finish leaves time for
        // the next; a tenth of a minute at least.
        let part = self.part_end.map(|end| {
            (0.5 * end.saturating_duration_since(Instant::now()).as_secs_f64()).max(6.0)
        });
        match (whole, part) {
            (Some(a), Some(b)) => self.cad.inner.limit(Some(a.min(b))),
            (Some(a), None) | (None, Some(a)) => self.cad.inner.limit(Some(a)),
            (None, None) => {}
        }
    }
    /// Runs a part of the conversion that has a time of its own: none of
    /// its commands runs past `end` where the document can give a command
    /// up (the document of the application can, a server's cannot).
    pub fn until<T>(&mut self, end: Instant, run: impl FnOnce(&mut Self) -> T) -> T {
        let was = self.part_end.replace(end);
        let out = run(self);
        self.part_end = was;
        if was.is_none() && self.time_left().is_none() {
            self.cad.inner.limit(None);
        }
        out
    }
    /// Runs a part of the conversion and adds its time to the phase of
    /// that name. Phases may lie in one another; name the inner ones after
    /// the outer (`plan.shares`).
    pub fn phase<T>(&mut self, name: &str, run: impl FnOnce(&mut Self) -> T) -> T {
        let (start, calls, seconds) = (Instant::now(), self.cad.calls, self.cad.seconds);
        self.stack.push(name.to_owned());
        if self.tracing {
            eprintln!("phase begins {name}");
        }
        if self.cad.at.phase != name {
            self.cad.at.phase = name.to_owned();
            self.cad.tell();
        }
        let out = run(self);
        self.stack.pop();
        if self.tracing {
            eprintln!("phase ends {name}");
        }
        if let Some(outer) = self.stack.last() {
            self.cad.at.phase.clone_from(outer);
        }
        let at = match self.phases.iter().position(|p| p.name == name) {
            Some(at) => at,
            None => {
                self.phases.push(Phase {
                    name: name.to_owned(),
                    ..Phase::default()
                });
                self.phases.len() - 1
            }
        };
        let p = &mut self.phases[at];
        p.seconds += start.elapsed().as_secs_f64();
        p.calls += self.cad.calls - calls;
        p.cad_seconds += self.cad.seconds - seconds;
        out
    }
    /// The phases since the last call, in the order they first ended.
    pub fn take_phases(&mut self) -> Vec<Phase> {
        std::mem::take(&mut self.phases)
    }
    pub fn mark(&self) -> usize {
        self.depth
    }
    /// Undoes everything since the mark.
    pub fn back(&mut self, mark: usize) -> Result<(), String> {
        if self.depth > mark
            && (self.run_end.is_some() || self.body_end.is_some() || self.part_end.is_some())
        {
            // An undo is never given up: the document must be as it was.
            self.cad.inner.limit(None);
        }
        while self.depth > mark {
            self.cad.command(&json!({"cmd": "undo"}))?;
            if let Some(p) = &mut self.place
                && p.steps.last() == Some(&self.depth)
            {
                p.steps.pop();
                p.index -= 1;
            }
            if let Some(p) = &mut self.place
                && p.late.last() == Some(&self.depth)
            {
                p.late.pop();
            }
            self.depth -= 1;
            self.steps.pop();
        }
        Ok(())
    }
    /// Runs a command that makes one undo step.
    pub fn run(&mut self, command: Value) -> Result<Value, String> {
        if self.cad.cancelled {
            return Err(CANCELLED.to_owned());
        }
        self.allow();
        let result = self.cad.command(&command)?;
        self.depth += 1;
        self.stepped += 1;
        self.steps.push(self.stepped);
        Ok(result)
    }
    /// Adds a feature; one that fails is undone and is an error.
    pub fn feature(&mut self, name: &str, def: Value) -> Result<String, String> {
        let at = match &self.place {
            Some(p) if self.building && !names_one_of(&def, &p.apart) => Some(p.index),
            _ => None,
        };
        self.feature_there(name, def, at)
    }
    /// Adds a feature that stays before the feature of that uid, which
    /// was made before: a plain solid before the sector is cut.
    pub fn feature_before(&mut self, name: &str, def: Value, uid: &str) -> Result<String, String> {
        let timeline = self.cad.query(&json!({"query": "timeline"}))?;
        let at = timeline["features"]
            .as_array()
            .and_then(|l| l.iter().position(|f| f["uid"] == uid))
            .ok_or_else(|| format!("{uid} is no feature"))?;
        self.feature_there(name, def, Some(at))
    }
    /// The feature that has the name, if there is one.
    pub fn feature_named(&mut self, name: &str) -> Result<Option<String>, String> {
        let timeline = self.cad.query(&json!({"query": "timeline"}))?;
        Ok(timeline["features"].as_array().and_then(|l| {
            l.iter()
                .find(|f| f["name"] == name)
                .and_then(|f| f["uid"].as_str().map(str::to_owned))
        }))
    }
    fn feature_there(
        &mut self,
        name: &str,
        def: Value,
        at: Option<usize>,
    ) -> Result<String, String> {
        // Faces that could not be taken off this very document cannot be
        // now: a body is read along several directions, and each tries
        // the faces that are roundings for it, many of them the same.
        // Only where no time is set that could have ended the call, and
        // the call was short of the time the kernel itself gives one.
        let state = (
            self.steps.last().copied().unwrap_or(0),
            (def["type"] == "delete_face" && at.is_none()).then(|| def.to_string()),
        );
        if let (state, Some(def)) = &state
            && let Some(e) = self.refused.get(&(*state, def.clone()))
        {
            crate::convert::trace("  these faces could not be taken off before");
            return Err(e.clone());
        }
        let unlimited = self.part_end.is_none() && self.time_left().is_none();
        let began = Instant::now();
        let mut command = json!({"cmd": "add_feature", "def": def});
        if !name.is_empty() {
            command["name"] = json!(name);
        }
        let mut placed = at;
        let result = match at {
            Some(index) => {
                let mut there = command.clone();
                there["index"] = json!(index);
                match self.run(there) {
                    // Refused there (it reads what comes later): at the
                    // end, as ever.
                    Err(_) if !self.cad.cancelled => {
                        placed = None;
                        self.run(command)?
                    }
                    other => other?,
                }
            }
            None => self.run(command)?,
        };
        match (&mut self.place, placed) {
            (Some(p), Some(index)) if index <= p.index => {
                p.index += 1;
                p.steps.push(self.depth);
            }
            (Some(p), None) if self.building => p.late.push(self.depth),
            _ => {}
        }
        let uid = result["uid"].as_str().unwrap_or_default().to_owned();
        if let Some(e) = result["error"].as_str() {
            let e = e.to_owned();
            self.back(self.depth - 1)?;
            if let (state, Some(def)) = state
                && unlimited
                && began.elapsed().as_secs_f64() < 0.25 * crate::fillet_seconds() as f64
            {
                self.refused.insert((state, def), e.clone());
            }
            return Err(e);
        }
        Ok(uid)
    }
    pub fn bodies(&mut self) -> Result<Vec<BodyInfo>, String> {
        let answer = self
            .cad
            .query(&json!({"query": "bodies", "properties": true}))?;
        let list = answer
            .as_array()
            .or_else(|| answer["bodies"].as_array())
            .cloned()
            .unwrap_or_default();
        Ok(list
            .iter()
            .map(|b| BodyInfo {
                uid: b["uid"].as_str().unwrap_or_default().to_owned(),
                name: b["name"].as_str().unwrap_or_default().to_owned(),
                volume: b["volume"].as_f64().unwrap_or(0.0),
                area: b["area"].as_f64().unwrap_or(0.0),
                center: vec3(if b["center"].is_array() {
                    &b["center"]
                } else {
                    &b["center_of_mass"]
                }),
                solid: b["kind"].as_str() == Some("solid"),
            })
            .collect())
    }
    /// A body as it is, as the `brep` of a base feature.
    pub fn freeze(&mut self, body: &str) -> Result<Value, String> {
        let bytes = self.cad.brep(body)?;
        Ok(
            json!({"format": "occt", "compression": "none", "size": bytes.len(), "data": base64(&bytes)}),
        )
    }
    pub fn volume(&mut self, body: &str) -> Result<f64, String> {
        let m = self
            .cad
            .query(&json!({"query": "measure", "a": {"body": body}}))?;
        m["a"]["volume"]
            .as_f64()
            .ok_or_else(|| format!("{body} has no volume"))
    }
    /// The bodies a feature made.
    pub fn made(&mut self, feature: &str) -> Result<Vec<String>, String> {
        let own = format!("{feature}.");
        Ok(self
            .uids()?
            .into_iter()
            .filter(|u| u.starts_with(&own))
            .collect())
    }
    /// The bodies there are, without their properties.
    pub fn uids(&mut self) -> Result<Vec<String>, String> {
        Ok(self.boxes()?.into_iter().map(|b| b.0).collect())
    }
    fn boxes(&mut self) -> Result<Vec<(String, Vec3, Vec3)>, String> {
        let answer = self.cad.query(&json!({"query": "bodies", "bbox": true}))?;
        let list = answer
            .as_array()
            .or_else(|| answer["bodies"].as_array())
            .cloned()
            .unwrap_or_default();
        Ok(list
            .iter()
            .map(|b| {
                (
                    b["uid"].as_str().unwrap_or_default().to_owned(),
                    vec3(&b["bbox"]["min"]),
                    vec3(&b["bbox"]["max"]),
                )
            })
            .collect())
    }
    pub fn volumes(&mut self, bodies: &[String]) -> Result<f64, String> {
        bodies.iter().map(|b| self.volume(b)).sum()
    }
    /// The volume the bodies of one list share with those of another.
    pub fn overlaps(&mut self, a: &[String], b: &[String]) -> Result<f64, String> {
        let mut sum = 0.0;
        for x in a {
            for y in b {
                sum += self.overlap(x, y)?;
            }
        }
        Ok(sum)
    }
    /// The volume bodies share with another whose faces lie on none of
    /// theirs.
    pub fn interference(&mut self, a: &[String], b: &str) -> Result<f64, String> {
        let mut sum = 0.0;
        for x in a {
            let r = self
                .cad
                .query(&json!({"query": "interference", "bodies": [x, b], "min_volume": 1e-9}))?;
            sum += r["pairs"].as_array().map_or(0.0, |p| {
                p.iter().filter_map(|x| x["volume"].as_f64()).sum::<f64>()
            });
        }
        Ok(sum)
    }
    /// The volume two bodies share.
    pub fn overlap(&mut self, a: &str, b: &str) -> Result<f64, String> {
        self.shared(a, b, true, ["cut", "intersect"])
    }
    /// The volume two bodies share that are meant to be one and the same
    /// (the made body and the imported one): what they have in common
    /// before what one leaves of the other, which is the boolean that
    /// fails where the two are alike all over (and takes as long as the
    /// other before it does). `plain`: the plain common volume is asked
    /// first, as [`Lab::overlap`] does; not for bodies of which it is
    /// known to find nothing.
    pub fn alike(&mut self, a: &str, b: &str, plain: bool) -> Result<f64, String> {
        self.shared(a, b, plain, ["intersect", "cut"])
    }
    fn shared(
        &mut self,
        a: &str,
        b: &str,
        plain: bool,
        operations: [&str; 2],
    ) -> Result<f64, String> {
        let shared: f64 = if plain {
            self.cad
                .query(&json!({"query": "interference", "bodies": [a, b], "min_volume": 1e-9}))
                .ok()
                .and_then(|r| {
                    r["pairs"]
                        .as_array()
                        .map(|p| p.iter().filter_map(|x| x["volume"].as_f64()).sum())
                })
                .unwrap_or(0.0)
        } else {
            0.0
        };
        if shared > 0.0 {
            return Ok(shared);
        }
        // Bodies with faces that lie on one another can come out as apart,
        // or as no result: then what one leaves of the other tells.
        let list = self.boxes()?;
        let (Some(p), Some(q)) = (
            list.iter().find(|x| x.0 == a),
            list.iter().find(|x| x.0 == b),
        ) else {
            return Err("no such body".to_owned());
        };
        if (0..3).any(|i| p.1[i] > q.2[i] || q.1[i] > p.2[i]) {
            return Ok(0.0);
        }
        let v = self.volume(a)?;
        // What the first has left without the second; where that boolean
        // fails (bodies alike all over), what the two have in common.
        let mut failed = String::new();
        for operation in operations {
            let mark = self.mark();
            let made = self.feature(
                "",
                json!({"type": "combine", "target": a, "tools": [b], "operation": operation, "keep_tools": true}),
            );
            let left = match made {
                Ok(uid) => {
                    let own = format!("{uid}.");
                    let left: Vec<String> = self
                        .uids()?
                        .into_iter()
                        .filter(|x| x == a || x.starts_with(&own))
                        .collect();
                    self.volumes(&left)
                }
                Err(e) => Err(e),
            };
            self.back(mark)?;
            match left {
                Ok(left) if operation == "cut" => return Ok((v - left).max(0.0)),
                Ok(left) => return Ok(left.min(v)),
                Err(e) => {
                    if self.cad.cancelled || self.out_of_time() {
                        return Err(e);
                    }
                    if failed.is_empty() {
                        failed = e;
                    }
                }
            }
        }
        Err(failed)
    }
    pub fn shape(&mut self, body: &str) -> Result<Shape, String> {
        let mut read = |what: &str| -> Result<Value, String> {
            let mut all = Vec::new();
            loop {
                let page = self.cad.query(&json!({
                    "query": what, "body": body, "geometry": true, "offset": all.len(), "limit": 400
                }))?;
                let list = page[what].as_array().cloned().unwrap_or_default();
                let total = page["total"].as_u64().unwrap_or(0) as usize;
                if list.is_empty() {
                    break;
                }
                all.extend(list);
                if all.len() >= total {
                    break;
                }
            }
            Ok(Value::Array(all))
        };
        let faces = read("faces")?;
        let edges = read("edges")?;
        Ok(Shape::read(&faces, &edges))
    }
    /// Fills in the free curves of a body's free-form faces that lie in a
    /// plane through the axis or square to it.
    pub fn trace(&mut self, body: &str, shape: &mut Shape, axis: &Axis) -> Result<(), String> {
        self.tried(|lab| lab.trace_edges(body, shape, axis))
    }
    fn trace_edges(&mut self, body: &str, shape: &mut Shape, axis: &Axis) -> Result<(), String> {
        let mark = self.mark();
        let mut wanted: Vec<(usize, Plane)> = Vec::new();
        for (i, e) in shape.edges.iter().enumerate() {
            if e.line
                || e.circle.is_some()
                || !e
                    .faces
                    .iter()
                    .any(|&f| shape.faces[f].surface == Surface::Other)
            {
                continue;
            }
            let (p, q) = (axis.sr(e.start), axis.sr(e.end));
            let far = if p[1] > q[1] { e.start } else { e.end };
            if axis.distance(far) < LINEAR {
                continue;
            }
            let out = unit(sub(far, axis.at(axis.sr(far)[0])));
            let plane = Plane {
                origin: axis.origin,
                x: axis.dir,
                y: out,
            };
            if crate::turned::in_meridian(&[e.start, e.end], axis) {
                wanted.push((i, plane));
            } else if (p[0] - q[0]).abs() < LINEAR {
                wanted.push((
                    i,
                    Plane {
                        origin: axis.at(p[0]),
                        x: out,
                        y: cross(axis.dir, out),
                    },
                ));
            }
        }
        for (i, plane) in wanted.into_iter().take(400) {
            let points = (|| -> Result<Free<P2>, String> {
                let p = self.feature("", plane.fixed())?;
                let s = self.feature("", json!({"type": "sketch", "plane": p, "entities": []}))?;
                self.run(json!({"cmd": "sketch.project", "sketch": s, "source": shape.edges[i].name, "body": body}))?;
                let sketch = self.cad.query(&json!({"query": "sketch", "uid": s}))?;
                sketch["entities"]
                    .as_array()
                    .and_then(|l| l.iter().find_map(crate::curves::free))
                    .ok_or_else(|| "no free curve".to_owned())
            })();
            self.back(mark)?;
            let Ok(free) = points else { continue };
            // In the plane, else it would be shorter there.
            let e = &mut shape.edges[i];
            if (crate::curves::length(&free.points) - e.length).abs() < 1e-3 * e.length {
                e.free =
                    Some(free.map(&|p: P2| {
                        add(plane.origin, add(mul(plane.x, p[0]), mul(plane.y, p[1])))
                    }));
            }
        }
        Ok(())
    }
    /// The curves where a plane cuts a body: the only way to the form of a
    /// free-form face. Works on any body there is, trial bodies too; all
    /// it makes is undone. A plane that misses the body gives an empty
    /// section.
    pub fn section(&mut self, body: &str, plane: &Plane) -> Result<Section, String> {
        self.tried(|lab| lab.section_cut(body, plane))
    }
    fn section_cut(&mut self, body: &str, plane: &Plane) -> Result<Section, String> {
        let mark = self.mark();
        let read = (|| -> Result<Value, String> {
            let p = self.feature("", plane.fixed())?;
            let s = self.feature("", json!({"type": "sketch", "plane": p, "entities": []}))?;
            self.run(json!({"cmd": "sketch.project", "sketch": s, "body": body, "section": true}))?;
            self.cad.query(&json!({"query": "sketch", "uid": s}))
        })();
        self.back(mark)?;
        let sketch = match read {
            Ok(sketch) => sketch,
            Err(e) if e.contains("does not cut") => return Ok(Section::default()),
            Err(e) => return Err(e),
        };
        let mut section = Section::default();
        let p2 = |v: &Value| -> Option<P2> { Some([v[0].as_f64()?, v[1].as_f64()?]) };
        for e in sketch["entities"].as_array().into_iter().flatten() {
            let g = &e["geometry"];
            match e["type"].as_str() {
                Some("line") => {
                    if let (Some(a), Some(b)) = (p2(&g["start"]), p2(&g["end"])) {
                        section.curves.push(Segment::line(a, b));
                    }
                }
                Some("arc") => {
                    // Counter-clockwise from its start to its end, as the
                    // sketch has them.
                    if let (Some(center), Some(a), Some(b), Some(radius)) = (
                        p2(&g["center"]),
                        p2(&g["start"]),
                        p2(&g["end"]),
                        g["radius"].as_f64(),
                    ) {
                        section.curves.push(Segment {
                            a,
                            b,
                            curve: crate::arrangement::Curve::Arc { center, radius },
                        });
                    }
                }
                Some("circle") => {
                    if let (Some(center), Some(radius)) = (p2(&g["center"]), g["radius"].as_f64()) {
                        section.curves.push(Segment::arc(
                            center,
                            radius,
                            0.0,
                            std::f64::consts::TAU,
                        ));
                    }
                }
                _ => section.free.extend(crate::curves::free(e)),
            }
        }
        for r in sketch["regions"].as_array().into_iter().flatten() {
            if let (Some(area), Some(center)) = (r["area"].as_f64(), p2(&r["centroid"])) {
                section.regions.push(Region {
                    area,
                    center,
                    loops: r["loops"].as_array().map_or(1, Vec::len),
                });
            }
        }
        Ok(section)
    }
    /// The keys of the sketch's regions that hold the points.
    pub fn regions(&mut self, sketch: &str, points: &[P2]) -> Result<Vec<Value>, String> {
        let mut keys: Vec<Value> = Vec::new();
        for p in points {
            let r = self
                .cad
                .query(&json!({"query": "profiles", "sketch": sketch, "point": p}))?;
            let list = r
                .as_array()
                .or_else(|| r["profiles"].as_array())
                .cloned()
                .unwrap_or_default();
            for x in list {
                let key = json!({"sketch": sketch, "region": x["region"]});
                if x["region"].is_string() && !keys.contains(&key) {
                    keys.push(key);
                }
            }
        }
        if keys.is_empty() {
            return Err(format!("{sketch} has no area at the points"));
        }
        Ok(keys)
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::time::Duration;

    use serde_json::{Value, json};

    use super::{CANCELLED, Cad, Event, Lab, Progress};

    /// A document that does nothing and notes the limits it is given.
    #[derive(Default)]
    struct Idle {
        limits: Vec<Option<f64>>,
    }

    impl Cad for Idle {
        fn command(&mut self, _: &Value) -> Result<Value, String> {
            Ok(Value::Null)
        }
        fn query(&mut self, _: &Value) -> Result<Value, String> {
            Ok(Value::Null)
        }
        fn brep(&mut self, _: &str) -> Result<Vec<u8>, String> {
            Ok(Vec::new())
        }
        fn limit(&mut self, seconds: Option<f64>) {
            self.limits.push(seconds);
        }
    }

    #[test]
    fn no_limit_without_a_budget() {
        let mut cad = Idle::default();
        let mut lab = Lab::new(&mut cad);
        lab.watch(0.0, None);
        lab.body("a", 1, 1, 0.0);
        assert!(!lab.out_of_time() && !lab.run_over());
        assert_eq!(lab.time_left(), None);
        lab.run(json!({"cmd": "x"})).unwrap();
        lab.back(0).unwrap();
        drop(lab);
        assert!(cad.limits.is_empty());
    }

    #[test]
    fn new_work_ends_before_the_body_does() {
        let mut cad = Idle::default();
        let mut lab = Lab::new(&mut cad);
        lab.watch(100.0, None);
        lab.body("a", 1, 2, 1.0);
        assert!(!lab.out_of_time());
        std::thread::sleep(Duration::from_millis(620));
        // Past 0.6 of the body's time: nothing new, but the body's time
        // and the run's are not over.
        assert!(lab.out_of_time() && !lab.run_over());
        assert!(lab.time_left().is_some_and(|left| left > 0.0));
        assert!(lab.time_message().contains("the body's"));
        std::thread::sleep(Duration::from_millis(400));
        assert!(lab.time_left().is_some_and(|left| left < 0.0));
        // The next body's share is of the run's time, not of this body's.
        assert!(lab.run_left().is_some_and(|left| left > 90.0));
        // A command still runs, with the least time a command gets, and
        // an undo with none.
        lab.run(json!({"cmd": "x"})).unwrap();
        lab.back(0).unwrap();
        lab.body("b", 2, 2, 50.0);
        assert!(!lab.out_of_time());
        drop(lab);
        assert_eq!(cad.limits, [Some(5.0), None]);
    }

    #[test]
    fn progress_is_told_and_can_stop() {
        let told = Arc::new(AtomicUsize::new(0));
        let count = Arc::clone(&told);
        let progress = Progress(Arc::new(move |e: &Event| {
            count.fetch_add(1, Ordering::Relaxed);
            e.phase != "stop"
        }));
        let mut cad = Idle::default();
        let mut lab = Lab::new(&mut cad);
        lab.watch(0.0, Some(progress));
        lab.body("a", 1, 1, 0.0);
        lab.phase("plan", |lab| {
            lab.phase("plan.tools", |lab| lab.run(json!({"cmd": "x"})))
        })
        .unwrap();
        assert_eq!(told.load(Ordering::Relaxed), 3);
        assert!(!lab.cancelled());
        lab.phase("stop", |_| ());
        assert!(lab.cancelled() && lab.out_of_time());
        assert_eq!(lab.run(json!({"cmd": "x"})), Err(CANCELLED.to_owned()));
        // What was done can still be undone.
        lab.back(0).unwrap();
    }

    /// A document whose commands take a while.
    struct Slow(Duration);

    impl Cad for Slow {
        fn command(&mut self, _: &Value) -> Result<Value, String> {
            std::thread::sleep(self.0);
            Ok(Value::Null)
        }
        fn query(&mut self, _: &Value) -> Result<Value, String> {
            Ok(Value::Null)
        }
        fn brep(&mut self, _: &str) -> Result<Vec<u8>, String> {
            Ok(Vec::new())
        }
    }

    #[test]
    fn progress_is_told_during_a_long_call_and_can_stop_after_it() {
        let told = Arc::new(std::sync::Mutex::new(Vec::new()));
        let seen = Arc::clone(&told);
        let progress = Progress(Arc::new(move |e: &Event| {
            let mut seen = seen.lock().unwrap();
            seen.push((e.phase.clone(), e.seconds));
            // Stops at the second it hears of during the call.
            seen.len() < 4
        }));
        let mut cad = Slow(Duration::from_millis(2600));
        let mut lab = Lab::new(&mut cad);
        lab.watch(0.0, Some(progress));
        lab.body("a", 1, 1, 0.0);
        lab.phase("check", |lab| lab.run(json!({"cmd": "x"})))
            .unwrap();
        let told = told.lock().unwrap().clone();
        // The body, the phase, two beats during the call (after 1 s and
        // 2 s), each with the phase and a later time, then the call's end.
        assert!(told.len() >= 4, "{told:?}");
        assert_eq!(told[2].0, "check");
        assert!(told[2].1 >= 0.9 && told[3].1 > told[2].1 + 0.9, "{told:?}");
        // The second beat asked to stop: known when the call is back.
        assert!(lab.cancelled());
        assert_eq!(lab.run(json!({"cmd": "x"})), Err(CANCELLED.to_owned()));
    }

    /// A document that refuses every feature and counts them.
    #[derive(Default)]
    struct Refusing(usize);

    impl Cad for Refusing {
        fn command(&mut self, command: &Value) -> Result<Value, String> {
            if command["cmd"] == "add_feature" {
                self.0 += 1;
                return Ok(json!({"uid": "F1", "error": "no"}));
            }
            Ok(Value::Null)
        }
        fn query(&mut self, _: &Value) -> Result<Value, String> {
            Ok(Value::Null)
        }
        fn brep(&mut self, _: &str) -> Result<Vec<u8>, String> {
            Ok(Vec::new())
        }
    }

    #[test]
    fn faces_that_did_not_come_off_are_not_tried_again_on_the_same_document() {
        let mut cad = Refusing::default();
        {
            let mut lab = Lab::new(&mut cad);
            let def = json!({"type": "delete_face", "body": "b", "faces": ["f"]});
            assert_eq!(lab.feature("", def.clone()), Err("no".to_owned()));
            assert_eq!(lab.feature("", def.clone()), Err("no".to_owned()));
            // Another document after a command, the same again once it
            // is undone; another feature is always tried.
            let mark = lab.mark();
            lab.run(json!({"cmd": "x"})).unwrap();
            assert_eq!(lab.feature("", def.clone()), Err("no".to_owned()));
            lab.back(mark).unwrap();
            assert_eq!(lab.feature("", def), Err("no".to_owned()));
            let other = json!({"type": "fillet"});
            assert_eq!(lab.feature("", other.clone()), Err("no".to_owned()));
            assert_eq!(lab.feature("", other), Err("no".to_owned()));
        }
        assert_eq!(cad.0, 4);
    }

    #[test]
    fn base64_pads_its_end() {
        for (text, code) in [
            ("", ""),
            ("f", "Zg=="),
            ("fo", "Zm8="),
            ("foo", "Zm9v"),
            ("foob", "Zm9vYg=="),
        ] {
            assert_eq!(super::base64(text.as_bytes()), code);
        }
    }
}
