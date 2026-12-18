"""pmyerel — polyMesher için yerel yeniden ağ (tasarım bölgesi).

CAD'de küçük bir değişiklikten sonra önceki ağın değişmeyen kısmını korur, yalnız değişen bölgeyi yeniden ağlar ve
uyumlu (conformal) tek polyMesh'e birleştirir. Saf Python + numpy; Gmsh Python modülü ve PyQt gerekmez.
Belge: docs/yerel_yeniden_ag.md.  Komut satırı: `python -m pmyerel --help` (bilesenler/polymesher dizininden).

Alt modüller (adları işlevlerle çakışmasın diye paket düzeyinde işlevler ayrı adla verilir):
  fark, bolge, kes, onbellek, birlestir, calistir, polymesh, denetim, cfg, surec
"""
from .birlestir import Arayuz, BirlestirmeHatasi
from .birlestir import birlestir as bolgeleri_birlestir
from .bolge import BolgePlani, BolgeReddi, bolge_sec, sabit_plan
from .calistir import calistir as yerel_ag
from .denetim import denetle, eslesme_dogrula
from .fark import yuz_farki
from .kes import KesimHatasi
from .kes import kes as step_kes
from .polymesh import PolyMesh
from .polymesh import oku as polymesh_oku
from .polymesh import yaz as polymesh_yaz
from .surec import IptalEdildi, SurecHatasi, yuzler_json

__all__ = ["yerel_ag", "yuz_farki", "yuzler_json", "bolge_sec", "sabit_plan", "BolgePlani", "BolgeReddi", "step_kes", "KesimHatasi",
           "bolgeleri_birlestir", "Arayuz", "BirlestirmeHatasi", "denetle", "eslesme_dogrula", "PolyMesh", "polymesh_oku", "polymesh_yaz", "SurecHatasi",
           "IptalEdildi"]
__version__ = "1.0"
