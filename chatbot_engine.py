import os
import re
import pandas as pd
import requests
import streamlit as st
from edefter_engine import gider_ozeti_hazirla, hesap_analizi_hazirla


def api_anahtarini_coz(kullanici_girdisi: str = "") -> str:
    if kullanici_girdisi and kullanici_girdisi.strip():
        return kullanici_girdisi.strip()
    try:
        if "GOOGLE_API_KEY" in st.secrets:
            return str(st.secrets["GOOGLE_API_KEY"]).strip()
    except Exception:
        pass
    return os.getenv("GOOGLE_API_KEY", "").strip()


def _tr_norm(text: str) -> str:
    return (text or "").lower().translate(str.maketrans("çğıöşü", "cgiosu"))


def _hedef_hesaplari_bul(soru: str) -> list[str]:
    norm = _tr_norm(soru)
    kodlar = re.findall(r"\b([1-8]\d{0,2}(?:\.\d+)?)\b", norm)
    if kodlar:
        return list(dict.fromkeys(kodlar))

    if "kdv" in norm:
        return ["191", "391"]
    if any(k in norm for k in ("satis", "ciro", "hasilat")):
        return ["600", "610"]
    if any(k in norm for k in ("banka", "kasa", "nakit")):
        return ["100", "102"]
    if any(k in norm for k in ("alici", "alacak", "musteri")):
        return ["120"]
    if any(k in norm for k in ("satici", "tedarikci", "borc")):
        return ["320"]
    if any(k in norm for k in ("stok", "malzeme", "ticari mal")):
        return ["150", "153"]
    if any(k in norm for k in ("gider", "maliyet")):
        return ["6", "7"]
    return []


def _gemini_yorum_al(soru: str, ozet_metni: str, api_key: str) -> str | None:
    if not api_key:
        return None
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={api_key}"
    )
    prompt = (
        "Turk vergi ve muhasebe denetimi odakli bir finansal asistansin. "
        "Asagidaki e-Defter hesap ozetine bagli kal; veride olmayan rakam uretme. "
        "Sorulan hesap(lar)a dogrudan odaklan, sayilari ondalikli (1.234,56 TL) yaz ve kisa, net cevap ver.\n\n"
        f"HESAP OZETI:\n{ozet_metni}\n\n"
        f"SORU:\n{soru}"
    )
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    try:
        r = requests.post(url, json=payload, timeout=20)
        if r.status_code == 200:
            data = r.json()
            adaylar = data.get("candidates", [])
            if adaylar:
                parcalar = adaylar[0].get("content", {}).get("parts", [])
                if parcalar and "text" in parcalar[0]:
                    return parcalar[0]["text"].strip()
    except Exception:
        return None
    return None


def sohbet_yaniti_uret(
    soru: str,
    df: pd.DataFrame,
    api_key_girdisi: str = "",
) -> tuple[str, pd.DataFrame | None]:
    if df.empty:
        temel = (
            "Henuz e-Defter (`.xml`/`.zip`) veya tablo yuklenmedi. "
            "Dosya yuklersen sordugun hesabin borc, alacak, net bakiye ve aciklama detaylarini getirebilirim."
        )
        anahtar = api_anahtarini_coz(api_key_girdisi)
        yorum = _gemini_yorum_al(soru, "Veri yuklenmedi.", anahtar)
        return (f"{temel}\n\n**Asistan Yorumu:**\n{yorum}" if yorum else temel), None

    hedefler = _hedef_hesaplari_bul(soru)
    norm = _tr_norm(soru)

    if hedefler == ["6", "7"] and any(k in norm for k in ("gider", "maliyet")):
        gider_tek = hedefler[0] if len(hedefler) == 1 and hedefler[0] in ("6", "7") else ""
        g_bilgi = gider_ozeti_hazirla(df, hesap_filtresi=gider_tek)
        tablo = g_bilgi["aciklama_tablosu"]
        if g_bilgi["satir_sayisi"] == 0:
            return "Gider hesaplarinda kayit bulunamadi.", None
        temel = (
            f"**Gider Hesaplari** icin **{g_bilgi['satir_sayisi']}** satir incelendi:\n"
            f"- **Toplam Borc:** `{g_bilgi['borc']:,.2f} TL`\n"
            f"- **Toplam Alacak:** `{g_bilgi['alacak']:,.2f} TL`\n"
            f"- **Net Bakiye:** `{g_bilgi['net']:,.2f} TL`"
        )
        ozet_satirlari = [
            "Kapsam: Gider Hesaplari",
            f"Satir Sayisi: {g_bilgi['satir_sayisi']}",
            f"Toplam Borc: {g_bilgi['borc']:,.2f} TL",
            f"Toplam Alacak: {g_bilgi['alacak']:,.2f} TL",
            f"Net Bakiye: {g_bilgi['net']:,.2f} TL",
        ]
        if not tablo.empty:
            for _, r in tablo.head(10).iterrows():
                ozet_satirlari.append(f"- {r['Tam Aciklama']}: Borc {r['Borc']:,.2f} TL | Net {r['Net']:,.2f} TL")
    else:
        h_bilgi = hesap_analizi_hazirla(df, hesap_onekleri=hedefler if hedefler else None)
        if h_bilgi["satir_sayisi"] == 0:
            kod_metni = ", ".join(hedefler) if hedefler else "secili kriter"
            return f"Yuklenen defterde **{kod_metni}** ile eslesen hesap kaydi bulunamadi.", None

        if len(hedefler) == 1 and not h_bilgi["aciklama_tablosu"].empty:
            tablo = h_bilgi["aciklama_tablosu"]
        else:
            tablo = h_bilgi["hesap_tablosu"]

        baslik_kod = ", ".join(hedefler) if hedefler else "Tum Hesaplar"
        temel = (
            f"**{baslik_kod}** icin **{h_bilgi['satir_sayisi']}** satir incelendi:\n"
            f"- **Toplam Borc:** `{h_bilgi['borc']:,.2f} TL`\n"
            f"- **Toplam Alacak:** `{h_bilgi['alacak']:,.2f} TL`\n"
            f"- **Net Bakiye (Borc - Alacak):** `{h_bilgi['net']:,.2f} TL`"
        )
        ozet_satirlari = [
            f"Hesaplar: {baslik_kod}",
            f"Satir Sayisi: {h_bilgi['satir_sayisi']}",
            f"Toplam Borc: {h_bilgi['borc']:,.2f} TL",
            f"Toplam Alacak: {h_bilgi['alacak']:,.2f} TL",
            f"Net Bakiye: {h_bilgi['net']:,.2f} TL",
        ]
        if not h_bilgi["hesap_tablosu"].empty:
            for _, r in h_bilgi["hesap_tablosu"].head(10).iterrows():
                ozet_satirlari.append(
                    f"- {r['Hesap Kodu']} {r['Hesap Adi']}: Borc {r['Borc']:,.2f} TL | Alacak {r['Alacak']:,.2f} TL | Net {r['Net']:,.2f} TL ({r['Bakiye Yonu']})"
                )

    anahtar = api_anahtarini_coz(api_key_girdisi)
    yorum = _gemini_yorum_al(soru, "\n".join(ozet_satirlari), anahtar)
    if yorum:
        return f"{temel}\n\n**Asistan Yorumu:**\n{yorum}", tablo
    return temel, tablo
