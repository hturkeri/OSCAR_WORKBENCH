// SPDX-License-Identifier: MIT
//! `mitcad-recognize <file.step> [--out <file.mitcad>] [--cli <mitcad-cli>]
//! [--report <report.json>] [--seconds <s>] [--body-seconds <s>]
//! [--jobs <n>] [--quiet]`: the conversion as a client of a headless
//! MitCad MCP server. Works with a MitCad that has no such command itself.
//!
//! `--seconds` is the time the conversion may take, `--body-seconds` one
//! body: when it is over a body is ended with what was recognised, and
//! the report says so. `--jobs` servers plan the bodies side by side (of
//! use for a file of several bodies); the first builds the features.
//! Where the conversion is goes to the error output; `--quiet` leaves it.
//!
//! `--section ox,oy,oz,xx,xy,xz,yx,yy,yz [--body <uid>]` converts nothing:
//! it prints what that plane cuts of the body (the first solid), as JSON.

use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};
use std::sync::{Arc, Mutex};

use mitcad_recognize::{Cad, Event, Options, Planned, Progress, convert_planned, plan_ahead};
use serde_json::{Value, json};

struct Server {
    child: Child,
    input: ChildStdin,
    output: BufReader<ChildStdout>,
    next: u64,
    document: String,
    folder: PathBuf,
    trace: bool,
}

impl Server {
    /// `limit`: the seconds after which the server gives up a call of its
    /// geometry kernel that may not return (its own choice when `None`).
    fn start(cli: &str, folder: &Path, limit: Option<f64>) -> Result<Self, String> {
        let mut command = Command::new(cli);
        if let Some(limit) = limit {
            command.env("MITCAD_KERNEL_TIME_LIMIT", format!("{limit:.0}"));
        }
        let mut child = command
            .args(["mcp", "--workspace"])
            .arg(folder)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .map_err(|e| format!("{cli}: {e}"))?;
        let input = child.stdin.take().unwrap();
        let output = BufReader::new(child.stdout.take().unwrap());
        let mut server = Self {
            child,
            input,
            output,
            next: 0,
            document: String::new(),
            folder: folder.to_owned(),
            trace: std::env::var_os("MITCAD_RECOGNIZE_TRACE").is_some(),
        };
        server.request(
            "initialize",
            json!({"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "mitcad-recognize", "version": env!("CARGO_PKG_VERSION")}}),
        )?;
        server.send(&json!({"jsonrpc": "2.0", "method": "notifications/initialized"}))?;
        Ok(server)
    }
    fn send(&mut self, message: &Value) -> Result<(), String> {
        writeln!(self.input, "{message}")
            .and_then(|()| self.input.flush())
            .map_err(|e| e.to_string())
    }
    fn request(&mut self, method: &str, params: Value) -> Result<Value, String> {
        self.next += 1;
        let id = self.next;
        self.send(&json!({"jsonrpc": "2.0", "id": id, "method": method, "params": params}))?;
        loop {
            let mut line = String::new();
            if self
                .output
                .read_line(&mut line)
                .map_err(|e| e.to_string())?
                == 0
            {
                return Err("the MitCad server ended".to_owned());
            }
            let Ok(message) = serde_json::from_str::<Value>(&line) else {
                continue;
            };
            if message["id"].as_u64() == Some(id) {
                if message["error"].is_object() {
                    return Err(message["error"]["message"].to_string());
                }
                return Ok(message["result"].clone());
            }
        }
    }
    fn tool(&mut self, name: &str, arguments: Value) -> Result<Value, String> {
        let start = std::time::Instant::now();
        let shown = self.trace.then(|| arguments.to_string());
        let r = self.request("tools/call", json!({"name": name, "arguments": arguments}))?;
        let text = r["content"]
            .as_array()
            .and_then(|c| c.iter().find_map(|x| x["text"].as_str()))
            .unwrap_or("")
            .to_owned();
        if let Some(a) = shown {
            eprintln!(
                "{:6} ms {name} {} -> {}",
                start.elapsed().as_millis(),
                a.chars().take(6000).collect::<String>(),
                text.chars().take(300).collect::<String>()
            );
        }
        let value = if r["structuredContent"].is_null() {
            serde_json::from_str(&text).unwrap_or(Value::Null)
        } else {
            r["structuredContent"].clone()
        };
        if r["isError"].as_bool() == Some(true)
            && value["result"]["uid"].is_null()
            && value["uid"].is_null()
        {
            return Err(text);
        }
        Ok(value)
    }
}

impl Drop for Server {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn unwrap(v: Value) -> Value {
    match v.get("result") {
        Some(r) => r.clone(),
        None => v,
    }
}

impl Cad for Server {
    fn command(&mut self, command: &Value) -> Result<Value, String> {
        let document = self.document.clone();
        self.tool(
            "model_command",
            json!({"document": document, "command": command}),
        )
        .map(unwrap)
    }
    fn query(&mut self, query: &Value) -> Result<Value, String> {
        let document = self.document.clone();
        self.tool("model_query", json!({"document": document, "query": query}))
            .map(unwrap)
    }
    fn brep(&mut self, body: &str) -> Result<Vec<u8>, String> {
        let document = self.document.clone();
        let name = format!(
            "mitcad-recognize-{}-{}.brep",
            std::process::id(),
            self.child.id()
        );
        let file = self.folder.join(&name);
        let made = self.tool(
            "model_export",
            json!({"document": document, "path": name, "format": "brep", "bodies": [body]}),
        );
        let bytes = made.and_then(|_| std::fs::read(&file).map_err(|e| e.to_string()));
        let _ = std::fs::remove_file(&file);
        bytes
    }
}

/// Starts a server on the folder and opens the design in it.
fn open(cli: &str, folder: &Path, name: &str, limit: Option<f64>) -> Result<Server, String> {
    let mut server = Server::start(cli, folder, limit)?;
    let opened = server.tool("document_open", json!({"path": name}))?;
    server.document = opened["document"]
        .as_str()
        .or(opened["handle"].as_str())
        .unwrap_or_default()
        .to_owned();
    Ok(server)
}

/// Prints where the conversion is when the body or the phase changed:
/// the phases of a body in one line.
fn printer() -> Progress {
    let last = Mutex::new((String::new(), String::new()));
    Progress(Arc::new(move |e: &Event| {
        let phase = e.phase.split('.').next().unwrap_or_default();
        let mut last = last.lock().unwrap_or_else(|p| p.into_inner());
        if last.0 != e.body || last.1 != phase {
            let of = if e.budget > 0.0 {
                format!(" of {:.0}", e.budget)
            } else {
                String::new()
            };
            let body = if e.body.is_empty() {
                String::new()
            } else {
                format!(" body {} of {}, {}:", e.index, e.of, e.body)
            };
            let phase = if phase.is_empty() { "begins" } else { phase };
            eprintln!("[{:7.1} s{of}]{body} {phase}", e.seconds);
            *last = (e.body.clone(), phase.to_owned());
        }
        true
    }))
}

/// The plans of the bodies, made by `jobs` servers side by side: this
/// one and others that open the same design.
fn plan_side_by_side(
    first: &mut Server,
    cli: &str,
    name: &str,
    limit: Option<f64>,
    jobs: usize,
    options: &Options,
) -> Vec<Option<Planned>> {
    // The bodies that wait: numbers, filled when the first asks.
    let queue: Mutex<Option<Vec<usize>>> = Mutex::new(None);
    let take = |count: usize| -> Option<usize> {
        let mut queue = queue.lock().unwrap_or_else(|p| p.into_inner());
        queue
            .get_or_insert_with(|| (0..count).rev().collect())
            .pop()
    };
    let folder = first.folder.clone();
    let mut planned: Vec<Option<Planned>> = Vec::new();
    let mut keep = |list: Vec<(usize, Planned)>| {
        for (k, p) in list {
            if planned.len() <= k {
                planned.resize_with(k + 1, || None);
            }
            planned[k] = Some(p);
        }
    };
    std::thread::scope(|scope| {
        let others: Vec<_> = (1..jobs)
            .map(|_| {
                scope.spawn(|| -> Result<Vec<(usize, Planned)>, String> {
                    let mut server = open(cli, &folder, name, limit)?;
                    plan_ahead(&mut server, options, &mut |count| take(count))
                })
            })
            .collect();
        // A server that fails plans nothing: its bodies are planned where
        // they are built.
        match plan_ahead(first, options, &mut |count| take(count)) {
            Ok(list) => keep(list),
            Err(e) => eprintln!("mitcad-recognize: planning ahead: {e}"),
        }
        for o in others {
            match o.join() {
                Ok(Ok(list)) => keep(list),
                Ok(Err(e)) => eprintln!("mitcad-recognize: planning ahead: {e}"),
                Err(_) => eprintln!("mitcad-recognize: a planning server failed"),
            }
        }
    });
    planned
}

fn run() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let (mut step, mut out, mut report) = (None, None, None);
    let (mut section, mut body) = (None, String::new());
    let mut cli = "mitcad-cli".to_owned();
    let mut options = Options::default();
    let (mut jobs, mut quiet) = (1, false);
    while let Some(a) = args.next() {
        let mut value = || args.next().ok_or_else(|| format!("{a} needs a value"));
        let number = |v: String| -> Result<f64, String> {
            v.parse::<f64>()
                .ok()
                .filter(|x| x.is_finite() && *x >= 0.0)
                .ok_or_else(|| format!("{v} is not a number of seconds"))
        };
        match a.as_str() {
            "--out" => out = Some(PathBuf::from(value()?)),
            "--cli" => cli = value()?,
            "--report" => report = Some(PathBuf::from(value()?)),
            "--keep-reference" => options.keep_reference = true,
            "--section" => section = Some(value()?),
            "--body" => body = value()?,
            "--seconds" => options.seconds = number(value()?)?,
            "--body-seconds" => options.body_seconds = number(value()?)?,
            "--jobs" => {
                jobs = value()?
                    .parse::<usize>()
                    .ok()
                    .filter(|n| (1..=64).contains(n))
                    .ok_or("--jobs needs a number from 1 to 64")?;
            }
            "--quiet" => quiet = true,
            _ => step = Some(PathBuf::from(&a)),
        }
    }
    let step = step.ok_or("usage: mitcad-recognize <file.step> [--out <file.mitcad>] [--cli <mitcad-cli>] [--report <report.json>] [--keep-reference] [--seconds <s>] [--body-seconds <s>] [--jobs <n>] [--quiet]")?;
    let out = out.unwrap_or_else(|| step.with_extension("mitcad"));
    let folder = std::path::absolute(&out).map_err(|e| e.to_string())?;
    let folder = folder.parent().unwrap().to_owned();
    if !quiet {
        options.progress = Some(printer());
    }
    // The server imports no files: mitcad-cli does, into the design.
    let imported = Command::new(&cli)
        .arg("import")
        .arg(&step)
        .args(["--structure", "base", "--save"])
        .arg(&out)
        .output()
        .map_err(|e| format!("{cli}: {e}"))?;
    if !imported.status.success() {
        return Err(String::from_utf8_lossy(&imported.stderr).into_owned());
    }
    // The server cannot be told to stop a call. Its kernel gives up the
    // calls that may not return (fillets, faces taken off) after a time
    // set when it starts: a body's time, or a quarter of the conversion's.
    // (An eighth was too little: taking the roundings off a body of many
    // is one call that can take a minute, and when it is given up the
    // body is read with its roundings on, which takes many times as long.)
    let limit = if options.body_seconds > 0.0 {
        Some(options.body_seconds.max(5.0))
    } else if options.seconds > 0.0 {
        Some((options.seconds / 4.0).clamp(5.0, 300.0))
    } else if std::env::var_os("MITCAD_KERNEL_TIME_LIMIT").is_some() {
        None
    } else {
        // Without a time no call may take longer than all the fillets of
        // a body together may: a fillet the kernel does not finish held
        // a conversion for the server's own 300 s.
        Some(mitcad_recognize::fillet_seconds() as f64)
    };
    let name = out.file_name().unwrap().to_string_lossy().into_owned();
    options.file = step.file_stem().map(|s| s.to_string_lossy().into_owned());
    let mut server = open(&cli, &folder, &name, limit)?;
    if let Some(plane) = section {
        let v: Vec<f64> = plane
            .split(',')
            .filter_map(|x| x.trim().parse().ok())
            .collect();
        if v.len() != 9 {
            return Err("--section needs nine numbers: origin, x axis, y axis".to_owned());
        }
        let cut = mitcad_recognize::section(
            &mut server,
            &body,
            [v[0], v[1], v[2]],
            [v[3], v[4], v[5]],
            [v[6], v[7], v[8]],
        )?;
        println!("{cut:#}");
        return Ok(());
    }
    let started = std::time::Instant::now();
    let planned = if jobs > 1 {
        plan_side_by_side(&mut server, &cli, &name, limit, jobs, &options)
    } else {
        Vec::new()
    };
    // The time the plans took is gone.
    let ahead = started.elapsed().as_secs_f64();
    if options.seconds > 0.0 && jobs > 1 {
        options.seconds = (options.seconds - ahead).max(1.0);
    }
    let mut result = convert_planned(&mut server, &options, planned)?;
    if jobs > 1 {
        result.seconds += ahead;
        result.jobs = jobs;
    }
    let document = server.document.clone();
    server.tool(
        "document_save",
        json!({"document": document, "path": name, "overwrite": true}),
    )?;
    if let Some(path) = report {
        let text = serde_json::to_string_pretty(&result).map_err(|e| e.to_string())?;
        std::fs::write(path, text + "\n").map_err(|e| e.to_string())?;
    }
    println!("{}", result.text());
    Ok(())
}

fn main() {
    if let Err(e) = run() {
        eprintln!("mitcad-recognize: {e}");
        std::process::exit(1);
    }
}
