import pandas as pd
import streamlit as st
from chatbot_engine import sohbet_yaniti_uret
from edefter_engine import dosyalari_yukle

st.set_page_config(page_title="Denetim & Finans Chatbotu", layout="wide")
st.title("Denetim ve Finans Chatbotu")

if "mesajlar" not in st.session_state:
    st.session_state.mesajlar = [
        {
            "role": "assistant",
            "content": "Merhaba. E-Defter (`.xml`/`.zip`) veya Excel/CSV dosyani yukleyip '120 bakiyesi nedir?', '191 ve 391 KDV durumu nasil?' veya '770 aciklama kirilimi nedir?' gibi sorular sorabilirsin.",
            "tablo": None,
        }
    ]

with st.sidebar:
    st.header("Veri ve API Ayarlari")
    yuklenen_dosyalar = st.file_uploader(
        "E-Defter veya Tablo Yukle",
        type=["xml", "zip", "xlsx", "csv"],
        accept_multiple_files=True,
    )
    api_key_girdisi = st.text_input(
        "Gemini API Key (Secrets yoksa buradan gir)",
        type="password",
    )
    if st.button("Sohbeti Temizle"):
        st.session_state.mesajlar = st.session_state.mesajlar[:1]
        st.rerun()


def _tablo_goster(df_tablo: pd.DataFrame):
    if not isinstance(df_tablo, pd.DataFrame) or df_tablo.empty:
        return
    col_cfg = {}
    for c in df_tablo.columns:
        if c in ("Borc", "Alacak", "Net"):
            col_cfg[c] = st.column_config.NumberColumn(f"{c} (TL)", format="%.2f")
    st.dataframe(df_tablo, use_container_width=True, hide_index=True, column_config=col_cfg)


df_veri = dosyalari_yukle(yuklenen_dosyalar) if yuklenen_dosyalar else pd.DataFrame()

for m in st.session_state.mesajlar:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        _tablo_goster(m.get("tablo"))

soru = st.chat_input("Sorunu yaz (orn: 120 bakiyesi nedir?, 320 hareketleri, 770 aciklamalari)")
if soru:
    st.session_state.mesajlar.append({"role": "user", "content": soru, "tablo": None})
    with st.chat_message("user"):
        st.markdown(soru)

    yanit, tablo = sohbet_yaniti_uret(soru, df_veri, api_key_girdisi=api_key_girdisi)
    st.session_state.mesajlar.append({"role": "assistant", "content": yanit, "tablo": tablo})
    with st.chat_message("assistant"):
        st.markdown(yanit)
        _tablo_goster(tablo)
