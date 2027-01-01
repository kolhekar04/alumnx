"""Search locally extracted rows without sending the original to a model."""

import hashlib
import json
from pathlib import Path


ARCHIVE = Path(__file__).resolve().parent / ".alumnx" / "overview_local.json"


def original_pages(data):
    archive = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    if hashlib.sha256(data).hexdigest() != archive["sha256"]:
        return None
    return archive["pages"]


def search_rows(pages, phrase="", page_number=None):
    needle = " ".join(phrase.casefold().split())
    for number, blocks in enumerate(pages, 1):
        if page_number is not None and number != page_number:
            continue
        lines = []
        for block in blocks:
            if "cells" in block:
                lines.append(" | ".join(block["cells"]))
            elif not lines or block["size"] >= 12 or lines[-1].endswith((".", "!", "?", "”")):
                lines.append(block["text"])
            else:
                lines[-1] += " " + block["text"]
        for line in lines:
            if needle in line.casefold():
                yield number, line


def render_source_search():
    import streamlit as st

    if not ARCHIVE.is_file():
        return
    with st.expander("Search the original PDF"):
        st.caption("Review exact rows, contact details and named stories locally. Only the original overview unlocks this view. Your search stays out of chat and Gemini.")
        document = st.file_uploader("Choose the original overview PDF", type=["pdf"], key=f"overview_lookup_{st.session_state.upload_id}")
        if document is None:
            return
        pages = original_pages(document.getbuffer())
        if pages is None:
            st.warning("Choose the same edition of the Alumnx overview used for this index.")
            return
        selected = st.selectbox("PDF page", [None, *range(1, len(pages) + 1)], format_func=lambda number: f"Page {number}" if number else "All pages")
        phrase = st.text_input("Find an exact phrase", placeholder="Interview calls")
        if not phrase.strip() and selected is None:
            return
        results = list(search_rows(pages, phrase, selected))
        if not results:
            st.caption("No exact text match. Try a shorter phrase or choose a page.")
            return
        with st.container(height=320):
            for number, line in results:
                st.caption(f"Page {number}")
                st.text(line)
