import re
import pandas as pd
import requests
from edefter_engine import gider_ozeti_hazirla


def _hesap_kodu_bul(soru: str) -> str:
    eslesme = re.search(r"\b([1-8]\d{2}(?:\.\d+)?)\b", soru)
    return eslesme.group(1) if eslesme else ""


def _gemini_yanit_al(soru: str, ozet_metni: str, api_key: str) -> str | None:
    if not api_key.strip():
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key.strip()}"
    prompt = (
        "Sen Turk vergi ve muhasebe denetimi konusunda uzman bir finansal asistansin. "
        "Verilen e-Defter / muhasebe ozetine sadik kalarak net, kisa ve ondalikli (1.234,56 TL) yanit ver. "
        "Veride olmayan rakam uydurma.\n\n"
        f"VERI OZETI:\n{ozet_metni}\n\n"
        f"KULLANICI SORUSU:\n{soru}"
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


def sohbet_yaniti_uret(soru: str, df: pd.DataFrame, api_key: str = "") -> tuple[str, pd.DataFrame | None]:
    hesap_kodu = _hesap_kodu_bul(soru)
    gider_bilgi = gider_ozeti_hazirla(df, hesap_filtresi=hesap_kodu)
    tablo = gider_bilgi["aciklama_tablosu"]

    ozet_satirlari = [
        f"Filtre Hesap: {hesap_kodu or 'Tum Giderler'}",
        f"Satir Sayisi: {gider_bilgi['satir_sayisi']}",
        f"Toplam Borc: {gider_bilgi['borc']:,.2f} TL",
        f"Toplam Alacak: {gider_bilgi['alacak']:,.2f} TL",
        f"Net Bakiye: {gider_bilgi['net']:,.2f} TL",
    ]
    if not tablo.empty:
        for _, r in tablo.head(10).iterrows():
            ozet_satirlari.append(f"- {r['Tam Aciklama']}: Borc {r['Borc']:,.2f} TL | Net {r['Net']:,.2f} TL")

    ozet_metni = "\n".join(ozet_satirlari)
    llm_metin = _gemini_yanit_al(soru, ozet_metni, api_key)

    if df.empty:
        kural_yanit = (
            "Henuz e-Defter (`.xml`/`.zip`) veya tablo yuklenmedi. "
            "Sol panelden dosya yuklersen hesap ve aciklama bazli tutarlari dogrudan hesaplayabilirim."
        )
        return (llm_metin or kural_yanit), None

    if gider_bilgi["satir_sayisi"] == 0:
        kural_yanit = f"Secili kriterde ({hesap_kodu or 'gider hesaplarinda'}) kayit bulunamadi."
        return (llm_metin or kural_yanit), None

    etiket = f"**{hesap_kodu}** hesabi" if hesap_kodu else "**Gider hesaplari**"
    kural_yanit = (
        f"{etiket} icin **{gider_bilgi['satir_sayisi']}** satir incelendi:\n"
        f"- **Toplam Borc:** `{gider_bilgi['borc']:,.2f} TL`\n"
        f"- **Toplam Alacak:** `{gider_bilgi['alacak']:,.2f} TL`\n"
        f"- **Net Bakiye:** `{gider_bilgi['net']:,.2f} TL`"
    )
    return (llm_metin or kural_yanit), tablo
