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
            "content": "Merhaba. E-Defter (`.xml`/`.zip`) veya Excel/CSV dosyani yukleyip '770 borc toplami nedir?' ya da 'En yuksek gider aciklamalari hangileri?' gibi sorular sorabilirsin.",
            "tablo": None,
        }
    ]

with st.sidebar:
    st.header("Veri ve Model Ayarlari")
    yuklenen_dosyalar = st.file_uploader(
        "E-Defter veya Tablo Yukle",
        type=["xml", "zip", "xlsx", "csv"],
        accept_multiple_files=True,
    )
    api_key = st.text_input("Gemini API Key (Opsiyonel)", type="password")
    if st.button("Sohbeti Temizle"):
        st.session_state.mesajlar = st.session_state.mesajlar[:1]
        st.rerun()

df_veri = dosyalari_yukle(yuklenen_dosyalar) if yuklenen_dosyalar else pd.DataFrame()

for m in st.session_state.mesajlar:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if isinstance(m.get("tablo"), pd.DataFrame) and not m["tablo"].empty:
            st.dataframe(
                m["tablo"],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Borc": st.column_config.NumberColumn("Borc (TL)", format="%.2f"),
                    "Alacak": st.column_config.NumberColumn("Alacak (TL)", format="%.2f"),
                    "Net": st.column_config.NumberColumn("Net (TL)", format="%.2f"),
                },
            )

kullanici_mesaji = st.chat_input("Sorunu yaz (orn: 770 gider ozeti nedir?)")
if kullanici_mesaji:
    st.session_state.mesajlar.append({"role": "user", "content": kullanici_mesaji, "tablo": None})
    with st.chat_message("user"):
        st.markdown(kullanici_mesaji)

    yanit_metni, ozet_tablo = sohbet_yaniti_uret(kullanici_mesaji, df_veri, api_key=api_key)
    st.session_state.mesajlar.append({"role": "assistant", "content": yanit_metni, "tablo": ozet_tablo})
    with st.chat_message("assistant"):
        st.markdown(yanit_metni)
        if isinstance(ozet_tablo, pd.DataFrame) and not ozet_tablo.empty:
            st.dataframe(
                ozet_tablo,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Borc": st.column_config.NumberColumn("Borc (TL)", format="%.2f"),
                    "Alacak": st.column_config.NumberColumn("Alacak (TL)", format="%.2f"),
                    "Net": st.column_config.NumberColumn("Net (TL)", format="%.2f"),
                },
            )
