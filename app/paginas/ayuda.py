"""Ayuda: el manual de uso (docs/manual.md) dentro de la app."""
from pathlib import Path

import streamlit as st

import bitacora

MANUAL = Path(__file__).resolve().parents[2] / "docs" / "manual.md"

st.title("Ayuda")
if MANUAL.exists():
    texto = MANUAL.read_text(encoding="utf-8")
    st.markdown(texto.split("\n", 1)[1] if texto.startswith("# ") else texto)
else:
    st.info("No se encontró el manual (docs/manual.md).")

st.divider()
st.caption(f"Bitácora de Mantenimiento Vehicular · versión {bitacora.__version__} · "
           f"Desarrollada por {bitacora.__autor__}")
