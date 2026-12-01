"""Entrada da interface exploratória; execute com iniciar_interface.py."""
from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from executar_pipeline import processar_upload

from telemetria_lmu.dashboard.components import header, overview, segment_detail, sidebar, selected_sessions
from telemetria_lmu.dashboard.theme import apply_theme


def process_pending_upload():
    upload = st.session_state.pop('pending_upload', None)
    if upload is None:
        return
    with st.status('Processando a sessão…', expanded=True) as status:
        def progress(message):
            status.update(label=message)
            st.write(message)
        try:
            st.session_state['active_session'] = processar_upload(upload, progresso=progress)
        except Exception as exc:
            st.session_state['active_session'] = None
            st.session_state['pipeline_error'] = str(exc)
            st.session_state['pipeline_details'] = getattr(exc, 'details', '')
            status.update(label='Não foi possível concluir a análise', state='error', expanded=False)
        else:
            status.update(label='Sessão processada', state='complete', expanded=False)


def main():
    st.set_page_config(page_title='LMU | Análise de telemetria', page_icon='🏁', layout='wide')
    apply_theme()
    process_pending_upload()
    session = st.session_state.get('active_session')
    target, segment, visible = sidebar(session)
    header(session, target)
    selected_sessions()
    if st.session_state.get('pipeline_error'):
        st.error(st.session_state['pipeline_error'])
        if st.session_state.get('pipeline_details'):
            with st.expander('Detalhes do processamento'):
                st.code(st.session_state['pipeline_details'], language='text')
    panorama, detalhe = st.tabs(['Panorama da sessão', 'Comparar trecho'])
    with panorama:
        overview(session, target, visible)
    with detalhe:
        segment_detail(session, target, segment)


if __name__ == '__main__':
    main()
