"""Render the same public pages through the Streamlit component protocol."""
import base64
import binascii
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlunsplit

import streamlit as st
import streamlit.components.v1 as components
from PIL import Image

import store
from web import history_message, prepare_photo, qr_image, qr_page, report_page, save_report, status_page


ROOT = Path(__file__).resolve().parent
SITE = components.declare_component("pine_site", path=str(ROOT / "site_component"))
TOKEN = re.compile(r"[A-Za-z0-9_-]{32,90}")
LAYOUT = """
<style>
  .stMainBlockContainer { max-width: none; padding: 2.4rem 0 0; }
  [data-testid="stAppViewContainer"] { background: #F8FAF7; }
</style>
"""


def data_url(mime, content):
    return f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"


def public_url():
    default = "http://localhost:8501"
    given = os.environ.get("PINE_PUBLIC_URL") or st.context.headers.get("Origin") or default
    try:
        parts = urlsplit(given)
        if parts.scheme in {"http", "https"} and parts.hostname and len(given) <= 500:
            return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", "", ""))
    except ValueError:
        pass
    return default


def page(path, token):
    if path == "status":
        report = store.lookup(token) if TOKEN.fullmatch(token) else None
        photos = store.report_photos(report["number"]) if report else []
        photo = data_url("image/jpeg", photos[0]) if photos else None
        return status_page(report, token, photo)
    if path == "qr":
        address = public_url()
        qr = qr_page(address, data_url("image/png", qr_image(address)))
        return qr.replace("</body>", '<p class="text-center p-4 text-light-primary"><a href="/">신고 화면으로 돌아가기</a></p></body>')
    return report_page().replace(
        '<a href="/qr">현장 신고 QR</a>', '<a href="/qr">현장 신고 QR</a>　<a href="/admin">담당자</a>', 1
    ).replace("<head>", "<head><script>window.pineStreamlit=true;</script>", 1)


def submit(payload):
    attachments = payload["photos"]
    if not isinstance(attachments, list) or len(attachments) > 3:
        raise ValueError
    photos = []
    for item in attachments:
        if not isinstance(item, str) or len(item) > ((10 * 1024 * 1024 + 2) // 3) * 4:
            raise ValueError
        photos.append(prepare_photo(base64.b64decode(item, validate=True)))
    fields = payload["fields"]
    allowed = ("token", "lat", "lon", "count", "symptom", "address", "memo", "notes", "phone")
    if not isinstance(fields, dict) or any(
        not isinstance(fields[name], list) or not fields[name] or len(fields[name]) > 5
        or any(not isinstance(value, str) for value in fields[name])
        for name in allowed if name in fields
    ):
        raise ValueError
    return {"location": save_report({name: fields[name] for name in allowed if name in fields}, photos)}


def execute(event):
    action, payload = event.get("action"), event.get("payload")
    try:
        if action == "history":
            return {"text": history_message(payload.get("lat"), payload.get("lon"))}
        if action == "submit":
            return submit(payload)
        if action == "navigate":
            if payload in ("/", "/qr", "/admin"):
                st.query_params.clear()
                if payload != "/":
                    st.query_params["view"] = payload[1:]
            elif isinstance(payload, str) and payload.startswith("/status?id="):
                token = parse_qs(urlsplit(payload).query).get("id", [""])[0]
                if TOKEN.fullmatch(token):
                    st.query_params.clear()
                    st.query_params["id"] = token
        if action in ("refresh", "navigate"):
            st.session_state["pine_revision"] = st.session_state.get("pine_revision", 0) + 1
        return {}
    except sqlite3.Error:
        return {"error": "신고를 저장하지 못했습니다. 다시 시도해 주세요."}
    except (AttributeError, KeyError, TypeError, ValueError, OSError, binascii.Error, Image.DecompressionBombError):
        return {"error": "선택한 증상, 위치 좌표와 첨부 사진을 확인해 주세요."}


def run(admin_page):
    st.set_page_config(page_title="소나무 지킴이", page_icon="🌲", layout="wide")
    token = st.query_params.get("id", "")
    view = "status" if token else st.query_params.get("view", "")
    if view == "admin":
        st.html(ROOT / "style.css")
        st.markdown("[현장 신고로 돌아가기](?)")
        admin_page()
        return
    st.html(LAYOUT)
    page_key = (view, token, st.session_state.get("pine_revision", 0))
    if st.session_state.get("pine_page_key") != page_key:
        st.session_state["pine_markup"] = page(view, token)
        st.session_state["pine_page_key"] = page_key
    response = st.session_state.get("pine_response")
    event = SITE(markup=st.session_state["pine_markup"], page_key=repr(page_key),
                 response=response, key="pine_public_site")
    if isinstance(event, dict) and event.get("id") and (response is None or event["id"] != response["id"]):
        st.session_state["pine_response"] = {"id": event["id"], "result": execute(event)}
        st.rerun()
