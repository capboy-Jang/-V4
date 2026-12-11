"""Local web entry point using the original ui_Design HTML."""
import argparse
import io
import re
import secrets
import sqlite3
from email import policy
from email.parser import BytesParser
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import qrcode
from PIL import Image, ImageOps

import store
from history import nearby


ROOT = Path(__file__).resolve().parent
DESIGNS = ROOT.parent / "ui_Design"
STAGES = ("신고 접수 완료", "담당 직원 배정 및 출동", "현장 확인 및 정밀 진단", "방제 조치 완료 및 알림")
SYMPTOMS = ("솔잎이 붉게 변해 처짐", "아래 잎부터 급격히 고사", "마른 잎이 가지에 붙어있음",
            "껍질에 송진이 나오지 않음", "줄기에 둥근 벌레 구멍")


def template(folder):
    return (DESIGNS / folder / "code.html").read_text(encoding="utf-8")


def field_text(html, element_id, value):
    pattern = r'(\bid="' + re.escape(element_id) + r'"[^>]*>)[^<]*'
    return re.sub(pattern, lambda match: match[1] + escape(str(value)), html, count=1)


def history_message(latitude, longitude):
    try:
        lat, lon = float(latitude), float(longitude)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError
        state, period, rows = nearby(lat, lon)
    except (TypeError, ValueError, sqlite3.Error):
        return "이력을 조회하지 못했습니다\n신고를 계속할 수 있습니다."
    if state == "unavailable":
        return "감염목 이력 데이터 미제공\n신고를 계속할 수 있습니다."
    if not rows:
        return "반경 2km 내 등록 이력 없음\n신고를 계속할 수 있습니다."
    years = " ~ ".join(value for value in period if value)
    detail = f'가장 가까운 기록까지 {round(rows[0]["meters"])}m'
    return f"반경 2km 내 {len(rows)}건 발생 이력\n{detail}" + (f" · {years}" if years else "")


def prepare_photo(raw):
    if len(raw) > 10 * 1024 * 1024:
        raise ValueError("사진 크기 초과")
    with Image.open(io.BytesIO(raw)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        image.thumbnail((1800, 1800))
        output = io.BytesIO()
        image.save(output, "JPEG", quality=86)
    return output.getvalue()


def save_report(fields, photos):
    def value(name):
        return fields.get(name, [""])[0][:1000]

    token = value("token")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,90}", token):
        raise ValueError("접수 식별값 오류")
    details = {name: value(name) for name in ("count", "address", "memo", "notes", "phone")}
    details.update(lat=float(value("lat")), lon=float(value("lon")),
                   symptoms=sorted(set(map(int, fields.get("symptom", [])))))
    store.submit(token, details, photos)
    return f"/status?id={quote(token)}"


def qr_image(origin):
    buffer = io.BytesIO()
    qrcode.make(origin).save(buffer, format="PNG")
    return buffer.getvalue()


def qr_page(origin, image_url="/qr.png"):
    image = f'<img src="{escape(image_url, quote=True)}" width="196" height="196" alt="현장 신고 QR">'
    markup = re.sub(r'<svg[^>]*role="img"[^>]*>.*?</svg>', lambda match: image, template("qr"), count=1, flags=re.S)
    return markup.replace("https://pine-guardian.kr", escape(origin))


def report_page(message=""):
    markup, prototype = template("2").rsplit("<script>", 1)
    checklist = prototype.split("const gpsMapContainer", 1)[0]
    tree_controls = prototype.split("const treeCountBtns", 1)[1].split("document.querySelectorAll('[data-remove-photo]')", 1)[0]
    markup = markup.split("<!-- Submission Confirmation Dialog -->", 1)[0]
    markup = markup.replace(' checked class=', ' class=')
    markup = markup.replace("<main ", '<form id="report" action="/" method="post" enctype="multipart/form-data"><main ', 1)
    markup = markup.replace("</main>", "</main></form>", 1)
    markup = markup.replace('id="submit-report-btn"', 'id="submit-report-btn" form="report"')
    markup = re.sub(r'(<button id="submit-report-btn"[^>]*?\s)type="button"', r'\1type="submit"', markup, count=1)
    for element, name in {"photo-input": "photos", "location-memo": "memo", "field-notes": "notes",
                          "reporter-phone": "phone"}.items():
        markup = markup.replace(f'id="{element}"', f'id="{element}" name="{name}"')
    location_fields = """
    <div class="grid grid-cols-2 gap-2">
      <label>위도<input name="lat" placeholder="예: 37.6584" type="number" required min="-90" max="90" step="any" class="block w-full rounded"></label>
      <label>경도<input name="lon" placeholder="예: 126.9779" type="number" required min="-180" max="180" step="any" class="block w-full rounded"></label>
    </div>
    """
    markup = markup.replace('<!-- COMPONENT: input-field-text -->', location_fields + '<!-- COMPONENT: input-field-text -->', 1)
    hidden = f'<input type="hidden" name="token" value="{secrets.token_urlsafe(32)}"><input type="hidden" name="count" value="1그루">'
    navigation = '<p class="text-label-sm text-light-primary"><a href="/qr">현장 신고 QR</a></p>'
    feedback = f'<p role="alert">{escape(message)}</p>' if message else ""
    markup = markup.replace("</footer>", '<p id="report-feedback" role="status" class="max-w-md mx-auto px-page-margin text-label-sm text-light-secondary"></p></footer>', 1)
    markup = markup.replace('<!-- Intro & Live Risk Meter -->', hidden + navigation + feedback, 1)
    markup = field_text(markup, "gps-address", "발견 위치를 지정해 주세요.")
    markup = field_text(markup, "gps-subaddress", "현재 위치를 가져오거나 위도와 경도를 입력하세요.")
    markup = field_text(markup, "gps-coords", "좌표 미지정")
    markup = field_text(markup, "photo-count-badge", "0 / 3장")
    markup = field_text(markup, "verdict-eyebrow", "산림청 · 반경 2km")
    markup = field_text(markup, "verdict-heading", "주변 감염목 이력")
    markup = field_text(markup, "verdict-desc", "발견 위치를 지정하면 주변 피해 이력을 확인합니다.")
    markup = markup.replace('GPS 자동 입력됨', '발견 위치 확인').replace('반경 2km · ±5m', '반경 2km')
    markup = markup.replace('id="outbreak-pins"', 'id="outbreak-pins" style="display:none"')
    markup = markup.replace('id="map-pin-wrapper"', 'id="map-pin-wrapper" hidden', 1)
    markup = markup.replace('북한산국립공원 백운대 탐방로 및 주변 산림청 피해 발생지 지형도', '신고 위치 지도 예시')
    markup = re.sub(r'<!-- KFS CSV Loader & Test Location Switcher -->.*?(?=<div class="grid grid-cols-2 gap-2">)', '', markup, count=1, flags=re.S)
    markup = markup.replace('data-photo-slot="1"', 'data-photo-slot="1" hidden')
    browser = (ROOT / "web_controls.html").read_text(encoding="utf-8")
    return markup + "</div><script>" + checklist + "const treeCountBtns" + tree_controls + "updateChecklistUI();\n})();</script>" + browser + "</body></html>"


def status_page(row, token, photo_url=None):
    markup = template("1").rsplit("<script>", 1)[0]
    markup = markup.replace("../pine-wilt-report/PineWiltReport.html", "/")
    markup = re.sub(r'(<button id="simulate-status-btn"[^>]*?\s)type="button"', r'\1type="button" onclick="location.reload()"', markup, count=1)
    if row is None:
        return re.sub(r"<main\b.*?</main>", '<main class="p-6">접수 링크를 확인해 주세요.</main>', markup, flags=re.S).replace("PN-2026-0842", "") + "</body></html>"
    details = store.report_details(row)
    stage = row["stage"]
    count = len(store.report_photos(row["number"]))
    replacements = {
        "PN-2026-0842": row["number"], "2026.12.03 18:24": row["created"][:16].replace("T", " "),
        "북한산국립공원 산림보호과": row["department"] or "관할 부서 배정 대기",
        "서울특별시 강북구 우이동 산 4-1 인근": details["address"] or "신고 위치",
        "37.6584° N, 126.9779° E": f'{details["lat"]:.6f}°, {details["lon"]:.6f}°',
        "피해 의심 나무: 1그루 · 현장 사진 1장": f'피해 의심 나무: {details["count"]} · 현장 사진 {count}장',
        "선택한 의심 증상 (2 / 5개)": f'선택한 의심 증상 ({len(details["symptoms"])} / 5개)',
        "18:24 완료": row["created"][11:16] + " 완료",
        "5대 증상 체크(2개), GPS 좌표 및 현장 사진 1장이 안전하게 등록되었습니다.": "신고 위치와 선택한 증상이 등록되었습니다.",
    }
    markup = re.sub("|".join(map(re.escape, replacements)), lambda match: escape(replacements[match[0]]), markup)
    updates = {
        "dispatch-badge-text": STAGES[stage - 1],
        "dispatch-desc": row["result"] or "접수된 신고의 처리 상황을 확인할 수 있습니다.",
        "ranger-eta": " · ".join(filter(None, (row["assignee"], row["dispatch"]))) or "담당자 배정 대기",
        "step-progress-text": f"{stage} / 4단계",
        "step2-desc": "담당자 배정과 출동 정보를 확인할 수 있습니다." if stage >= 2 else "담당자 배정을 기다리고 있습니다.",
    }
    for index in range(2, 5):
        updates[f"step{index}-status"] = "완료" if stage == 4 or index < stage else "진행 중" if stage == index else "대기"
    for element, value in updates.items():
        markup = field_text(markup, element, value)
    items = "".join(f'<li class="flex items-center gap-gutter-sm"><span class="material-symbols-outlined text-light-primary" aria-hidden="true">check_box</span>{index}. {escape(SYMPTOMS[index - 1])}</li>' for index in details["symptoms"])
    markup = re.sub(r'(<ul class="flex flex-col gap-gutter-xs">).*?(</ul>)', lambda match: match[1] + items + match[2], markup, count=1, flags=re.S)
    source = escape(photo_url or f"/photo?id={quote(token)}", quote=True)
    markup = re.sub(r'<img [^>]*alt="접수된 현장 피해목 사진"[^>]*>',
                    f'<img src="{source}" alt="접수된 현장 피해목 사진" class="h-20 w-20 rounded object-cover">' if count else "",
                    markup, count=1)
    return markup + "</body></html>"


class Site(BaseHTTPRequestHandler):
    def reply(self, body, mime="text/html; charset=utf-8", status=200, location=None):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        if location is not None:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        params = {name: values[0] for name, values in parse_qs(url.query).items()}
        if url.path == "/":
            self.reply(report_page())
        elif url.path == "/status":
            token = params.get("id", "")
            self.reply(status_page(store.lookup(token), token))
        elif url.path == "/photo":
            row = store.lookup(params.get("id", ""))
            photos = store.report_photos(row["number"]) if row else []
            self.reply(photos[0], "image/jpeg") if photos else self.reply("사진 없음", status=404)
        elif url.path == "/history":
            self.reply(history_message(params.get("lat"), params.get("lon")), "text/plain; charset=utf-8")
        elif url.path in {"/qr", "/qr.png"}:
            host = self.headers.get("Host", "127.0.0.1:8502")
            origin = f"http://{host}/" if re.fullmatch(r"[a-zA-Z0-9.:-]+", host) else "http://127.0.0.1:8502/"
            if url.path == "/qr":
                self.reply(qr_page(origin))
            else:
                self.reply(qr_image(origin), "image/png")
        else:
            self.reply("페이지를 찾을 수 없습니다.", status=404)

    def do_POST(self):
        if self.path != "/":
            self.reply("페이지를 찾을 수 없습니다.", status=404)
            return
        wants_text = "text/plain" in self.headers.get("Accept", "")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 31 * 1024 * 1024:
                raise ValueError
            mime = self.headers.get("Content-Type", "")
            if not mime.startswith("multipart/form-data;"):
                raise ValueError
            form = BytesParser(policy=policy.default).parsebytes(
                f"Content-Type: {mime}\r\n\r\n".encode("ascii") + self.rfile.read(size)
            )
            fields = {}
            photos = []
            for part in form.iter_parts():
                name = part.get_param("name", header="content-disposition")
                raw = part.get_payload(decode=True)
                if name == "photos" and raw:
                    if len(photos) == 3:
                        raise ValueError
                    photos.append(prepare_photo(raw))
                elif name != "photos" and name:
                    fields.setdefault(name, []).append(raw.decode("utf-8")[:1000])
            target = save_report(fields, photos)
        except (ValueError, OSError, Image.DecompressionBombError):
            message = "선택한 증상, 위치 좌표와 첨부 사진을 확인해 주세요."
            if wants_text:
                self.reply(message, "text/plain; charset=utf-8", 400)
            else:
                self.reply(report_page(message), status=400)
            return
        except sqlite3.Error:
            message = "신고를 저장하지 못했습니다. 다시 시도해 주세요."
            if wants_text:
                self.reply(message, "text/plain; charset=utf-8", 503)
            else:
                self.reply(report_page(message), status=503)
            return
        if wants_text:
            self.reply("", "text/plain; charset=utf-8", 201, location=target)
            return
        self.send_response(303)
        self.send_header("Location", target)
        self.end_headers()

    def log_request(self, code="-", size="-"):
        return


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8502)
    options = parser.parse_args()
    with ThreadingHTTPServer((options.host, options.port), Site) as server:
        print(f"소나무 지킴이: http://{options.host}:{options.port}", flush=True)
        server.serve_forever()
