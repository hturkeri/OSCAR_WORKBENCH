"""MCP çıktı/girdi modelleri (pydantic). Yalnız server.py ve bu dosya `mcp`/pydantic'e bağlıdır.

Not: Bu dosyada `from __future__ import annotations` KULLANILMAZ (SDK şema üretimi gerçek türleri bekler).
"""
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class _Open(BaseModel):
    """Bilinmeyen alanlara izin veren taban (alt katmanlar yeni alan ekleyebilir)."""
    model_config = ConfigDict(extra="allow")


class PatchSpec(BaseModel):
    """create_cfg için yama tanımı: `faces` (yüz numaraları) ya da `labels` (STEP yüz adları) verilir, ikisi birden değil."""
    name: str = Field(description="Yama adı (boşluksuz), ör. 'inlet', 'wall_blade'.")
    type: Optional[str] = Field(default=None, description="wall | inlet | outlet | symmetry | patch | cyclic. "
                                "Verilmezse addan çıkarılır (ör. 'inlet' -> inlet, aksi halde wall).")
    faces: Optional[List[int]] = Field(default=None, description="Yüz numaraları (inspect_geometry'den, 1 tabanlı).")
    labels: Optional[List[str]] = Field(default=None, description="STEP yüz adları (alt dize eşleşmesi).")


class PolymesherInfo(_Open):
    exe: str
    exists: bool
    sha256: Optional[str] = None
    mtime: Optional[str] = None
    gmsh_dll_present: Optional[bool] = None
    release_version: str = ""
    release_notes_file: Optional[str] = None
    dev_prefix: Optional[List[str]] = None


class ServerInfo(_Open):
    server_version: str
    mcp_version: Optional[str] = None
    python: str
    platform: str
    repo_root: str
    mesher_dir: str
    polymesher: PolymesherInfo
    roots: List[Dict[str, Any]]
    work_dir: str
    state_dir: str
    limits: Dict[str, Any]
    pmgui_available: bool
    mesher_cfg_available: bool
    numpy_version: Optional[str] = None
    running_jobs: int = 0
    warnings_tr: List[str] = Field(default_factory=list)
    tools_hint_tr: str = ""


class JobHandle(_Open):
    job_id: str
    kind: str
    state: str
    cwd: str
    cfg_used: Optional[str] = None
    log_path: str
    outputs: Dict[str, Optional[str]] = Field(default_factory=dict)
    effective_changes: List[Dict[str, Any]] = Field(default_factory=list)
    started_at: Optional[str] = None
    warnings_tr: List[str] = Field(default_factory=list)
    hint_tr: str = ""


class JobStatus(_Open):
    job_id: str
    kind: str
    label: str = ""
    state: str
    exit_code: Optional[int] = None
    verdict: Optional[str] = None
    result_line: Optional[str] = None
    current_stage: Optional[str] = None
    current_stage_tr: Optional[str] = None
    stage_index: Optional[int] = None
    n_stages: Optional[int] = None
    pass_no: Optional[int] = None
    progress: Optional[float] = None
    elapsed_s: float = 0.0
    stages: List[Dict[str, Any]] = Field(default_factory=list)
    errors: List[str] = Field(default_factory=list)
    warnings_tr: List[str] = Field(default_factory=list)
    last_lines: List[str] = Field(default_factory=list)
    outputs: Dict[str, Optional[str]] = Field(default_factory=dict)
    rss_mb: Optional[float] = None
    reason: str = ""
    cfg_path: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    hint_tr: str = ""


class WaitStatus(JobStatus):
    finished: bool = False
    waited_s: float = 0.0
    clamped_to_sec: Optional[float] = None
