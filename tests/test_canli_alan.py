"""Canlı alan kanalı (çözücü belleği -> GUI grafiği, dosyasız): protokol, okuyucu, vaka yazıcı, Çözüm hücresi.

Çözücü tarafı (`bilesenler/oscar/fgm/openfoam/src/oscarLive`) burada `LiveWriter` ile taklit edilir; gerçek
çözücüyle uçtan uca sınama: `bilesenler/oscar/fgm/openfoam/tests/oscarLive/run_live_check.py`.
"""
import importlib
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from workbench.engines.oscar_common import gui_dir, load_foamstudio

GUI = gui_dir(SimpleNamespace())
pytestmark = pytest.mark.skipif(not (GUI / "foamstudio" / "core" / "live_fields.py").is_file(),
                                reason="solver başvuru kopyası yok")


def _foamstudio():
    """foamstudio.core modülleri, Workbench motorlarının kullandığı yükleyiciyle (OSCAR kopyası)."""
    return load_foamstudio(SimpleNamespace())


if (GUI / "foamstudio" / "core" / "live_fields.py").is_file():
    _foamstudio()
    lf = importlib.import_module("foamstudio.core.live_fields")


def quad(x0: float, values: dict) -> "lf.LiveSurface":
    """Birim kareyi x0'dan başlatan iki üçgen."""
    points = np.array([[x0, 0, 0], [x0 + 1, 0, 0], [x0 + 1, 1, 0], [x0, 1, 0]], np.float32)
    faces = np.array([3, 0, 1, 2, 3, 0, 2, 3], np.int32)
    return lf.LiveSurface("kesit", points, faces, 2, {k: np.asarray(v, np.float32) for k, v in values.items()})


@pytest.fixture
def channel():
    token = "t" + uuid.uuid4().hex[:10]
    writer = lf.LiveWriter(token, ranks=2, run_id=os.getpid())
    reader = lf.LiveReader(token)
    yield writer, reader
    reader.close()
    writer.close()


def test_frame_roundtrip_merges_ranks(channel):
    writer, reader = channel
    assert reader.poll() is None                      # henüz yayın yok
    r0 = quad(0.0, {"p": [1.0, 2.0], "U": [[1, 0, 0], [0, 2, 0]]})
    r1 = quad(1.0, {"p": [3.0, 4.0], "U": [[0, 0, 3], [4, 0, 0]]})
    writer.set_geometry([[r0], [r1]])
    writer.publish(100, 100.0)
    frame = reader.poll()
    assert frame is not None and frame.time_index == 100 and frame.time == 100.0 and frame.geometry_changed
    s = frame.surfaces["kesit"]
    assert s.points.shape == (8, 3) and s.n_faces == 4
    # ikinci işlemcinin yüzleri birleşik nokta dizisine kaydırılmış, sayaçlar aynı
    assert s.faces.tolist() == [3, 0, 1, 2, 3, 0, 2, 3, 3, 4, 5, 6, 3, 4, 6, 7]
    assert s.fields["p"].tolist() == [1.0, 2.0, 3.0, 4.0]
    assert s.fields["U"].shape == (4, 3)
    assert lf.display_values(s, "U").tolist() == [1.0, 2.0, 3.0, 4.0]
    assert lf.display_values(s, "U:x").tolist() == [1.0, 0.0, 0.0, 4.0]
    assert [k for k, _ in lf.display_keys(frame)] == ["p", "U", "U:x", "U:y", "U:z"]
    assert reader.poll() is None                      # yeni yayın olmadan çerçeve yok


def test_values_update_in_place_without_new_geometry(channel):
    writer, reader = channel
    writer.set_geometry([[quad(0.0, {"p": [1.0, 2.0]})], [quad(1.0, {"p": [3.0, 4.0]})]])
    writer.publish(100, 100.0)
    assert reader.poll().geometry_changed
    writer.publish(200, 200.0, [[quad(0.0, {"p": [5.0, 6.0]})], [quad(1.0, {"p": [7.0, 8.0]})]])
    frame = reader.poll()
    assert frame.time_index == 200 and not frame.geometry_changed
    assert frame.surfaces["kesit"].fields["p"].tolist() == [5.0, 6.0, 7.0, 8.0]
    # yeni nesil (yüzey değişti) -> geometri yeniden kurulur
    writer.set_geometry([[quad(5.0, {"T": [300.0, 310.0]})], [quad(6.0, {"T": [320.0, 330.0]})]])
    writer.publish(201, 201.0)
    frame = reader.poll()
    assert frame.geometry_changed and frame.gen == 2 and frame.field_names() == ["T"]


def test_half_written_frame_is_not_returned(channel):
    writer, reader = channel
    writer.set_geometry([[quad(0.0, {"p": [1.0, 2.0]})], [quad(1.0, {"p": [3.0, 4.0]})]])
    writer.publish(100, 100.0)
    assert reader.poll() is not None
    writer.publish(200, 200.0, hold_odd=True)         # çözücü yazarken yakalandı (seqlock tek)
    assert reader.poll() is None
    writer.publish(300, 300.0)
    assert reader.poll().time_index == 300


def test_request_reaches_solver_and_is_acknowledged(channel):
    writer, reader = channel
    assert writer.take_request() is None
    seq = reader.request(interval=20, fields=["U", "T"],
                         surfaces={"kesit": {"type": "plane", "point": (0, 0, 0.5), "normal": (0, 0, 1)}})
    assert reader.status().pending and reader.status().request_seq == seq
    text = writer.take_request()
    assert "interval 20;" in text and "fields (U T);" in text and "publishNow true;" in text
    assert "kesit { type plane; point (0.0 0.0 0.5); normal (0.0 0.0 1.0); }" in text
    assert not reader.status().pending and writer.take_request() is None


def test_status_and_missing_channel():
    token = "t" + uuid.uuid4().hex[:10]
    reader = lf.LiveReader(token)
    assert not reader.status().attached and reader.poll() is None
    with pytest.raises(lf.LiveUnavailable):
        reader.request(interval=5)
    writer = lf.LiveWriter(token, ranks=1, run_id=os.getpid(), interval=50)
    try:
        st = reader.status()
        assert st.running and st.ranks == 1 and st.interval == 50 and reader.solver_alive()
        writer.close()
        assert reader.status().state == lf.STATE_ENDED   # okuyucu eşlemesi çözücü kapandıktan sonra da geçerli
    finally:
        reader.close()
        writer.close()
    assert not lf.pid_alive(0)


def test_crashed_solver_leftovers_are_removed():
    """Çözücü kanalı kapatmadan ölürse (pid yok) okuyucu kalan blokları temizler; yaşayan çözücüye dokunmaz."""
    token = "t" + uuid.uuid4().hex[:10]
    alive = lf.LiveWriter(token, ranks=1, run_id=os.getpid())
    reader = lf.LiveReader(token)
    try:
        assert not reader.remove_stale() and reader.status().attached
    finally:
        reader.close()
        alive.close()
    dead_pid = 2 ** 22 + 12345                         # pid_max üstü: böyle bir süreç yok
    writer = lf.LiveWriter(token, ranks=1, run_id=dead_pid)
    writer.set_geometry([[quad(0.0, {"p": [1.0, 2.0]})]])
    writer.publish(10, 10.0)
    reader = lf.LiveReader(token)
    try:
        assert reader.poll() is not None
        assert reader.remove_stale()
        if not lf.WINDOWS:
            assert not [n for n in os.listdir(lf.SHM_DIR) if n.startswith(f"OSCAR-live-{token}-")]
            assert not lf.LiveReader(token).attach()
    finally:
        reader.close()
        writer._ctl.close()
        writer._ctl = None
        for m in writer._data:
            m.close()


def test_request_text():
    assert lf.format_request() == "\n"
    assert lf.surface_entry({"type": "patch", "patches": ["wall", "in let"]}) == 'type patch; patches ("wall" "in let");'
    with pytest.raises(ValueError):
        lf.surface_entry({"type": "sphere"})


def test_casewriter_writes_function_object_only_with_library(tmp_path):
    fs = _foamstudio()
    CaseWriter, CaseModel = fs.casewriter.CaseWriter, fs.model.CaseModel
    model = CaseModel()
    model.live.surfaces = [{"name": "orta kesit", "type": "plane", "point": [0, 0, 0], "normal": [0, 0, 1]}]
    w = CaseWriter(model, tmp_path)
    assert w.live_function_object() == {}                      # kurulumda liboscarLive yok
    w.live_lib = True
    fo = w.live_function_object()["oscarLive"]
    assert fo["type"] == "oscarLiveFields" and fo["libs"] == '("liboscarLive.dll")'
    assert fo["token"] == f'"{model.live.token}"' and fo["interval"] == 100 and fo["fields"] == "(U p T)"
    assert fo["surfaces"]["orta_kesit"] == {"type": "plane", "point": "(0.0 0.0 0.0)", "normal": "(0.0 0.0 1.0)"}
    assert "oscarLive" in w.function_objects()
    model.live.enabled = False
    assert w.live_function_object() == {}
    # model dosyasına yazılır / geri okunur; eski dosyada anahtar yoksa varsayılan
    import json
    again = CaseModel.from_dict(json.loads(model.to_json()))
    assert again.live.token == model.live.token and again.live.surfaces == model.live.surfaces
    assert CaseModel.from_dict({}).live.enabled


def test_solution_cell_settings_override_model(tmp_path):
    fs = _foamstudio()
    CaseWriter, CaseModel = fs.casewriter.CaseWriter, fs.model.CaseModel
    from workbench.engines.base import EngineError
    from workbench.engines.solution_oscar import OscarSolutionEngine
    eng = OscarSolutionEngine()
    logs = []

    def run(settings, inst):
        model = CaseModel()
        w = CaseWriter(model, tmp_path)
        ctx = SimpleNamespace(cell=SimpleNamespace(settings=settings), log=logs.append)
        eng._set_live(ctx, model, w, inst)
        return model, w

    with_lib = SimpleNamespace(has_lib=lambda name: name == "oscarLive")
    model, w = run({"live_interval": 50, "live_fields": "U, T", "live_plane": "0 0 0.1 0 0 1"}, with_lib)
    assert w.live_lib and model.live.interval == 50 and model.live.fields == ["U", "T"]
    assert model.live.surfaces == [{"name": "live_plane", "type": "plane", "point": [0.0, 0.0, 0.1],
                                    "normal": [0.0, 0.0, 1.0]}]
    assert "Canlı alan kanalı açık" in logs[-1]
    model, w = run({"live_patches": "wall outlet"}, with_lib)
    assert model.live.surfaces == [{"name": "live_zones", "type": "patch", "patches": ["wall", "outlet"]}]
    model, w = run({}, SimpleNamespace(has_lib=lambda name: False))
    assert not w.live_lib and "liboscarLive yok" in logs[-1]
    model, w = run({}, None)                                    # küme (HPC) koşusu
    assert not w.live_lib and "küme" in logs[-1]
    model, w = run({"live_enabled": "false"}, with_lib)
    assert not w.live_lib and not model.live.enabled
    with pytest.raises(EngineError):
        run({"live_plane": "0 0 0 0 0 0"}, with_lib)
