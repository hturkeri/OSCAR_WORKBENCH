
# polyMesher MCP server: implementation plan

This plan comes from reading the extracted repo and running the installed `mcp` 2.3.0 SDK. Client config formats were checked against the current docs on 2026-12-05.

## 0. Findings that shape the design

**MCP SDK (mcp 2.3.0, Requires-Python >=3.10)**
- I checked these points by running code against the installed SDK.
- `FastMCP` is gone in 2.x. Importing `mcp.server.fastmcp` raises an error. Use `from mcp.server.mcpserver import MCPServer, Context`. Pin `mcp>=2.3,<3`.
- `@server.tool(name=, description=, annotations=ToolAnnotations(readOnlyHint=..., destructiveHint=..., idempotentHint=...))`. `ToolAnnotations` comes from `mcp_types` and takes camelCase kwargs.
- Sync tool functions run in a worker thread (`anyio.to_thread`). Async tools can call `await ctx.report_progress(p, total, message)`.
- Return types:
  - A pydantic model gives an `output_schema` plus `structured_content`.
  - `dict[str, Any]` gives a generic object schema plus `structured_content`.
  - `list` is wrapped as `{"result": [...]}`.
- `raise ToolError(msg)` (from `mcp.server.mcpserver.exceptions`) gives `is_error=True` with the message as text.
- `@server.resource("polymesher://docs/{name}", mime_type=...)` registers a template resource. `@server.prompt()` returns a string or a list of messages.
- The client is `from mcp import Client`. `Client(server_instance)` works in-process; `Client(StdioServerParameters(command, args, env, cwd))` works over stdio.
- Client result attributes are snake_case: `input_schema`, `structured_content`, `is_error`.
- The SDK still negotiates older protocol versions (2024-11-05 and later), so older clients can connect.

**Repo facts**
- `workbench/engines/mesher_cfg.py` uses only the standard library (re, importlib, sys, pathlib). It has `parse_face_lines`, `parse_match_lines`, `label_patches`, `assign_faces`, `replay_labels`, `build_cfg`, `get_key/set_key/drop_keys/set_param/parse_layers/build_layers_line`, `parse_mesher_log`, `load_pmgui`, `cfg_from_state`, `state_from_cfg`, `DEFAULT_TEMPLATE`.
  - Do not import it as `workbench.engines.mesher_cfg`. That runs `workbench/engines/__init__.py`, which imports `.base`, which imports `workbench.core.registry` (not in this copy; would pull in app dependencies).
  - Load it **by file path** with `importlib.util.spec_from_file_location`.
- `mesh_polymesher.py` must not be imported for the same reason. Reuse its ideas instead:
  - exe discovery: the `POLYMESHER` env var, then `<mesher_dir>/polyMesher(.exe)`;
  - running `--tessellate` and parsing its output;
  - the face cache.
- `--list` prints **human-readable** output (`bounding box (...)`, `volume N V=`, a table). The machine-readable `BBOX/VOLUME/FACE/FACEVOL/MATCH` lines come only from `--tessellate step out.vtk [face_identities.txt]`. Use `--tessellate` for geometry inspection.
- Qt-free pmgui modules that are safe to import: `bl_log`, `run_log`, `run_settings`, `bl_settings`, `rev_deps`, `rev_checks`, `rules`, `project_paths`, `meshio_poly`, `foam_binary`, `quality`, `quality_*`.
  - `quality*` and `meshio_poly` need numpy.
  - These import Qt and must never be imported: `ayar_widgets`, `bigmesh`, `bl_widgets`, `icons`, `prefs_dialog`, `ribbon`, `settings`, `theme`, `workflow`, `planar_view`, `revisions`.
- Rich log parser: `pmgui.bl_log.BLLog` (`feed`/`finish`, `stages`, `tetq`, `polyq`, `bl_final`, `planar`, `surf`, `volratio`, `surface_reuse`, `result`, `errors`, `warnings`).
  - Helpers: `summary_warnings(log)`, `write_failure(log)`, `write_failure_text(reason)`, `STAGES/STAGE_TR/STAGE_HELP`.
- Cfg tooling:
  - `pmgui.rev_deps.CFG_RULES` says which keys invalidate the surface and/or volume; `diff_cfg(old, new, kind)` and `parse_cfg` are there too.
  - `pmgui.run_settings.TIPS` holds Turkish tooltips keyed by cfg key.
  - `check_surface`, `check_volume`, `surface_cfg_lines`, `volume_cfg_lines` are in `run_settings`; `check_layers`, `effective_method`, `layer_cfg_lines` are in `bl_settings`.
- Quality API:
  - `pmgui.quality`: `evaluate(mesh, metric_id, Scope(...))` returns a result with `.summary()`, `.histogram()`, `.worst()`; also `list_metrics()` and `DEFAULT_METRICS`.
  - `pmgui.meshio_poly`: `read_openfoam_polymesh`, `validate_mesh`.
  - `pmgui.rev_checks.check_polymesh(dir, deep)` is a cheap structural check.
  - `tools/poly_denetim.denetle()` is an independent audit; `tools/poly_karsilastir.karsilastir(c0, c1)` compares two cases.
- Cfg key truth:
  - `readConfig` (`polyMesher.cpp` lines ~1120-1690) has about 110 `key == "..."` branches.
  - Anything else goes to `pct::readKey` (`pm_captrans.hpp`) or `pmd::readKey` (`pm_dual.hpp`), else it fails with `unknown keyword`.
  - The `.hpp` files are **not in the extracted copy**. The key catalog must work without them.
  - Documentation for the keys is the `//` header in lines 1-325 plus the "cfg anahtarlari" section of `DERLEME.txt`.
- polyMesher has **no `--version`**. The version is inferred from the latest `SURUM_NOTLARI_v*.txt` (now v33.2) plus the exe's sha256 and mtime.
- Log formats:
  - `[STAGE] NAME begin|end <s>s k=v...|skip|fail <reason>`
  - final `RESULT: mesh valid, all quality limits met  (17.1s)`, or `... some cells exceed the quality limits`, `MESH INVALID`, `surface mesh generated`
  - limit violations: `non-orthogonality max 84.16 avg 6.89  (> 70: 52 faces)`, `skewness max 3.731 (> 4.0: 0 faces)`, `faces above 70 deg: 52, above skewness 4.0: 0; cells below the limits: 66`
  - errors: `error: ...`
- Records:
  - `polyMesher_kayit.json`: `sema`, `girdi`, `cfg{yol, sha256, metin}`, `birim`, `ayarlar`, `yontemler`, `asamalar[{ad, sure_s, durum, not}]`, `duzlem`, `yuzey_yeniden_kullanim`, `hacim_gecisi`, `bl_cekirdek_arayuzu`, `sonuc`.
  - `bl_kayit.json`: `sema`, `asama`, `istek`, `yamalar`, `sutunlar` (large per-column arrays), `ek`.
- Fixtures available:
  - `tests/data/run_log/*.log` (6 logs) and `tests/data/bl_log/*.log` (9, including `kutu_fail.log`).
  - `ornek/SSAM_Gen5/bl_3katman/log.txt` (MESH INVALID with violations).
  - `ornek/swirler_polyMesher/foamCase/{polyMesher_kayit,bl_kayit}.json`.
  - `tests/data/openfoam1912_binary/{tek_hucre,blok_3x2x2}`, which are the only polyMesh dirs in the copy.
  - `run/accept/kabul_listesi.json` plus about 30 acceptance cfgs. Their STEP files are generated by `tools/kabul_geometrileri.py` and may be missing.
- `workbench/core/components_sync.py` is **not in the extracted copy**, so I could not read it. The README says sync from external dev folders into `bilesenler/` is off by default (`MTAGWB_SYNC_EXTERNAL=1` turns it on). Either way, nothing of ours may live under `bilesenler/`, and the server treats `bilesenler/` as read-only.

**Client facts (checked 2026-12-05)**
- **Codex** ([MCP docs](https://learn.chatgpt.com/docs/extend/mcp.md?surface=cli)):
  - Config is global `~/.codex/config.toml`, or project `.codex/config.toml` (read only for **trusted** projects).
  - `[mcp_servers.<name>]` takes `command`, `args`, `env`, `env_vars`, `cwd`, `startup_timeout_sec` (default **10**), `tool_timeout_sec` (default **60**), `enabled`, `required`, `enabled_tools`, `disabled_tools`, `default_tools_approval_mode` (`auto|prompt|writes|approve`; `writes` prompts for tools not marked read-only).
  - Default tool timeout is 60 s, so no tool may block for long.
- **Claude Code** ([MCP docs](https://code.claude.com/docs/en/mcp)):
  - Project `.mcp.json` uses `{"mcpServers": {name: {command, args, env, "timeout": ms}}}`. `type` can be left out for stdio.
  - `${VAR}` and `${VAR:-default}` are expanded. Project servers need an approval prompt.
  - `MCP_TOOL_TIMEOUT` defaults to about 28 h. A per-server `timeout` key overrides it.
  - A stdio call is aborted after **30 min with no response or progress**, so progress notifications keep long waits alive.
- **opencode**: two formats exist.
  - v1 ([docs](https://opencode.ai/v1/docs/mcp-servers.md)): `"mcp": {name: {"type": "local", "command": [...], "environment": {...}, "enabled": true, "timeout": ms}}`.
  - Current/v2 ([docs](https://opencode.ai/docs/mcp-servers.md)): `"mcp": {"servers": {name: {"type": "local", "command": [...], "environment": {...}, "disabled": false, "timeout": {"startup", "catalog", "execution"}}}}`. Execution defaults to 12 h.
  - Config files: global `~/.config/opencode/opencode.json(c)`; project `opencode.json(c)` or `.opencode/opencode.json(c)` ([config docs](https://opencode.ai/docs/config.md)).

**Design consequence.** Every tool returns within a **sync budget** (default 40 s). Anything longer is a **job**: a detached supervisor process with on-disk state. Clients poll with `wait_job`, which blocks at most `PM_MCP_MAX_WAIT` (default 50 s, below Codex's default 60 s) and sends progress notifications while it waits.

---

## 1. Tool, resource and prompt surface

Shared rules for all tools:
- Paths may be absolute or relative to `work_dir`, and pass through the Sandbox (§2).
- User-facing messages and `*_tr` fields are Turkish.
- Errors are raised as `ToolError` with a Turkish message.
- Large lists are truncated, with `truncated: true` and a count. Aim for responses under about 15k tokens.
- `RO` means `readOnlyHint=True`. `W` means it writes files. `X` means it starts or stops processes.

### 1.1 Info
| Tool | Inputs | Output | Calls |
|---|---|---|---|
| `server_info` RO | none | `ServerInfo` (pydantic): `server_version`, `python`, `platform`, `repo_root`, `mesher_dir`, `polymesher{exe, exists, sha256, mtime, gmsh_dll_present, release_version:"v33.2", release_notes_file}`, `roots[{path, writable, name}]`, `work_dir`, `state_dir`, `limits{max_jobs, max_threads, max_wait_sec, sync_budget_sec}`, `pmgui_available`, `mesher_cfg_available`, `numpy_version`, `running_jobs`, `warnings_tr[]` | `config`, `jobs.JobStore.running_count`, `knowledge.release_version` |

### 1.2 Geometry
| Tool | Inputs | Output | Calls |
|---|---|---|---|
| `inspect_geometry` RO (writes only to the cache) | `step_path: str`, `face_identities_path: str\|None=None`, `max_faces: int=300`, `wait_sec: float\|None=None` (≤ sync budget) | `{cached, step_sha256, bbox[6], extent[3], diagonal, suggested_sizes{minSize: L/1024, maxSize: L/40} (same rule as mesher_cfg.build_cfg), volumes[{id, volume}], n_faces, labels_present, faces[{id, type, area, center[3], label, volumes[]}], truncated, label_groups{label: [ids]}, match{tags, error}\|null, cad_vtk}`. If tessellation outlasts `wait_sec`: `{pending_job_id, state: "running", hint_tr}`; call again after the job finishes (cache hit). | `geometry.tessellate_cmd`, run as a `tessellate` job; `geometry.parse_tessellate_output` (wraps `mesher_cfg.parse_face_lines`, `parse_match_lines`, plus a FACEVOL parser). Cache dir `state_dir/geo_cache/<sha(step)+sha(exe)[:16]>/` holds `out.txt`, `cad.vtk`, `parsed.json`. |
| `suggest_patches` RO | `step_path`, `names: list[str]\|None` (default: distinct STEP labels), `patch_types: dict[str,str]\|None`, `mode: "label"\|"faces"="label"` | `{mode, patch_lines[], patches[{name, type, faces[], labels[]}], unmatched_names[], unassigned_faces[], default_patch: "walls", warnings_tr[]}` | `mesher_cfg.label_patches` + `replay_labels` (label mode) or `assign_faces` (faces mode), on cached geometry. Raises a ToolError if the geometry is not inspected yet. |

### 1.3 Cfg knowledge and editing
| Tool | Inputs | Output | Calls |
|---|---|---|---|
| `cfg_key_reference` RO | `query: str\|None`, `keys: list[str]\|None`, `category: str\|None` (sizing, surface, layers, volume, dual, cap, planar, periodic, boi, output, threads, diagnostics, records), `limit: int=25`, `full_text: bool=False` | `{catalog_version, source{cpp_sha256, from_snapshot}, total, entries[{key, syntax, default, values[], category, since, affects:"surface+volume"\|"volume"\|"none"\|"all", gui_exposed, recognised_by:"readConfig"\|"pm_dual"\|"pm_captrans"\|"doc_only", doc_en, doc_tr_tooltip, doc_tr_derleme}]}`. Text is trimmed to about 600 characters unless `full_text`. | `keyref.load_catalog` / `keyref.search` |
| `read_cfg` RO | `cfg_path` | `{path, text, lines[{no, key, args, raw}], keys{k: last value}, geometry, scale, outputs{openfoam, fluent}, patches[{name, type, faces[], labels[]}], default_patch, periodics[], layers{n, growth, mode, value, patches[]}\|null, file_refs[{role, raw, resolved, mode:"r"\|"w", exists, allowed}], unknown_keys[]}` | `cfgtools.parse_cfg_text`, `cfgtools.file_refs` |
| `validate_cfg` RO | `cfg_path: str\|None`, `cfg_text: str\|None`, `base_dir: str\|None` (with text) | `{ok, errors[{line, key, message_tr}], warnings[...], notes[...], effective_changes[]}`. `effective_changes` lists the thread-cap rewrites a job would apply. | `cfgtools.validate` |
| `create_cfg` W | `path`, `geometry: str`, `patches: list[{name, type, faces?, labels?}]=[]`, `template: "workbench_default"\|"gui_new_geometry"\|<cfg path>="workbench_default"`, `params: dict[str, float\|int\|str]={}` (mesher_cfg param keys including `layers_n`, `layers_growth`, `layers_firstHeight`, `layers_transition`, `layers_aspectRatio`), `layer_patches: list[str]\|None`, `extra_lines: list[str]=[]`, `output_openfoam="foamCase"`, `output_fluent: str\|None="mesh.msh"`, `overwrite=False` | `{path, text, validation}` | `cfgtools.create_cfg_text` (wraps `mesher_cfg.template_lines`, `apply_params`, `build_cfg`), then `validate` |
| `edit_cfg` W | `cfg_path`, `set: dict[str, str\|float\|int\|bool]={}` (bool becomes on/off; `layers_*` params map into the `layers` line), `remove: list[str]=[]`, `append: list[str]=[]`, `dry_run=False` | `{path, changed, changes[{key, old, new}], text (dry_run) \| backup_path, validation}` | `cfgtools.edit_cfg_text` (`mesher_cfg.set_key/drop_keys/set_param`). Writes `<cfg>.bak` atomically (temp file + `os.replace`). |
| `diff_cfg` RO | `a: str`, `b: str` (cfg path, job_id or run-record path; texts are taken from `cfg.metin`) | `{added[], removed[], changed[{key, old, new, affects}], invalidates{surface[], volume[]}, surface_reusable: bool}` | `cfgtools.diff_cfg_text` (keyed diff + `rev_deps.diff_cfg`) |

### 1.4 Jobs
These are long-running. Annotations: `X` for start/cancel, otherwise RO.

| Tool | Inputs | Output |
|---|---|---|
| `start_mesh_job` X W | `cfg_path`, `mode: "volume"\|"surface"="volume"`, `threads: int\|None` (≤ cap), `surface_reuse: "off"\|"load"\|"save"\|"auto"="off"`, `diag_env: list["PM_DIAG"\|"PM_JT_DIAG"]=[]`, `max_runtime_min: float\|None`, `label: str\|None`, `allow_warnings=True` | `JobHandle{job_id, kind:"mesh", state, cwd, cfg_used, log_path, outputs{foam_case, fluent_msh, bl_record, run_record, surface_vtk}, effective_changes[], started_at, hint_tr}` |
| `get_job` RO | `job_id`, `log_tail: int=15` | `JobStatus{job_id, kind, label, state:"running"\|"done"\|"error"\|"cancelled"\|"lost", exit_code, verdict:"valid"\|"valid_limits_exceeded"\|"invalid"\|"surface_only"\|"failed"\|null, result_line, current_stage, current_stage_tr, stage_index, n_stages, pass_no, progress (0-1, approximate), elapsed_s, stages[{name, title_tr, state, seconds, note}], errors[], warnings_tr[], last_lines[], outputs, rss_mb\|null}` |
| `wait_job` RO (async) | `job_id`, `timeout_sec: float=30` (clamped to `max_wait_sec`) | `JobStatus` + `finished: bool`. Polls every 2 s and calls `ctx.report_progress(progress*100, 100, "<stage_tr> (<elapsed>)")` on change and at least every 10 s. |
| `tail_job_log` RO | `job_id`, `lines: int=80` (≤ 400), `filter: "all"\|"stages"\|"tags"\|"errors"\|"warnings"="all"`, `contains: str\|None` (plain substring, no regex), `from_line: int\|None` | `{lines[], first_line_no, total_lines, next_from_line}` |
| `cancel_job` X | `job_id` | `JobStatus` (state `cancelled`) |
| `list_jobs` RO | `state: str\|None`, `kind: str\|None`, `limit: int=20` | `{jobs[{job_id, kind, label, state, verdict, started_at, elapsed_s, cfg_path}]}` |

`start_mesh_job` orchestration (in `server.py`, not inside `jobs.py`):
1. `sandbox.resolve(cfg_path, must_exist=True)`.
2. `cfgtools.validate`. Errors make it fail, warnings are carried along.
3. `cfgtools.file_refs`: every read ref must be readable and every write ref writable. `cwd` is the cfg's directory; refusing when that directory is not writable comes as part of this check.
4. `cfgtools.effective_cfg_text`:
   - caps `threads` (0 is replaced by the cap), `tetThreads` and `surfaceThreads`;
   - mode `surface`: drops `output` lines and adds `surfaceOnly surface.vtk`;
   - `surface_reuse` adds `surfaceSave` and/or `surfaceLoad surface.pmsurf`. `auto` means load if the file exists, otherwise save.
5. If anything changed, write `<cfg_dir>/<stem>.mcp_<job_id>.cfg`, so relative paths stay valid. Otherwise use the original cfg.
6. Output locks: resolved `foam_case` / `fluent` / record paths must not overlap any running job's.
7. Disk check: warn below 2 GB free.
8. `JobStore.start(JobSpec(kind="mesh", cmd=[exe, cfg_used], cwd=cfg_dir, ...))`.

### 1.5 Results, quality, comparison
| Tool | Inputs | Output | Calls |
|---|---|---|---|
| `get_mesh_result` RO | `job_id: str\|None`, or `case_dir: str\|None` + `log_path: str\|None` (for runs not started by the server; looks for `foamCase/`, `mesh.msh`, `log.txt`), `include: list[str]=["stages","quality","bl","records","warnings"]` (also `planar`, `volratio`, `surface`, `polymesh_check`) | `MeshResult` (§1.7) | `results.mesh_result` |
| `check_mesh_quality` RO (runs a worker job) | `case_path` (case dir or polyMesh dir), `metrics: list[str]\|None` (default `quality.DEFAULT_METRICS`), `patches: list[str]\|None`, `bl_patch: str\|None` (scope = BL cells of that patch), `bins: int=10`, `worst_n: int=10`, `independent_audit: bool=False` (`tools/poly_denetim.denetle`), `wait_sec: float\|None` | `{mesh{cells, faces, internal_faces, points, patches[{name, type, n_faces}]}, validation{ok, issues[]}, metrics[{id, display_name, units, thresholds, summary{count, min, max, mean, percentiles, beyond_warn, beyond_fail, na, invalid}, histogram{edges, counts}, worst[{id, value}]}], audit\|null}`, or `{pending_job_id}` past the budget. Results are fetched with `get_job_result(job_id)` (below). | `worker.py quality` in a subprocess (memory isolation, cancellable). Uses `pmgui.meshio_poly.read_openfoam_polymesh`, `validate_mesh`, `pmgui.quality.evaluate`, `Scope`, `boundary_layer_cells`. |
| `get_job_result` RO | `job_id` | `result.json` of a finished worker or tessellate job, or the `MeshResult` of a mesh job | `jobs` + `results` |
| `compare_runs` RO | `a: str`, `b: str` (job_id or case dir), `deep: bool=False` | `{a{label, verdict, cells, total_s}, b{...}, delta{cells, cells_pct, total_s, stages[{name, a_s, b_s}], quality{nonOrthoMax, skewnessMax, oqMin, violations}}, bl[{patch, a, b}], cfg_diff (from run records' cfg.metin), same_geometry (girdi.sha256), deep_job_id\|null}` | `compare.compare_results` over two `mesh_result`s; with `deep`, starts a worker job running `poly_karsilastir.karsilastir` |
| `list_cases` RO | `source: "examples"\|"acceptance"\|"workdir"\|"all"="all"` | `{cases[{name, source, dir, cfgs[], geometry_present, has_outputs, last_result\|null (from log/record sonuc), description_tr}]}`. Acceptance entries come from `run/accept/kabul_listesi.json`: `ad`, `tur`, `aciklama`, cfg variants, `bl` expectations, `geometri` + present flag. | `knowledge.list_cases` |
| `prepare_case` W | `source_cfg`, `dest_name`, `include_outputs=False` | `{dir, cfg_path, copied[], missing[]}`. Copies the cfg, its referenced read files (geometry, `boiBody file`, `surfaceLoad`, `face_identities.txt`, `kaynak_geometri.txt`) and optionally outputs into `work_dir/<dest_name>`. Relative names are kept. Refuses if the destination exists. Read-only examples must be copied before meshing. | `knowledge.prepare_case` |
| `list_docs` / `read_doc` RO | `read_doc(name, section: str\|None, max_chars: int=20000)` | `docs/*.md` (including nested `v33.2/...`), `DERLEME.txt`, `SURUM_NOTLARI_*`. With `section`, returns the markdown section whose heading contains that text. | `knowledge` |

Docs are duplicated as tools because resource support differs between clients.

### 1.6 Resources and prompts
**Resources** (all text):
- `polymesher://docs/index`
- `polymesher://docs/{name}`: name with `/` replaced by `--`, e.g. `v33.2--DEGISIKLIK_f1`
- `polymesher://release-notes/latest`
- `polymesher://release-notes/{version}`
- `polymesher://cfg-keys`: full catalog, JSON
- `polymesher://log-format`: stage names and help from `bl_log.STAGES/STAGE_HELP`, tag list from `bl_log.TAG_PREFIXES`, RESULT forms
- `polymesher://quality-metrics`: `quality.list_metrics()` → `describe()`
- `polymesher://jobs/{job_id}/log`: last 400 lines

**Prompts** (Turkish bodies; they tell the agent which tools to call in which order):
- `diagnose_failed_mesh(job_id)`: `get_mesh_result`, then `tail_job_log(filter="errors")` and `tail_job_log(filter="stages")`. Then map the failed stage to cfg keys with `cfg_key_reference`, using the REGIONS, BL and POLYQUALITY hints from the `STAGE_HELP` texts. Propose at most 3 `edit_cfg` changes and say which invalidate the surface (`diff_cfg`).
- `improve_mesh_quality(job_id, target)`: work from the violations and worst metrics; suggest `maxNonOrtho`, `layerJunctionThinning`, `volumeSizeScale`, `cadFeatures` etc. with doc references.
- `new_case_from_step(step_path)`: `inspect_geometry`, `suggest_patches`, `create_cfg`, `validate_cfg`, `start_mesh_job(mode="surface")`, then volume.

### 1.7 MeshResult shape (`results.mesh_result`)
```
{source{job_id, log_path, foam_case, fluent_msh, run_record, bl_record},
 verdict, result_line, complete, total_seconds,
 stages[{name, title_tr, state, seconds, note, cpu_s, threads}], pass_count,
 mesh{points, faces, internal_faces, cells, patches[]},
 quality{non_ortho_max, non_ortho_avg, skewness_max, oq_min, oq_threshold, oq_below,
         negative_volumes, negative_face_pyramids, tetq[],
         limits{maxNonOrtho, maxSkewness},
         violations{faces_above_non_ortho, faces_above_skewness, cells_below_limits}},
 bl{request, patches[{patch, n_requested, faces, full, transition, no_layer, d[], T, ratios[],
                      order_violations, nonpositive_projection}],
    record{yamalar, columns_per_patch, sema}},
 planar, volratio{ozet, R_tum{p50, p99, max}, SC_max},
 auto_repair, surface_reuse, feature_edges,
 warnings_tr[], errors[], write_failure_tr,
 run_record{sema, sonuc, geometry_sha256, cfg_sha256, asamalar[], cad_ozellik},
 polymesh_check{ok, problems, warnings, nPoints, nCells, nFaces, nInternalFaces, patches},
 files{name: {exists, bytes}}}
```
`bl_kayit.json` above `PM_MCP_MAX_JSON_MB` (default 200) is not loaded: header fields only, `columns_per_patch: null`.

### Deliberately left out (v1)
- Launching the PyQt5 GUI or VTK rendering and screenshots.
- Arbitrary shell or Python execution, and building or editing polyMesher C++.
- Deleting user files. Only `prune_jobs` maintenance of the server's own state dir, run automatically at startup with `keep_jobs_days`.
- Acceptance-suite runner (`tools/kabul_testi.py`), perf and byte-identity tools, Fluent `.msh` deep checks (`chkmsh.py`), `feat_ihlal.py`. Candidates for v2 as worker kinds.
- OSCAR / solver setup.
- HTTP transport.
- Persisting workbench cell state; integrating with the workbench project model.
- Job queueing. Starting beyond `max_jobs` is refused.

Suggested follow-up for the polyMesher team, not part of this work: add `--version` and `--check-cfg case.cfg` (parse-only readConfig) to the exe. `validate_cfg` would then call it when available.

---

## 2. Safety model

**Configuration** (CLI arg > env > default):

| Setting | Arg / env | Default |
|---|---|---|
| repo root | `--repo` / `PM_MCP_REPO` | walk up from the package until `bilesenler/polymesher` and `workbench/` exist |
| mesher dir | `--mesher-dir` / `PM_MCP_MESHER_DIR` | `MTAGWB_MESHER_DIR` (workbench `tool_setting` convention), then `<repo>/bilesenler/polymesher` |
| exe | `--polymesher` / `PM_MCP_POLYMESHER` | `POLYMESHER` (used by `run.bat` and the engine), then `<mesher_dir>/polyMesher.exe`; on non-Windows `polyMesher` if it exists |
| exe prefix (tests/dev only) | `PM_MCP_POLYMESHER_PREFIX` (JSON list, e.g. `["python", "fake_polymesher.py"]`) | none |
| work dir | `--work-dir` / `PM_MCP_WORK_DIR` | `<repo>/calisma_mcp` |
| state dir | `--state-dir` / `PM_MCP_STATE_DIR` | `<repo>/.pm_mcp` |
| extra roots | `--allow-root PATH[:rw]` (repeatable) / `PM_MCP_ROOTS` (os.pathsep list; `*` suffix means writable) | none |
| `max_jobs` | `PM_MCP_MAX_JOBS` | 1 |
| `max_threads` | `PM_MCP_MAX_THREADS` | `max(1, cpu_count-2)` |
| `max_wait_sec` | `PM_MCP_MAX_WAIT` | 50 |
| `sync_budget_sec` | `PM_MCP_SYNC_BUDGET` | 40 |
| `job_priority` | `PM_MCP_PRIORITY` (`normal\|below_normal`) | `below_normal` |
| `keep_jobs_days` | `PM_MCP_KEEP_DAYS` | 30 |

Both `calisma_mcp` and `.pm_mcp` are created and gitignored, so all three clients share the same jobs.

**Roots**
- Repo root is readable.
- `work_dir` is read-write. `state_dir` is read-write for internal use only, not exposed for user writes.
- `bilesenler/` is never writable, even when listed.
- Every tool path goes through `Sandbox.resolve`:
  - reject NUL, `\\?\` and `\\.\` prefixes, UNC unless a root is UNC, and NTFS alternate data streams (a `:` after the drive);
  - `Path(p).expanduser()`; relative paths are joined to `work_dir`, or to `base`;
  - `os.path.realpath` (follows symlinks and junctions), then `os.path.normcase`, then a `commonpath` check against the roots;
  - for writes, the parent must be inside a writable root.
- **Paths inside cfgs** are checked too, relative to the job cwd:
  - read: `geometry`, `boiBody file`, `surfaceLoad`;
  - write: `output openfoam`, `output fluent`, `surfaceSave`, `surfaceOnly`, `blRecord`, `runRecord`, `capRecord`, `keepStages` outputs;
  - `off` values are ignored. The run fails if any ref escapes.

**Processes**
- No shell anywhere: `shell=False`, list arguments.
- Executables allowed:
  - the configured polyMesher exe (basename `polyMesher(.exe)`) or the dev prefix;
  - `sys.executable` (runner and worker);
  - `taskkill.exe` and `tasklist.exe` resolved from `%SystemRoot%\System32`.
- Environment: `os.environ` copy, plus the exe dir prepended to `PATH` (for `gmsh-4.15.dll`), plus only `PM_DIAG` and `PM_JT_DIAG` from user input.
- Children get `stdin=DEVNULL` and stdout/stderr to a file. They **never inherit the MCP stdio pipes** (that would corrupt JSON-RPC); use `close_fds=True`.
- The server itself never prints to stdout. Logging goes to stderr and to `state_dir/server.log`. Library calls are wrapped in `contextlib.redirect_stdout(sys.stderr)`.

**Limits**
- `max_jobs` is counted across all server instances using a lock file (`state_dir/jobs.lock`, `msvcrt.locking` on Windows, `fcntl.flock` on POSIX) around count-and-start.
- Threads are capped by rewriting the cfg (`threads`, `tetThreads`, `surfaceThreads`). The header says `threads` does not change the mesh; `tetThreads` > 1 is not reproducible, so the cap only lowers values.
- Jobs run at `BELOW_NORMAL_PRIORITY_CLASS` on Windows and `nice 5` on POSIX.
- Optional `max_runtime_min` per job.
- Free disk is checked before start.
- Tool outputs are capped.

**Job persistence** (`state_dir/jobs/<job_id>/`, id `YYYYMMDD-HHMMSS-xxxx`):
- `job.json` (spec, immutable)
- `runner.json` (`runner_pid`, `child_pid`, `child_image`, `started_at`, `heartbeat_at` refreshed every 2 s)
- `log.txt` (raw child output)
- `cancel.request` (flag file)
- `exit.json` (`{rc, state, reason, ended_at}`, atomic `os.replace`)
- `result.json` (worker kinds)

State logic:
- `exit.json` present: state from it.
- Otherwise heartbeat older than 20 s: `lost`. For mesh jobs the log's RESULT line still gives the verdict.
- Otherwise `running`.
- A different client or a restarted server reads the same files.

**Detached runner**
- Command: `python -I <pkg>/run_polymesher_mcp.py --runner <job_dir>`.
- Windows creation flags: `DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB`. On `OSError` (the client's job object forbids breakaway), retry without breakaway and record `"survives_client_exit": false` in `runner.json`.
- POSIX: `start_new_session=True`.
- The runner starts polyMesher with `CREATE_NO_WINDOW` and the priority flag, waits in 2 s slices, writes the heartbeat, honours `cancel.request` and max runtime, then writes `exit.json`.

**Windows process-tree kill** (`procutil.kill_tree(pid, expect_image)`):
- First check identity, to guard against PID reuse: `tasklist /FI "PID eq n" /FO CSV /NH` image name must equal `polyMesher.exe` or `python.exe`. Use psutil instead if it happens to be installed.
- Then `taskkill /PID n /T /F`. Kill the runner tree; if the runner is gone, kill `child_pid`.
- POSIX: `os.killpg` SIGTERM, then SIGKILL after 3 s (same as `base._kill_tree`).
- Cancel writes `cancel.request` first and gives the runner 3 s to do it cleanly.

---

## 3. Packaging and layout

```
<repo>/mcp_servers/polymesher/                 (NOT under bilesenler/, NOT a top-level "mcp/" dir: that would shadow the mcp SDK)
  run_polymesher_mcp.py      entry: inserts its own dir into sys.path, then polymesher_mcp.__main__.main()
                             modes: (default) stdio server | --runner <job_dir> | --worker <kind> ... | --selftest
  requirements.txt           mcp>=2.3,<3      (numpy already in the workbench venv)
  README.md                  Turkish usage, tool list, client setup
  kur_windows.bat            installer + optional client registration
  istemci_kaydet.py          merges client configs (JSON / TOML text) safely
  istemci_ornekleri/         claude_mcp.json, codex_config.toml, opencode_v1.json, opencode_v2.jsonc (templates)
  polymesher_mcp/
    __init__.py   __version__ = "0.1.0"
    __main__.py   argparse dispatch
    errors.py     class PmMcpError(Exception): message_tr
    config.py  sandbox.py  pmlib.py  procutil.py  jobs.py  runner.py  textdecode.py       [WP1]
    logparse.py  results.py  compare.py  geometry.py  worker.py                            [WP2]
    keyref.py  cfgtools.py  knowledge.py                                                   [WP3]
    models.py  server.py  prompts_tr.py                                                    [WP4]
    data/cfg_keys_snapshot.json                                                            [WP3]
  tests/  conftest.py fake_polymesher.py (WP1) + test_*.py per WP
```

- `.gitignore` gets `calisma_mcp/` and `.pm_mcp/`.
- The workbench's root `requirements.txt` is not changed, so the MCP server stays an optional extra.
- Launch uses an entry script with `-I`, not `pip install -e`. That avoids an editable build (setuptools download behind the corporate proxy) and keeps the cwd off `sys.path`.
- Startup must take under 3 s (Codex startup default is 10 s). Do not import numpy or `pmgui.quality` at startup.

**Launch command** (Windows): `C:\Users\hasret\Downloads\ANSYS_WORKBENCH\.venv\Scripts\python.exe -I C:\Users\hasret\Downloads\ANSYS_WORKBENCH\mcp_servers\polymesher\run_polymesher_mcp.py --repo C:\Users\hasret\Downloads\ANSYS_WORKBENCH`

**Claude Code**, `<repo>\.mcp.json`:
```json
{
  "mcpServers": {
    "polymesher": {
      "type": "stdio",
      "command": "C:\\Users\\hasret\\Downloads\\ANSYS_WORKBENCH\\.venv\\Scripts\\python.exe",
      "args": ["-I", "C:\\Users\\hasret\\Downloads\\ANSYS_WORKBENCH\\mcp_servers\\polymesher\\run_polymesher_mcp.py",
               "--repo", "C:\\Users\\hasret\\Downloads\\ANSYS_WORKBENCH"],
      "env": { "PYTHONUTF8": "1", "PM_MCP_MAX_JOBS": "1" },
      "timeout": 600000
    }
  }
}
```
Alternative: `claude mcp add --scope project --transport stdio polymesher -- <python> -I <script> --repo <repo>`.

**Codex**, `<repo>\.codex\config.toml` (needs the project to be trusted; `--codex-global` writes `%USERPROFILE%\.codex\config.toml` instead). Use TOML literal strings for backslashes:
```toml
[mcp_servers.polymesher]
command = 'C:\Users\hasret\Downloads\ANSYS_WORKBENCH\.venv\Scripts\python.exe'
args = ['-I', 'C:\Users\hasret\Downloads\ANSYS_WORKBENCH\mcp_servers\polymesher\run_polymesher_mcp.py', '--repo', 'C:\Users\hasret\Downloads\ANSYS_WORKBENCH']
startup_timeout_sec = 30
tool_timeout_sec = 300
default_tools_approval_mode = "writes"

[mcp_servers.polymesher.env]
PYTHONUTF8 = "1"
```

**opencode**, `<repo>\opencode.json`. The installer runs `opencode --version`: major ≥ 2 uses v2, otherwise v1. If detection fails, write nothing and print both template paths.
```jsonc
// v2 (current docs)
{ "$schema": "https://opencode.ai/config.json",
  "mcp": { "servers": { "polymesher": {
    "type": "local",
    "command": ["C:\\...\\.venv\\Scripts\\python.exe", "-I", "C:\\...\\mcp_servers\\polymesher\\run_polymesher_mcp.py", "--repo", "C:\\...\\ANSYS_WORKBENCH"],
    "environment": { "PYTHONUTF8": "1" },
    "timeout": { "startup": 30000, "execution": 600000 } } } } }
// v1
{ "$schema": "https://opencode.ai/config.json",
  "mcp": { "polymesher": { "type": "local", "command": [ ...same... ],
    "environment": { "PYTHONUTF8": "1" }, "enabled": true, "timeout": 600000 } } }
```

**`kur_windows.bat [claude] [codex] [codex-global] [opencode] [hepsi]`**
1. `chcp 65001`, then `cd /d "%~dp0..\.."` (repo root).
2. Require `.venv\Scripts\python.exe`. If missing: "önce install_windows.bat çalıştırın".
3. If `mcp_servers\polymesher\wheels\` exists: `pip install --no-index --find-links wheels -r requirements.txt`. Otherwise `pip install -r requirements.txt`. Honour `HTTPS_PROXY` like `run.bat` does.
4. Run `python -I run_polymesher_mcp.py --selftest`: prints repo, mesher dir, exe found, gmsh dll, pmgui import OK, mcp version, writable work dir. Non-zero exit aborts.
5. For each requested client, call `python -I istemci_kaydet.py --client X --python <abs> --script <abs> --repo <abs>`.
   - It merges into existing files: JSON via json load/dump with an indent; Codex TOML by replacing or adding the `[mcp_servers.polymesher]` and `.env` blocks as text, with a `tomllib` re-parse check.
   - It backs up the old file as `*.bak`.
6. Print next steps in Turkish (Claude approval prompt, Codex trust).

---

## 4. Testing strategy

**Unit tests (Linux, no exe).** Run with `python -m pytest mcp_servers/polymesher/tests -q`; `pytest.importorskip("mcp")` where needed.
- **Sandbox**: traversal (`..`), symlink escape, UNC, ADS, `bilesenler` write denied, relative resolution, cfg refs escaping.
- **logparse**:
  - every `tests/data/run_log/*.log` and `bl_log/*.log`;
  - `ornek/SSAM_Gen5/bl_3katman/log.txt` gives verdict `invalid`, violations 52/0/66, `non_ortho_max` 84.16;
  - `kutu_fail.log` gives REGIONS failed plus an error line;
  - `kutu_legar.log` has no stages;
  - surface-only logs give `surface_only`;
  - progress is monotone on a growing prefix of a log.
- **results**: `ornek/swirler_polyMesher/foamCase/*.json` records; `rev_checks.check_polymesh` on `tests/data/openfoam1912_binary/blok_3x2x2`.
- **cfgtools**:
  - round-trip of every `run/accept/*.cfg`, `ornek/*.cfg`, `ornek/*/mesh.cfg`, `surface.cfg`, `swirler.cfg`: no errors (except missing geometry), no unknown keys;
  - injected errors: unknown key, `growthRate 0.9`, `renumber maybe`, `aspectRatio` with `layerMethod legacy`, layers on an unknown patch, output outside the roots;
  - thread-cap rewrite; `diff_cfg` invalidation classes compared with `rev_deps.CFG_RULES`.
- **keyref**:
  - the catalog contains every `key == "..."` from `readConfig`;
  - header-only keys (`dualCentre`, `capSeed*`, `smooth*`) are present as `pm_dual` / `pm_captrans` / `doc_only`;
  - `pmgui.run_settings.TIPS` keys are attached;
  - the snapshot fallback works when the cpp is absent.
- **geometry**: parse a canned `--tessellate` stdout (BBOX, VOLUME, FACE, FACEVOL, MATCH, MATCHERROR); label/faces suggestion.
- **quality worker** on `openfoam1912_binary/*`.
- **Job lifecycle** with `tests/fake_polymesher.py` through `PM_MCP_POLYMESHER_PREFIX`:
  - the fake replays a fixture log line by line (`FAKE_PM_LOG`, `FAKE_PM_DELAY`, `FAKE_PM_RC`);
  - it writes `foamCase/polyMesher_kayit.json` and copies `blok_3x2x2` into `constant/polyMesh`;
  - it answers `--tessellate` with canned lines.
  - Cases: start, then running, then done; cancel mid-run (process gone, state `cancelled`); `max_jobs` refusal; output-lock refusal; a new `JobStore` instance (simulated restart) sees the same job; a killed runner gives `lost` with the verdict from the log; max runtime.
- **Qt guard**: after importing everything, `PyQt5`, `PySide6` and `vtk` are not in `sys.modules`.

**MCP protocol tests**
- In-process: `Client(build_server(cfg))`, then `list_tools` (names, schemas, annotations), call each RO tool, check `is_error` paths, read resources, get prompts.
- One real stdio smoke test: `Client(StdioServerParameters(command=sys.executable, args=["-I", run_script, "--repo", REPO], env={"PM_MCP_POLYMESHER_PREFIX": ..., "PM_MCP_WORK_DIR": tmp, "PM_MCP_STATE_DIR": tmp2}))`. Do `server_info`, `create_cfg`, `start_mesh_job`, `wait_job` until finished, `get_mesh_result`. Assert no stray stdout corruption and that `wait_job` returns by `max_wait_sec`.

**On the user's Windows machine** (checklist in the README):
1. `kur_windows.bat hepsi`; `--selftest` is green.
2. Each client lists the 23 tools. Codex starts within 10 s even without a startup override.
3. Real `--tessellate` on `ornek/swirler_polyMesher` geometry (or a persistCAD STEP). Face labels present.
4. `prepare_case` on `ornek/sektor_polyMesher`, then mesh. Compare RESULT and cell count with the stored record.
5. Long run (≥ 10 min, e.g. SSAM/CRM): `wait_job` loops in Codex with the default `tool_timeout_sec`; Claude Code shows progress.
6. `cancel_job` leaves no orphan `polyMesher.exe` in Task Manager.
7. Close the client during a run: does the job survive (breakaway allowed?) and does `get_job` from another client see it? Record the outcome.
8. Turkish characters in paths and log (cp1254 fallback).
9. Thread cap visible in the effective cfg; machine stays responsive at below-normal priority.
10. Quality worker on a multi-million-cell mesh: memory and time; the server stays responsive.
11. opencode format detection; whether opencode and Codex expose resources and prompts (otherwise rely on the doc tools).

---

## 5. Work packages for sub-agents

Shared contract (everyone):
- Modules raise `errors.PmMcpError(message_tr)`; `server.py` converts it to `ToolError`.
- Non-server modules return plain JSON-serialisable dicts.
- Only `server.py` and `models.py` import `mcp`.
- Everyone uses `pmlib` to reach `pmgui` and `mesher_cfg`; nobody does `sys.path` hacks.

### WP1: Core runtime: config, sandbox, pmlib, processes, jobs (`opus`)
Files: `errors.py`, `config.py`, `sandbox.py`, `pmlib.py`, `procutil.py`, `jobs.py`, `runner.py`, `textdecode.py`, `__main__.py` (dispatch stubs), `run_polymesher_mcp.py`, `tests/conftest.py`, `tests/fake_polymesher.py`, `tests/test_sandbox.py`, `tests/test_jobs.py`.
```python
@dataclass(frozen=True)
class Root: path: Path; writable: bool; name: str
@dataclass(frozen=True)
class ServerConfig: repo_root: Path; mesher_dir: Path; workbench_engines_dir: Path; polymesher_exe: Path
    exe_prefix: tuple[str, ...]; work_dir: Path; state_dir: Path; roots: tuple[Root, ...]
    max_jobs: int; max_threads: int; max_wait_sec: float; sync_budget_sec: float; job_priority: str; keep_jobs_days: int
    def polymesher_cmd(self, *args: str) -> list[str]
def load_config(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> ServerConfig

class Sandbox:
    def __init__(self, cfg: ServerConfig)
    def resolve(self, p: str | os.PathLike, *, base: Path | None = None, must_exist: bool = False,
                write: bool = False, kind: Literal["file", "dir", "any"] = "any") -> Path
    def readable(self, p: Path) -> bool; def writable(self, p: Path) -> bool; def describe(self) -> list[dict]

# pmlib: allowlisted Qt-free loading
def init(cfg: ServerConfig) -> None
def mesher_cfg() -> ModuleType          # spec_from_file_location("pm_mcp_mesher_cfg", engines_dir/"mesher_cfg.py")
def pmgui(name: str) -> ModuleType      # allowlist above; asserts no Qt module in sys.modules afterwards
def mesher_tool(name: str) -> ModuleType  # 'poly_denetim', 'poly_karsilastir' (worker only)
def available() -> dict                 # {"pmgui": bool, "mesher_cfg": bool, "numpy": str|None, "errors": [...]}

def decode_line(raw: bytes) -> str      # utf-8, then cp1254/locale, then replace (copy of base.decode_line logic)

def spawn_detached(cmd: list[str], cwd: Path, env: dict) -> tuple[int, bool]   # (pid, breakaway_ok)
def kill_tree(pid: int, expect_images: tuple[str, ...]) -> bool
def image_name(pid: int) -> str | None; def pid_alive(pid: int) -> bool; def priority_flags(level: str) -> dict

@dataclass
class JobSpec: kind: Literal["mesh", "tessellate", "quality", "compare"]; cmd: list[str]; cwd: Path; label: str = ""
    inputs: dict = field(default_factory=dict); outputs: dict[str, str] = field(default_factory=dict)
    locks: list[str] = field(default_factory=list); env_extra: dict[str, str] = field(default_factory=dict)
    max_runtime_sec: float | None = None; result_file: str | None = None; child_image: str = "polyMesher.exe"
@dataclass
class JobRecord: job_id: str; kind: str; state: str; exit_code: int | None; label: str; cwd: str; cmd: list[str]
    inputs: dict; outputs: dict; log_path: str; result_path: str | None; created_at: str; started_at: str | None
    ended_at: str | None; elapsed_s: float; runner_pid: int | None; child_pid: int | None
    survives_client_exit: bool | None; reason: str
class JobStore:
    def __init__(self, cfg: ServerConfig)
    def start(self, spec: JobSpec) -> JobRecord          # raises PmMcpError on max_jobs / lock conflict
    def get(self, job_id: str) -> JobRecord; def list(self, state=None, kind=None, limit=20) -> list[JobRecord]
    def cancel(self, job_id: str) -> JobRecord; def running_count(self) -> int
    def read_log(self, job_id: str, *, tail: int | None = None, from_line: int | None = None) -> tuple[list[str], int, int]
    def prune(self) -> int
```
`runner.main(job_dir)` behaves as in §2. `__main__` `--worker` delegates to `polymesher_mcp.worker.main(argv)` (WP2).

Acceptance:
- All sandbox tests pass, including symlink escape and the `bilesenler` write denial.
- The fake job lifecycle works on Linux: start, done, cancel, lost, restart visibility, max_jobs, lock.
- No stdout writes anywhere in the code.
- Windows code paths (creation flags, taskkill/tasklist, `msvcrt` lock) are present behind `sys.platform` and reviewed.
- `load_config` defaults resolve correctly against `/home/claude/kaynak`.

### WP2: Parsing, results, geometry, quality worker (`sonnet`)
Files: `logparse.py`, `results.py`, `compare.py`, `geometry.py`, `worker.py`, `tests/test_logparse.py`, `tests/test_results.py`, `tests/test_geometry.py`, `tests/test_worker.py`.
```python
def parse_log_lines(lines: Iterable[str]) -> dict      # BLLog + mesher_cfg.parse_mesher_log + violation/total-time/pass regexes
def parse_log_file(path: Path) -> dict                 # cached by (size, mtime); decode via textdecode
def progress(summary: dict) -> dict                    # {current_stage, current_stage_tr, stage_index, n_stages, fraction, pass_no}
# weights: SURFACE .10 REGIONS .01 BL .05 TET .15 TETREFINE .02 POLY .12 BLJOIN .01 POLYQUALITY .30
#          PLANAR .12 AUTOREPAIR .05 CHECK .05 WRITE .02; skipped stages count as done; a second SURFACE begin = pass 2
def job_status_extras(log_path: Path) -> dict          # verdict, result_line, stages, errors, warnings_tr, current_stage...
def mesh_result(*, log_path: Path | None, foam_case: Path | None, fluent_msh: Path | None,
                cfg_text: str | None = None, include: set[str] | None = None) -> dict   # §1.7
def summarize_run_record(path: Path) -> dict; def summarize_bl_record(path: Path, max_mb: float = 200) -> dict
def compare_results(a: dict, b: dict, cfg_diff: dict | None) -> dict
def tessellate_cmd(cfg: ServerConfig, step: Path, out_vtk: Path, ident: Path | None) -> list[str]
def geometry_cache_dir(cfg: ServerConfig, step: Path) -> Path
def parse_tessellate_output(lines: list[str]) -> dict   # + "facevol": {face: [vols]}
def geometry_summary(parsed: dict, max_faces: int) -> dict
def suggest_patches(parsed: dict, names: list[str] | None, patch_types: dict | None, mode: str) -> dict
# worker CLI: --worker quality --case X --out result.json [--metrics ..] [--patches ..] [--bl-patch P] [--bins N] [--worst N] [--audit]
#             --worker compare-deep --a X --b Y --out result.json
def main(argv: list[str]) -> int
```
Acceptance:
- All fixture logs parse without exceptions. The specific assertions in §4 hold.
- `mesh_result` on the swirler and CRM_R5 records works.
- The quality worker runs on `openfoam1912_binary` and writes `result.json` matching `check_mesh_quality`'s output.
- Payload for the largest fixture is under 60 KB of JSON.

### WP3: Cfg knowledge and editing, docs, cases (`sonnet`)
Files: `keyref.py`, `cfgtools.py`, `knowledge.py`, `data/cfg_keys_snapshot.json`, `tests/test_keyref.py`, `tests/test_cfgtools.py`, `tests/test_knowledge.py`.
```python
def build_catalog(mesher_dir: Path) -> dict   # readConfig keys + header comment blocks + DERLEME + run_settings.TIPS + rev_deps.CFG_RULES
def load_catalog(cfg: ServerConfig) -> dict    # cache at state_dir/cfg_keys_<cpp sha16>.json; snapshot fallback
def search(catalog: dict, query=None, keys=None, category=None, limit=25, full_text=False) -> dict
def parse_cfg_text(text: str) -> dict          # see read_cfg output
def file_refs(parsed: dict, cfg_dir: Path) -> list[dict]
def validate(text: str, *, cfg_dir: Path, sandbox: Sandbox, catalog: dict, max_threads: int) -> dict
def effective_cfg_text(text: str, *, max_threads: int, mode: str, surface_reuse: str, cfg_dir: Path) -> tuple[str, list[dict]]
def create_cfg_text(*, geometry, patches, template, params, layer_patches, extra_lines, output_openfoam, output_fluent,
                    mesher_dir: Path) -> str
def edit_cfg_text(text: str, set: dict, remove: list[str], append: list[str]) -> tuple[str, list[dict]]
def diff_cfg_text(a: str, b: str) -> dict
def list_docs(mesher_dir: Path) -> list[dict]; def read_doc(mesher_dir, name, section=None, max_chars=20000) -> dict
def release_version(mesher_dir) -> str; def release_notes(mesher_dir, version="latest") -> str
def list_cases(cfg, sandbox, source="all") -> dict; def prepare_case(cfg, sandbox, source_cfg, dest_name, include_outputs=False) -> dict
```
Validation rules come from `readConfig` and `main()`:
- `geometry` present; `growthRate >= 1`; numeric arity; on/off keys;
- enums: `diagnostics`, `renumber`, `meshFormat`, `faceSizing`, `featureEdges`, `tetAlgorithm`, `layerMethod`, `layerThickness`, `layerTermination`, `layerKeepFirstHeight`, `sizeGrowth`, `sizeFieldMode`, `sizeSources`, `surfaceCleanup`, `faceTetGate`, `capSeedRepair`, `dualCentre`;
- `output openfoam|fluent`;
- layers profile: n > 0, growth ≥ 1, mode-specific value > 0; `aspectRatio` and `lastRatio` require `layerMethod first`; `layerGroupAngle` in (0, 180); `layerTerminateAngle` in (0, 90);
- `layers patches` must name a `patch` or `defaultPatch`, or use `@walls`;
- periodic + layers: warning (legacy needed, see `bl_settings.effective_method`);
- `minSize <= maxSize`; `narrowFaceSpread` without `narrowFaceCells` is a note;
- unknown key: error if neither `readConfig` nor a header-documented `pm_dual`/`pm_captrans` key; a `doc_only` key gives a warning.

Acceptance:
- Every repo cfg validates with 0 errors (except missing geometry for acceptance cfgs).
- The catalog has at least 110 `readConfig` keys plus the header-documented ones.
- `create_cfg_text` with the workbench default template reproduces `mesher_cfg.build_cfg` output.
- `edit_cfg_text` round-trips `layers_*`.
- `prepare_case` on `ornek/sektor_polyMesher` copies the cfg plus `surface.pmsurf`/geometry if present and lists what is missing.

### WP4: MCP server surface (`sonnet`; prompt wording reviewed by the parent)
Files: `models.py` (pydantic `ServerInfo`, `JobHandle`, `JobStatus`), `server.py` (`def build_server(cfg: ServerConfig) -> MCPServer`, all §1 tools/resources/prompts, error mapping, truncation helper `clip(obj, max_chars)`, Turkish `instructions` describing the workflow and the wait_job loop), `prompts_tr.py`, `__main__.py` serve path (`build_server(load_config()).run("stdio")`), `tests/test_protocol_inproc.py`, `tests/test_protocol_stdio.py`.

Annotations:
- `readOnlyHint` true for all RO tools;
- `destructiveHint=False` for create, edit and start; `destructiveHint=True` for cancel;
- `idempotentHint` true for reads.

Sync tools that can exceed the budget (`inspect_geometry`, `check_mesh_quality`) start a job via `JobStore`, `await anyio.sleep` polling up to `wait_sec`, then return the pending handle. `wait_job` is async with `ctx.report_progress`.

Acceptance:
- The in-process client lists exactly the agreed 23 tools with snake_case names, input schemas with defaults, and Turkish descriptions.
- `ToolError` paths return `is_error`.
- The stdio smoke test (fake exe) runs the whole mesh flow in under 30 s.
- `wait_job` never exceeds `max_wait_sec` + 2 s.
- Server startup time is under 3 s.

### WP5: Packaging, install, client configs, docs (`haiku`)
Files: `requirements.txt`, `kur_windows.bat`, `istemci_kaydet.py`, `istemci_ornekleri/*` (exact contents in §3 with placeholders `{PYTHON}`, `{SCRIPT}`, `{REPO}`), `README.md` (Turkish: install, roots/env table, tool list, Windows checklist from §4), root `.gitignore` additions.

Acceptance:
- `istemci_kaydet.py` is idempotent: run twice gives the same file. It keeps unrelated existing entries and makes `.bak` backups. The TOML output re-parses with `tomllib`, the JSON with `json`.
- The bat uses only `.venv` python, supports an offline `wheels\` folder, and fails with Turkish messages.

**Order and parallelism**
- WP1, WP3 and WP5 can start immediately.
- WP2 and WP4 code against the contracts above. WP2 needs `pmlib` and `textdecode` (WP1) and `cfgtools.diff_cfg_text` (WP3). Until those exist, use a 10-line local shim in tests only.
- A final integration pass (`opus`, by the parent) runs all tests, the stdio smoke test, and reviews Windows process code.

**Notes for the main session (memory candidates):**
- **The repo is the source** (README of the extracted copy): `components_sync.py` mirrors external dev folders only when `MTAGWB_SYNC_EXTERNAL=1`.
- **The polyMesher exe has no `--version`** (`polyMesher.cpp` `main()`).
- **Not in the extracted copy:** the `pm_*.hpp` headers and `workbench/core/registry.py`.
- **From memory:** memory already holds the item that the user is building this MCP server for Claude Code, Codex and opencode, and works with `bilesenler\polymesher` from Dec 2026. I added nothing new from memory.

### Critical files for implementation
- /home/claude/kaynak/workbench/engines/mesher_cfg.py
- /home/claude/kaynak/bilesenler/polymesher/pmgui/bl_log.py
- /home/claude/kaynak/bilesenler/polymesher/polyMesher.cpp (header lines 1-325, `readConfig` 1120-1700, `main` 9986+, `listGeometry`/tessellate ~7850-8060)
- /home/claude/kaynak/bilesenler/polymesher/pmgui/rev_deps.py and /home/claude/kaynak/bilesenler/polymesher/pmgui/run_settings.py
- /home/claude/kaynak/workbench/engines/base.py (`_kill_tree`, `_popen_flags`, `decode_line`, `run_process`, to copy patterns from, not import)
- /home/claude/kaynak/bilesenler/polymesher/pmgui/quality.py and /home/claude/kaynak/bilesenler/polymesher/tools/poly_denetim.py
