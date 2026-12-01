"""Entrada da interface exploratória; execute com iniciar_interface.py."""
from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))

from telemetria_lmu.dashboard.components import header, overview, segment_detail, sidebar, selected_sessions
from telemetria_lmu.dashboard.theme import apply_theme


def main():
    st.set_page_config(page_title='LMU | Análise de telemetria', page_icon='🏁', layout='wide')
    apply_theme()
    sidebar()
    header()
    selected_sessions()
    panorama, detalhe = st.tabs(['Panorama da sessão', 'Comparar trecho'])
    with panorama:
        overview()
    with detalhe:
        segment_detail()


if __name__ == '__main__':
    main()
