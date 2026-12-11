# 소나무 지킴이

소나무재선충병 의심목을 신고하고 접수 결과를 조회하는 Streamlit 웹앱이다.

## 일반 브라우저에서 실행

`ui_Design/`의 원본 화면으로 신고 사이트를 열려면 프로젝트 루트에서 실행한다.

```powershell
uv sync --locked
uv run python app/web.py
```

브라우저에서 `http://127.0.0.1:8502`를 연다. 신고 작성, 처리 현황, QR 카드가 제공된다.

## Streamlit에서 실행

프로젝트 루트에서 아래 명령을 실행한 뒤 브라우저에서 `http://localhost:8501`을 연다. 신고, 처리 현황, QR은 일반 브라우저용 사이트와 같은 `ui_Design/` HTML을 사용한다. 담당자 관리는 Streamlit 안에서 제공한다.

```powershell
uv sync --locked
uv run streamlit run app/main.py
```

## Streamlit Community Cloud

- GitHub 저장소에 `uv.lock`과 `pyproject.toml`을 포함하고, 배포 설정의 **Main file path**를 `app/main.py`로 지정한다. Community Cloud는 루트에 `uv.lock`과 `requirements.txt`가 모두 있으면 `uv.lock`을 우선 사용한다.
- 소스 업로드 시 `app/` 전체와 `ui_Design/` 전체, `.streamlit/config.toml`을 함께 포함한다. `app/site_component/index.html`은 Streamlit과 원본 신고 화면을 연결한다. 별도 로컬 웹 서버를 실행할 필요는 없다.
- **Advanced settings**에서 Python 3.12를 선택한다.
- 담당자 화면을 쓰려면 **Secrets**에 `PINE_ADMIN_PASSWORD`를 설정한다. 로컬에서는 같은 이름의 환경 변수를 사용할 수 있다.
- 산림청 원본 ZIP과 같은 내용의 CSV는 각각 GitHub 파일 크기 제한을 초과하므로 로컬에 보관한다. 이미 커밋된 파일은 GitHub에 올리기 전에 추적 상태를 확인한다. 피해 이력 DB 없이 앱을 시작할 수 있다.

신고와 사진은 기본적으로 `.runtime/reports.sqlite3`에 저장한다. 저장 경로는 `PINE_DB_PATH`로 지정할 수 있다. Community Cloud의 로컬 디스크는 재배포 후 신고 기록의 영구 보존을 보장하지 않는다.

접수 화면의 주소로 같은 신고를 다시 조회할 수 있다. 현장 QR 인쇄 전에는 QR 화면에서 배포 주소를 확인한다. 기본 주소는 `PINE_PUBLIC_URL` 환경 변수로 지정할 수 있다. 신고 위치는 위치 권한을 허용해 가져오거나 위도와 경도를 직접 입력한다.

## 산림청 피해 이력 연결

원본 좌표계와 축 순서가 확인되면 적재 도구에 실제 좌표계 코드와 독립적으로 확인한 기준점의 원본 X·Y 및 GPS 위경도를 지정한다. X·Y를 뒤집어야 하는 자료에는 `--swap-xy`를 사용한다. 전체 옵션은 아래 명령으로 확인할 수 있다.

```powershell
uv run python app/import_history.py --help
```

기본 출력은 `.runtime/history.sqlite3`이며 `PINE_HISTORY_DB`로 다른 적재 파일을 지정할 수 있다. 원본 ZIP은 읽기 전용으로 처리한다. 이력 DB 연결 전에도 QR, 신고 접수, 현황 조회, 담당자 처리를 사용할 수 있다.
