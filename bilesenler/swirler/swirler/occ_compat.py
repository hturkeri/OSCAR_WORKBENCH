"""
OCP (cadquery-ocp) sürümleri arasında küçük API farklarını gizleyen katman.

- OCP 7.7 – 7.9 : statik metotlar "_s" son ekiyle (TopoDS.Face_s, BRepGProp.VolumeProperties_s)
                  ve TopTools_ListOfShape sınıfı.
- OCP 8.x       : TopoDS bir isim alanı oldu (TopoDS.Face), listeler OCP.collections altında.

Kodun geri kalanı yalnızca buradaki yardımcıları kullanır; böylece kullanıcı hangi
cadquery-ocp sürümünü kurarsa kursun uygulama çalışır.
"""
from __future__ import annotations

from OCP.TopoDS import TopoDS

try:  # OCP 7.x
    from OCP.TopTools import TopTools_ListOfShape as ListOfShape  # type: ignore
except ImportError:  # OCP 8.x
    from OCP.collections import List_TopoDS_Shape as ListOfShape  # type: ignore

try:  # OCP 7.x
    from OCP.TColgp import TColgp_HArray1OfPnt as HArray1OfPnt  # type: ignore
except ImportError:  # OCP 8.x
    from OCP.collections import HArray1_gp_Pnt as HArray1OfPnt  # type: ignore


def static(cls, name: str):
    """Sınıfın statik metodunu sürümden bağımsız döndürür (önce 'name_s', sonra 'name')."""
    fn = getattr(cls, name + "_s", None)
    if fn is None:
        fn = getattr(cls, name)
    return fn


def to_face(shape):
    return static(TopoDS, "Face")(shape)


def to_edge(shape):
    return static(TopoDS, "Edge")(shape)


def to_solid(shape):
    return static(TopoDS, "Solid")(shape)


def shape_list(shapes) -> "ListOfShape":
    lst = ListOfShape()
    for s in shapes:
        lst.Append(s)
    return lst


def ocp_version() -> str:
    try:
        from importlib.metadata import version

        return version("cadquery-ocp")
    except Exception:  # pragma: no cover
        try:
            import OCP

            return getattr(OCP, "__version__", "?")
        except Exception:
            return "?"


def quiet_occ() -> None:
    """STEP/IGES yazıcılarının konsola bastığı istatistik mesajlarını kapatır."""
    try:
        from OCP.Message import Message, Message_Gravity

        msgr = static(Message, "DefaultMessenger")()
        prs = msgr.Printers()
        for i in range(1, prs.Size() + 1):
            prs.Value(i).SetTraceLevel(Message_Gravity.Message_Fail)
    except Exception:
        pass
