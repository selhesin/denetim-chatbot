import os
import re
import pandas as pd
import requests
import streamlit as st
from edefter_engine import gider_ozeti_hazirla


def api_anahtarini_coz(kullanici_girdisi: str = "") -> str:
    if kullanici_girdisi and kullanici_girdisi.strip():
        return kullanici_girdisi.strip()
    try:
        if "GOOGLE_API_KEY" in st.secrets:
            return str(st.secrets["GOOGLE_API_KEY"]).strip()
    except Exception:
        pass
    return os.getenv("GOOGLE_API_KEY", "").strip()


def _hesap_kodu_bul(soru: str) -> str:
    eslesme = re.search(r"\b([1-8]\d{2}(?:\.\d+)?)\b", soru)
    return eslesme.group(1) if eslesme else ""


def _gemini_yorum_al(soru: str, ozet_metni: str, api_key: str) -> str | None:
    if not api_key:
        return None
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={api_key}"
    )
    prompt = (
        "Turk vergi ve muhasebe denetimi odakli bir finansal asistansin. "
        "Asagidaki hesaplanan ozet tabloya bagli kal; veride olmayan rakam uretme. "
        "Sayilari ondalikli (1.234,56 TL) yaz ve kisa, net denetim/finans yorumu ekle.\n\n"
        f"VERI OZETI:\n{ozet_metni}\n\n"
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
    hesap_kodu = _hesap_kodu_bul(soru)
    bilgi = gider_ozeti_hazirla(df, hesap_filtresi=hesap_kodu)
    tablo = bilgi["aciklama_tablosu"]

    if df.empty:
        temel = (
            "Henuz veri yuklenmedi. Sol panelden `.xml`, `.zip`, `.xlsx` veya `.csv` "
            "yuklersen hesap ve aciklama tutarlarini hesaplayabilirim."
        )
    elif bilgi["satir_sayisi"] == 0:
        temel = f"Secili kriterde ({hesap_kodu or 'gider hesaplarinda'}) kayit bulunamadi."
    else:
        etiket = f"**{hesap_kodu}** hesabi" if hesap_kodu else "**Gider hesaplari**"
        temel = (
            f"{etiket} icin **{bilgi['satir_sayisi']}** satir incelendi:\n"
            f"- **Toplam Borc:** `{bilgi['borc']:,.2f} TL`\n"
            f"- **Toplam Alacak:** `{bilgi['alacak']:,.2f} TL`\n"
            f"- **Net Bakiye:** `{bilgi['net']:,.2f} TL`"
        )

    ozet_satirlari = [
        f"Hesap Filtresi: {hesap_kodu or 'Tum Giderler'}",
        f"Satir Sayisi: {bilgi['satir_sayisi']}",
        f"Toplam Borc: {bilgi['borc']:,.2f} TL",
        f"Toplam Alacak: {bilgi['alacak']:,.2f} TL",
        f"Net Bakiye: {bilgi['net']:,.2f} TL",
    ]
    if not tablo.empty:
        for _, r in tablo.head(10).iterrows():
            ozet_satirlari.append(
                f"- {r['Tam Aciklama']}: Borc {r['Borc']:,.2f} TL | Net {r['Net']:,.2f} TL"
            )

    anahtar = api_anahtarini_coz(api_key_girdisi)
    yorum = _gemini_yorum_al(soru, "\n".join(ozet_satirlari), anahtar)

    if yorum:
        return f"{temel}\n\n**Asistan Yorumu:**\n{yorum}", tablo
    return temel, tablo
