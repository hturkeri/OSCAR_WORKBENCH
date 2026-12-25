// SPDX-License-Identifier: MIT
//! `make_parametric` and `import_parametric`: bodies without history, such
//! as a STEP file's, made again as sketches, features and parameters
//! (`mitcad-recognize`), working in this document.

use serde::Deserialize;
use serde_json::{Value, json};

use mitcad_model_api::{ApiError, DocumentApi};
use mitcad_recognize::{Cad, convert};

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
}

struct Here<'a>(&'a mut mitcad_model::Document<OcctKernel>);

impl Cad for Here<'_> {
    fn command(&mut self, command: &Value) -> Result<Value, String> {
        let text = self
            .0
            .command(&command.to_string())
            .map_err(|e| e.to_string())?;
        serde_json::from_str(&text).map_err(|e| e.to_string())
    }
    fn query(&mut self, query: &Value) -> Result<Value, String> {
        let text = self
            .0
            .query(&query.to_string())
            .map_err(|e| e.to_string())?;
        serde_json::from_str(&text).map_err(|e| e.to_string())
    }
    fn brep(&mut self, body: &str) -> Result<Vec<u8>, String> {
        let file =
            std::env::temp_dir().join(format!("mitcad-parametric-{}.brep", std::process::id()));
        let made = self
            .command(&json!({"cmd": "export", "path": file, "format": "brep", "bodies": [body]}));
        let bytes = made.and_then(|_| std::fs::read(&file).map_err(|e| e.to_string()));
        let _ = std::fs::remove_file(&file);
        bytes
    }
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
        let depth = self.0.undo_depth();
        let label = if import {
            "Import as Features"
        } else {
            "Make Parametric"
        };
        let report = self.0.all_or_nothing(|doc| -> Result<_, ApiError> {
            let mut bodies = options.bodies.clone();
            if let Some(path) = &options.path {
                let made = doc.command(
                    &json!({"cmd": "import_file", "path": path, "structure": "base", "wrap": false}).to_string(),
                )?;
                let made: Value = serde_json::from_str(&made).map_err(|e| ApiError(e.to_string()))?;
                bodies = made["bodies"]
                    .as_array()
                    .map(|l| l.iter().filter_map(|b| b["uid"].as_str().map(str::to_owned)).collect())
                    .unwrap_or_default();
            }
            let options = mitcad_recognize::Options { keep_reference: options.keep_reference, bodies, ..Default::default() };
            convert(&mut Here(doc), &options).map_err(ApiError)
        })?;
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
