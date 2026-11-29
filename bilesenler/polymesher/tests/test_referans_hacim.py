"""Sahibin referans Fluent poly mesh'inde hacim / komşu oranı yeniden üretimi (dosya yoksa atlanır).

Sayılar tek bir mesh'in ölçümüdür, kabul eşiği değildir (docs/poly_denetim_temel/referans_hacim_gecisi.md).
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

REF = os.environ.get("PM_REF_H5", "/home/claude/pm/ref/fluent_poly_bl3_20261118/swirler_poly_bl3.msh.h5")


@pytest.mark.skipif(not os.path.exists(REF), reason="referans .msh.h5 yok")
def test_reference_volume_transition():
    pytest.importorskip("h5py")
    import referans_hacim_gecisi as rh
    o = rh.calistir(REF)
    assert o["sha_eslesti"]
    s, b = o["sahip"], o["biz"]
    assert o["ek"]["pozitif_sonlu_hacim"]
    for k, v in s.items():
        if k.endswith("_320"):
            continue
        if isinstance(v, float):
            assert b[k] == pytest.approx(v, rel=1e-12), k
        else:
            assert b[k] == v, k
    # kendi iki bağımsız hesabımız (aynı tanım, farklı referans noktası) ve kapanma, TÜM hücreler
    assert b["hacim_bagil_fark_320"] < 1e-10
    assert b["kapanma_hatasi_320"] < 1e-14
