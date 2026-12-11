"""Streamlit Community Cloud entry point for the original site design."""
import hmac
import os

import streamlit as st

import cloud
import store
from web import STAGES, SYMPTOMS


def admin_page():
    st.title("담당자 신고 관리")
    password = os.environ.get("PINE_ADMIN_PASSWORD")
    if not password:
        try:
            password = st.secrets.get("PINE_ADMIN_PASSWORD")
        except FileNotFoundError:
            pass
    if not password:
        st.info("서버에서 담당자 비밀번호를 설정하면 신고 관리 화면을 사용할 수 있습니다.")
        return
    if not st.session_state.get("admin_authenticated"):
        with st.form("admin_login"):
            candidate = st.text_input("담당자 비밀번호", type="password")
            if st.form_submit_button("로그인"):
                if hmac.compare_digest(candidate.encode(), password.encode()):
                    st.session_state["admin_authenticated"] = True
                    st.rerun()
                st.error("비밀번호를 확인해 주세요.")
        return
    if st.button("로그아웃"):
        st.session_state.pop("admin_authenticated", None)
        st.rerun()
    reports = store.report_list()
    if not reports:
        st.info("등록된 신고가 없습니다.")
        return
    options = {report["number"]: report for report in reports}
    number = st.selectbox("접수번호", list(options))
    report = options[number]
    details = store.report_details(report)
    for label, value in (
        ("주소", details["address"]), ("상세 위치", details["memo"]), ("나무 수", details["count"]),
        ("현장 관찰 내용", details["notes"]), ("제보자 연락처", details["phone"]),
        ("발견 좌표", f'{details["lat"]:.6f}, {details["lon"]:.6f}'),
        ("증상", ", ".join(SYMPTOMS[item - 1] for item in details["symptoms"])),
    ):
        if value:
            st.text(f"{label} · {value}")
    for image in store.report_photos(number):
        st.image(image, width=240)
    with st.form(f"status_{number}"):
        stage = st.selectbox("처리 단계", range(1, 5), index=report["stage"] - 1, format_func=lambda i: STAGES[i - 1])
        department = st.text_input("담당 부서", report["department"], max_chars=100)
        assignee = st.text_input("담당자", report["assignee"], max_chars=100)
        dispatch = st.text_input("출동 정보", report["dispatch"], max_chars=120)
        result = st.text_area("시민 공개 처리 결과", report["result"], max_chars=1000)
        if st.form_submit_button("처리 상태 저장", type="primary"):
            store.update(number, stage, department, assignee, dispatch, result,
                         os.environ.get("PINE_ADMIN_NAME", "관리 계정"))
            st.success("처리 상태를 저장했습니다.")


cloud.run(admin_page)
