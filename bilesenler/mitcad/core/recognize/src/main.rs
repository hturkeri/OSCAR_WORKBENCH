// SPDX-License-Identifier: MIT
//! `mitcad-recognize <file.step> [--out <file.mitcad>] [--cli <mitcad-cli>]
//! [--report <report.json>]`: the conversion as a client of a headless
//! MitCad MCP server. Works with a MitCad that has no such command itself.
//!
//! `--section ox,oy,oz,xx,xy,xz,yx,yy,yz [--body <uid>]` converts nothing:
//! it prints what that plane cuts of the body (the first solid), as JSON.

use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, ChildStdout, Command, Stdio};

use mitcad_recognize::{Cad, Options, convert};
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
    fn start(cli: &str, folder: &Path) -> Result<Self, String> {
        let mut child = Command::new(cli)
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
        let name = format!("mitcad-recognize-{}.brep", std::process::id());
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

fn run() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let (mut step, mut out, mut report) = (None, None, None);
    let (mut section, mut body) = (None, String::new());
    let mut cli = "mitcad-cli".to_owned();
    let mut options = Options::default();
    while let Some(a) = args.next() {
        let mut value = || args.next().ok_or_else(|| format!("{a} needs a value"));
        match a.as_str() {
            "--out" => out = Some(PathBuf::from(value()?)),
            "--cli" => cli = value()?,
            "--report" => report = Some(PathBuf::from(value()?)),
            "--keep-reference" => options.keep_reference = true,
            "--section" => section = Some(value()?),
            "--body" => body = value()?,
            _ => step = Some(PathBuf::from(&a)),
        }
    }
    let step = step.ok_or("usage: mitcad-recognize <file.step> [--out <file.mitcad>] [--cli <mitcad-cli>] [--report <report.json>] [--keep-reference]")?;
    let out = out.unwrap_or_else(|| step.with_extension("mitcad"));
    let folder = std::path::absolute(&out).map_err(|e| e.to_string())?;
    let folder = folder.parent().unwrap().to_owned();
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
    let mut server = Server::start(&cli, &folder)?;
    let name = out.file_name().unwrap().to_string_lossy().into_owned();
    let opened = server.tool("document_open", json!({"path": name}))?;
    server.document = opened["document"]
        .as_str()
        .or(opened["handle"].as_str())
        .unwrap_or_default()
        .to_owned();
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
    let result = convert(&mut server, &options)?;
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
