from io import BytesIO
import xml.etree.ElementTree as ET
import zipfile
import pandas as pd

SATIS_VE_KAPANIS = {
    "600", "601", "602", "640", "642", "644", "645", "646", "647", "649",
    "671", "679", "690", "691", "692",
}

SUTUNLAR = [
    "Dosya", "Tarih", "Yevmiye No", "Hesap Kodu", "Ana Hesap",
    "Hesap Adi", "Borc", "Alacak", "Aciklama",
]


def _yerel_ad(tag: str) -> str:
    return tag.split("}")[-1].lower() if "}" in tag else tag.lower()


def _parse_float(val: str) -> float:
    if not val:
        return 0.0
    s = val.strip().replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def _tr_norm(text: str) -> str:
    return (text or "").strip().lower().translate(str.maketrans("çğıöşü", "cgiosu"))


def _borc_alacak_al(elem: ET.Element) -> tuple[float, float]:
    borc = 0.0
    alacak = 0.0
    tutar_aday = 0.0
    yon = ""

    for ch in elem.iter():
        ad = _yerel_ad(ch.tag)
        txt = (ch.text or "").strip()
        if not txt:
            continue
        if "debit" in ad and "credit" not in ad:
            borc = max(borc, _parse_float(txt))
        elif "credit" in ad and "debit" not in ad:
            alacak = max(alacak, _parse_float(txt))
        elif "amount" in ad:
            tutar_aday = max(tutar_aday, _parse_float(txt))
            for _, av in ch.attrib.items():
                nv = _tr_norm(str(av))
                if nv in ("d", "debit", "borc"):
                    yon = "borc"
                elif nv in ("c", "credit", "alacak"):
                    yon = "alacak"
        elif "debitcredit" in ad or "sign" in ad or "direction" in ad:
            nv = _tr_norm(txt)
            if nv in ("d", "debit", "borc"):
                yon = "borc"
            elif nv in ("c", "credit", "alacak"):
                yon = "alacak"

    if borc == 0.0 and alacak == 0.0 and tutar_aday > 0.0:
        if yon == "alacak":
            alacak = tutar_aday
        else:
            borc = tutar_aday
    return borc, alacak


def _xml_satir_oku(xml_bytes: bytes, dosya_adi: str) -> list[dict]:
    satirlar = []
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return satirlar

    yevmiyeler = [e for e in root.iter() if _yerel_ad(e.tag) in ("entry", "journalentry")]
    if not yevmiyeler:
        yevmiyeler = [root]

    for y_idx, y_elem in enumerate(yevmiyeler, start=1):
        yev_no = ""
        yev_tarih = ""
        for sub in y_elem.iter():
            ad = _yerel_ad(sub.tag)
            txt = (sub.text or "").strip()
            if not txt:
                continue
            if "entrynumber" in ad and not yev_no:
                yev_no = txt
            elif ("postingdate" in ad or "entrydate" in ad or ad == "date") and not yev_tarih:
                yev_tarih = txt[:10]
        if not yev_no:
            yev_no = f"Y-{y_idx}"

        for sub in y_elem.iter():
            ad = _yerel_ad(sub.tag)
            if "detail" in ad or "line" in ad or "entrydetail" in ad:
                hesap_kodu = ""
                hesap_adi = ""
                aciklama = ""
                satir_tarih = yev_tarih

                for child in sub.iter():
                    c_ad = _yerel_ad(child.tag)
                    c_txt = (child.text or "").strip()
                    if not c_txt:
                        continue
                    if any(k in c_ad for k in ("accountmainid", "accountid", "glaccount", "accountcode")):
                        if not hesap_kodu:
                            hesap_kodu = c_txt
                    elif any(k in c_ad for k in ("accountmaindescription", "accountdescription", "accountname")):
                        if not hesap_adi:
                            hesap_adi = c_txt
                    elif any(k in c_ad for k in ("description", "note", "narrative", "memo")):
                        if not aciklama:
                            aciklama = c_txt
                    elif "date" in c_ad and not satir_tarih:
                        satir_tarih = c_txt[:10]

                borc, alacak = _borc_alacak_al(sub)
                if hesap_kodu or borc > 0 or alacak > 0:
                    kod = hesap_kodu.strip()
                    ana = kod.split(".")[0].split("-")[0][:3]
                    satirlar.append({
                        "Dosya": dosya_adi,
                        "Tarih": satir_tarih,
                        "Yevmiye No": yev_no,
                        "Hesap Kodu": kod,
                        "Ana Hesap": ana,
                        "Hesap Adi": hesap_adi.strip(),
                        "Borc": borc,
                        "Alacak": alacak,
                        "Aciklama": aciklama.strip(),
                    })
    return satirlar


def dosyalari_yukle(dosyalar: list) -> pd.DataFrame:
    tum = []
    for f in dosyalar:
        ad = f.name
        icerik = f.getvalue()
        k_ad = ad.lower()
        if k_ad.endswith(".zip"):
            try:
                with zipfile.ZipFile(BytesIO(icerik)) as zf:
                    for info in zf.infolist():
                        if not info.is_dir() and info.filename.lower().endswith(".xml"):
                            tum.extend(_xml_satir_oku(zf.read(info.filename), info.filename))
            except Exception:
                continue
        elif k_ad.endswith(".xml"):
            tum.extend(_xml_satir_oku(icerik, ad))
        elif k_ad.endswith(".xlsx"):
            try:
                df_xl = pd.read_excel(BytesIO(icerik))
                tum.extend(df_xl.to_dict(orient="records"))
            except Exception:
                continue
        elif k_ad.endswith(".csv"):
            try:
                df_csv = pd.read_csv(BytesIO(icerik))
                tum.extend(df_csv.to_dict(orient="records"))
            except Exception:
                continue

    if not tum:
        return pd.DataFrame(columns=SUTUNLAR)

    df = pd.DataFrame(tum)
    for col in SUTUNLAR:
        if col not in df.columns:
            df[col] = "" if col not in ("Borc", "Alacak") else 0.0
    df["Hesap Kodu"] = df["Hesap Kodu"].fillna("").astype(str).str.strip()
    df["Ana Hesap"] = df["Ana Hesap"].fillna("").astype(str).str.strip()
    df["Hesap Adi"] = df["Hesap Adi"].fillna("").astype(str).str.strip()
    df["Aciklama"] = df["Aciklama"].fillna("").astype(str).str.strip()
    df["Borc"] = pd.to_numeric(df["Borc"], errors="coerce").fillna(0.0)
    df["Alacak"] = pd.to_numeric(df["Alacak"], errors="coerce").fillna(0.0)
    return df


def hesap_analizi_hazirla(df: pd.DataFrame, hesap_onekleri: list[str] | None = None) -> dict:
    if df.empty:
        return {
            "satir_sayisi": 0,
            "borc": 0.0,
            "alacak": 0.0,
            "net": 0.0,
            "hesap_tablosu": pd.DataFrame(),
            "aciklama_tablosu": pd.DataFrame(),
        }

    alt_df = df.copy()
    if hesap_onekleri:
        onek_temiz = [k.strip() for k in hesap_onekleri if k.strip()]
        mask = pd.Series(False, index=alt_df.index)
        for onek in onek_temiz:
            mask = mask | alt_df["Hesap Kodu"].str.startswith(onek, na=False) | alt_df["Ana Hesap"].str.startswith(onek, na=False)
        alt_df = alt_df[mask].copy()

    if alt_df.empty:
        return {
            "satir_sayisi": 0,
            "borc": 0.0,
            "alacak": 0.0,
            "net": 0.0,
            "hesap_tablosu": pd.DataFrame(),
            "aciklama_tablosu": pd.DataFrame(),
        }

    alt_df["Net"] = alt_df["Borc"] - alt_df["Alacak"]
    alt_df["Tam Aciklama"] = alt_df["Aciklama"].apply(lambda x: x if x else "Aciklama Yazilmamis")

    hesap_ozet = (
        alt_df.groupby(["Hesap Kodu", "Hesap Adi"], dropna=False, as_index=False)[["Borc", "Alacak", "Net"]]
        .sum()
        .sort_values("Borc", ascending=False)
        .reset_index(drop=True)
    )
    hesap_ozet["Bakiye Yonu"] = hesap_ozet["Net"].apply(
        lambda x: "Borc" if x > 0.005 else ("Alacak" if x < -0.005 else "Kapali")
    )

    aciklama_ozet = (
        alt_df.groupby("Tam Aciklama", as_index=False)[["Borc", "Alacak", "Net"]]
        .sum()
        .sort_values("Borc", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "satir_sayisi": int(len(alt_df)),
        "borc": float(alt_df["Borc"].sum()),
        "alacak": float(alt_df["Alacak"].sum()),
        "net": float(alt_df["Net"].sum()),
        "hesap_tablosu": hesap_ozet,
        "aciklama_tablosu": aciklama_ozet,
    }


def gider_ozeti_hazirla(df: pd.DataFrame, hesap_filtresi: str = "") -> dict:
    if df.empty:
        return {"satir_sayisi": 0, "borc": 0.0, "alacak": 0.0, "net": 0.0, "aciklama_tablosu": pd.DataFrame()}

    g_df = df[
        df["Ana Hesap"].str.startswith(("6", "7"), na=False)
        & (~df["Ana Hesap"].isin(SATIS_VE_KAPANIS))
    ].copy()

    if hesap_filtresi:
        g_df = g_df[
            g_df["Hesap Kodu"].str.startswith(hesap_filtresi, na=False)
            | g_df["Ana Hesap"].str.startswith(hesap_filtresi, na=False)
        ].copy()

    if g_df.empty:
        return {"satir_sayisi": 0, "borc": 0.0, "alacak": 0.0, "net": 0.0, "aciklama_tablosu": pd.DataFrame()}

    g_df["Tam Aciklama"] = g_df["Aciklama"].apply(lambda x: x.strip() if str(x).strip() else "Aciklama Yazilmamis")
    g_df["Net"] = g_df["Borc"] - g_df["Alacak"]

    ozet = (
        g_df.groupby("Tam Aciklama", as_index=False)[["Borc", "Alacak", "Net"]]
        .sum()
        .sort_values("Borc", ascending=False)
        .reset_index(drop=True)
    )
    return {
        "satir_sayisi": int(len(g_df)),
        "borc": float(g_df["Borc"].sum()),
        "alacak": float(g_df["Alacak"].sum()),
        "net": float(g_df["Net"].sum()),
        "aciklama_tablosu": ozet,
    }
