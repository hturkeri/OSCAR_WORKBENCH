"""Yüz imzaları ve eski / yeni CAD farkı.

Girdi: `polyMesher --faces-json` çıktıları (surec.yuzler_json). Yüzler önce tam imzayla (tür, alan, merkez, sınır kutusu,
çevre, eğri sayısı; adlar ve yama adları da aynıysa) bire bir eşlenir; kalanlar ada göre (ad iki tarafta tekse) ya da
ortak değişmemiş sınır eğrilerine göre "değişen" çiftine bağlanır; gerisi eklenen / silinen yüzdür.

Değişen kutu (eski ∪ yeni): eklenen / silinen yüzlerin kutuları + değişen çiftlerde YALNIZ değişen sınır eğrilerinin
kutuları (yüzeyi analitik ve en az bir eğrisi değişmemiş yüz: delik taşınan düzlem duvar gibi; yüzey aynı kalır, değişiklik
yereldir). Analitik olmayan ya da hiçbir eğrisi korunmayan değişen yüz bütün kutusuyla sayılır (temkinli).
"""
from __future__ import annotations

import numpy as np

ANALITIK = {"Plane", "Cylinder", "Cone", "Sphere", "Torus"}
VARSAYILAN_TOLERANS = 1e-6   # model köşegenine bağıl


def model_kosegeni(*yz) -> float:
    k = 0.0
    for d in yz:
        b = d["bbox"]
        k = max(k, float(np.linalg.norm(np.array(b[3:]) - np.array(b[:3]))))
    return k


def _dizi(ogeler, alan, n):
    return np.array([o[alan] for o in ogeler], float).reshape(len(ogeler), n)


def _esle(eski, yeni, L, tol, alanlar, ek_esit=None, tur=True):
    """Bire bir imza eşlemesi. alanlar: [(ad, boyut, ölçek üssü)]. Dönüş: eski indis -> yeni indis (dict)."""
    es = {}
    if not eski or not yeni:
        return es
    me, my = _dizi(eski, "centre", 3), _dizi(yeni, "centre", 3)
    dig_e = [(_dizi(eski, a, n), _dizi(yeni, a, n), tol * L ** us) for a, n, us in alanlar]
    te = [o.get("type", "") for o in eski]
    ty = np.array([o.get("type", "") for o in yeni])
    sira = np.argsort(my[:, 0], kind="stable")
    mx = my[sira, 0]
    dolu = np.zeros(len(yeni), bool)
    for i in range(len(eski)):
        a = np.searchsorted(mx, me[i, 0] - tol * L, side="left")
        b = np.searchsorted(mx, me[i, 0] + tol * L, side="right")
        aday = sira[a:b]
        if not len(aday):
            continue
        ok = ~dolu[aday] & ((ty[aday] == te[i]) if tur else True) & (np.abs(my[aday] - me[i]).max(axis=1) <= tol * L)
        for de, dy, t in dig_e:
            ok &= np.abs(dy[aday] - de[i]).max(axis=1) <= t
        for j in aday[ok]:
            if ek_esit is None or ek_esit(eski[i], yeni[int(j)]):
                es[i] = int(j)
                dolu[j] = True
                break
    return es


def _kutu_birlesim(kutular):
    if not kutular:
        return None
    k = np.array(kutular, float)
    return [float(x) for x in np.concatenate([k[:, :3].min(axis=0), k[:, 3:].max(axis=0)])]


def _dogru_yonu(c):
    """Doğru parçasının birim yönü: sınır kutusunun köşegenlerinden biri (eksene paralel olmayan parçada işaret belirsizliği
    kutunun dört köşegeni denenerek çağıran tarafından çözülür). Dönüş: aday birim yönler."""
    b = np.array(c["bbox"], float)
    d = b[3:] - b[:3]
    n = float(np.linalg.norm(d))
    if n <= 0:
        return []
    return [d * np.array(s, float) / n for s in ((1, 1, 1), (1, 1, -1), (1, -1, 1), (1, -1, -1))]


def _eksen_dogrulari(eski_egri, yeni_egri, eps):
    """Eksene paralel doğru kenarları aynı taşıyıcı doğruda BİRLEŞİK kapsama olarak karşılaştırır: iki parçanın tek parçaya
    birleşmesinde (ya da tersi) yalnız arada kalan aralık değişmiş sayılır. Dönüş: (kutular, kalan eski, kalan yeni)."""
    gruplar, kalan = [], ([], [])
    for t, egriler in enumerate((eski_egri, yeni_egri)):
        for c in egriler:
            b = np.array(c["bbox"], float)
            d = b[3:] - b[:3]
            k = int(np.argmax(d))
            o = [i for i in range(3) if i != k]
            if c.get("type") != "Line" or d[k] <= 10 * eps or max(d[o]) > 4 * eps or abs(d[k] - c["length"]) > 4 * eps:
                kalan[t].append(c)
                continue
            m = (b[3:] + b[:3]) / 2
            g = next((g for g in gruplar if g[0] == k and np.abs(g[1][o] - m[o]).max() <= 2 * eps), None)
            if g is None:
                g = (k, m, ([], []))
                gruplar.append(g)
            g[2][t].append((m[k] - c["length"] / 2, m[k] + c["length"] / 2, c))
    kutular = []
    for k, m, (e, y) in gruplar:
        if not e or not y:
            kalan[0].extend(s[2] for s in e)
            kalan[1].extend(s[2] for s in y)
            continue
        uclar = sorted({u for s in e + y for u in s[:2]})
        for a, b in zip(uclar, uclar[1:]):
            x = (a + b) / 2
            if b - a > 4 * eps and any(s[0] < x < s[1] for s in e) != any(s[0] < x < s[1] for s in y):
                p, q = m.copy(), m.copy()
                p[k], q[k] = a, b
                kutular.append(list(p - eps) + list(q + eps))
    return kutular, kalan[0], kalan[1]


def _egri_kutulari(eski_egri, yeni_egri, eps):
    """Değişen eğrilerin kutuları. Aynı doğru üzerinde uzayan / kısalan doğru parçası çiftlerinde (komşu özelliğin kayması
    yüzünden bir ucu oynayan uzun kenar) yalnız FARK aralığı sayılır; diğer eğriler bütün kutularıyla."""
    kutular, eski_egri, yeni_egri = _eksen_dogrulari(eski_egri, yeni_egri, eps)
    kalan_y = list(yeni_egri)
    for e in eski_egri:
        es = None
        if e.get("type") == "Line":
            me, le = np.array(e["centre"], float), float(e["length"])
            for k, y in enumerate(kalan_y):
                if y.get("type") != "Line":
                    continue
                my, ly = np.array(y["centre"], float), float(y["length"])
                for u in _dogru_yonu(e):
                    if any(abs(abs(float(np.dot(u, v))) - 1.0) <= 1e-9 for v in _dogru_yonu(y)) and \
                            float(np.linalg.norm(np.cross(my - me, u))) <= eps:
                        te, ty = 0.0, float(np.dot(my - me, u))
                        a0, a1, b0, b1 = te - le / 2, te + le / 2, ty - ly / 2, ty + ly / 2
                        if min(a1, b1) - max(a0, b0) <= eps:      # örtüşmüyor: ayrı eğriler
                            continue
                        es = (k, [(min(a0, b0), max(a0, b0)), (min(a1, b1), max(a1, b1))], me, u)
                        break
                if es:
                    break
        if es is None:
            kutular.append(e["bbox"])
            continue
        k, araliklar, me, u = es
        kalan_y.pop(k)
        for t0, t1 in araliklar:
            if t1 - t0 > eps:
                p, q = me + t0 * u, me + t1 * u
                kutular.append(list(np.minimum(p, q) - eps) + list(np.maximum(p, q) + eps))
    kutular += [y["bbox"] for y in kalan_y]
    return kutular


def yuz_farki(eski: dict, yeni: dict, *, eski_yama: dict | None = None, yeni_yama: dict | None = None,
              tolerans: float = VARSAYILAN_TOLERANS) -> dict:
    """eski / yeni: --faces-json sözlükleri; *_yama: yüz numarası -> yama adı (cfg'den; yoksa yamalar karşılaştırılmaz).

    Dönüş: {ayni[[e, y]], degisen[{eski, yeni, neden, yerel}], eklenen[y], silinen[e], degisen_kutu[6]|None,
            geometri_degisti, yama_degisti, tolerans, kosegen}."""
    L = model_kosegeni(eski, yeni)
    fe, fy = eski["faces"], yeni["faces"]
    ce, cy = eski.get("curves", []), yeni.get("curves", [])
    # eğriler
    c_es = _esle(ce, cy, L, tolerans, [("length", 1, 1), ("bbox", 6, 1)])
    ce_id = {c["id"]: i for i, c in enumerate(ce)}
    cy_id = {c["id"]: i for i, c in enumerate(cy)}
    egri_e2y = {ce[i]["id"]: cy[j]["id"] for i, j in c_es.items()}
    egri_y_eslesen = set(egri_e2y.values())

    def adlar_uyumlu(a, b):
        return not a.get("name") or not b.get("name") or a["name"] == b["name"]

    es = _esle(fe, fy, L, tolerans, [("area", 1, 2), ("bbox", 6, 1), ("perimeter", 1, 1), ("n_curves", 1, 0)], adlar_uyumlu)
    ayni, degisen = [], []
    yama_degisti = False
    for i, j in sorted(es.items()):
        e, y = fe[i], fy[j]
        if eski_yama is not None and yeni_yama is not None and eski_yama.get(e["id"]) != yeni_yama.get(y["id"]):
            yama_degisti = True
        ayni.append([e["id"], y["id"]])
    kal_e = [i for i in range(len(fe)) if i not in es]
    dolu_y = set(es.values())
    kal_y = [j for j in range(len(fy)) if j not in dolu_y]
    cift = []
    # ada göre (iki tarafta da tek olan adlar)
    ad_e, ad_y = {}, {}
    for i in kal_e:
        ad_e.setdefault(fe[i].get("name") or "", []).append(i)
    for j in kal_y:
        ad_y.setdefault(fy[j].get("name") or "", []).append(j)
    for ad, le in ad_e.items():
        if ad and len(le) == 1 and len(ad_y.get(ad, [])) == 1:
            cift.append((le[0], ad_y[ad][0], "ad"))
    kal_e = [i for i in kal_e if i not in {c[0] for c in cift}]
    kal_y = [j for j in kal_y if j not in {c[1] for c in cift}]
    # ortak değişmemiş eğrilere göre
    if kal_e and kal_y:
        ortak = []
        for i in kal_e:
            ey = {egri_e2y[c] for c in fe[i].get("curves", []) if c in egri_e2y}
            for j in kal_y:
                if fe[i].get("type") != fy[j].get("type") or not adlar_uyumlu(fe[i], fy[j]):
                    continue
                n = len(ey & set(fy[j].get("curves", [])))
                if n:
                    ortak.append((-n, i, j))
        ke, ky = set(), set()
        for n, i, j in sorted(ortak):
            if i in ke or j in ky:
                continue
            ke.add(i)
            ky.add(j)
            cift.append((i, j, "egri"))
        kal_e = [i for i in kal_e if i not in ke]
        kal_y = [j for j in kal_y if j not in ky]
    kutular = []
    for i, j, nasil in cift:
        e, y = fe[i], fy[j]
        d_e = [c for c in e.get("curves", []) if c not in egri_e2y]
        d_y = [c for c in y.get("curves", []) if c not in egri_y_eslesen]
        korunan = len(e.get("curves", [])) - len(d_e)
        yerel = bool(d_e or d_y) and korunan > 0 and e.get("type") in ANALITIK and e.get("type") == y.get("type")
        if yerel:
            kutular += _egri_kutulari([ce[ce_id[c]] for c in d_e], [cy[cy_id[c]] for c in d_y], tolerans * L)
        else:
            kutular += [e["bbox"], y["bbox"]]
        degisen.append({"eski": e["id"], "yeni": y["id"], "eslesme": nasil, "yerel": yerel,
                        "degisen_egri": {"eski": d_e, "yeni": d_y}})
    kutular += [fe[i]["bbox"] for i in kal_e] + [fy[j]["bbox"] for j in kal_y]
    geo = bool(degisen or kal_e or kal_y)
    return {"ayni": ayni, "degisen": degisen, "eklenen": [fy[j]["id"] for j in kal_y], "silinen": [fe[i]["id"] for i in kal_e],
            "degisen_kutu": _kutu_birlesim(kutular), "geometri_degisti": geo, "yama_degisti": yama_degisti,
            "tolerans": tolerans, "kosegen": L}


def yuz_imzasi(yz: dict, yama: dict | None = None) -> dict:
    """Bölge / model geometri imzası (parmak izinin geometri bölümü): STEP baytlarına değil yüz imzalarına dayanır."""
    return {"bbox": yz["bbox"],
            "faces": [{"type": f.get("type", ""), "area": f["area"], "centre": f["centre"], "bbox": f["bbox"],
                       "perimeter": f.get("perimeter", 0.0), "n_curves": f.get("n_curves", 0), "name": f.get("name", ""),
                       "yama": (yama or {}).get(f["id"], "")} for f in yz["faces"]]}


def imzalar_ayni(a: dict, b: dict, tolerans: float = VARSAYILAN_TOLERANS) -> bool:
    """İki geometri imzası toleransla aynı mı (yüzler bire bir, yama ve adlar dahil)."""
    fa, fb = a["faces"], b["faces"]
    if len(fa) != len(fb):
        return False
    L = model_kosegeni(a, b)
    es = _esle(fa, fb, L, tolerans, [("area", 1, 2), ("bbox", 6, 1), ("perimeter", 1, 1), ("n_curves", 1, 0)],
               lambda x, y: x.get("yama", "") == y.get("yama", "") and x.get("name", "") == y.get("name", ""))
    return len(es) == len(fa)
