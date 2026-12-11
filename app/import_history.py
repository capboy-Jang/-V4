import argparse
import csv
import io
import sqlite3
from collections import Counter
from datetime import date
from pathlib import Path
from zipfile import ZipFile

from pyproj import Transformer

from history import distance


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source-crs", required=True)
    parser.add_argument("--reference", nargs=4, type=float, required=True,
                        metavar=("X", "Y", "LAT", "LON"))
    parser.add_argument("--encoding", default="cp949")
    parser.add_argument("--swap-xy", action="store_true")
    parser.add_argument("--output", type=Path, default=Path(".runtime/history.sqlite3"))
    args = parser.parse_args()
    transformer = Transformer.from_crs(args.source_crs, "EPSG:4326", always_xy=True)

    def convert(x, y):
        lon, lat = transformer.transform(y, x, errcheck=True) if args.swap_xy else transformer.transform(x, y, errcheck=True)
        return lat, lon

    x, y, check_lat, check_lon = args.reference
    if distance(*convert(x, y), check_lat, check_lon) > 25:
        parser.error("좌표 변환 결과가 기준 지점에서 25m를 초과합니다.")
    if args.output.exists():
        parser.error("새 적재 파일 경로를 지정해 주세요.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    skipped = Counter()
    imported = 0
    with ZipFile(args.archive) as archive, sqlite3.connect(args.output) as db:
        db.execute("BEGIN")
        db.execute("CREATE TABLE history(lat REAL, lon REAL, survey TEXT, treatment TEXT)")
        files = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if not files:
            parser.error("압축 파일에서 CSV를 찾을 수 없습니다.")
        for name in sorted(files):
            with io.TextIOWrapper(archive.open(name), encoding=args.encoding) as source:
                reader = csv.DictReader(source)
                required = {"지역X좌표", "지역Y좌표", "조사일자", "감염목구분", "방제완료여부"}
                if not required.issubset(reader.fieldnames or ()):
                    raise ValueError(f"필수 열 누락: {name}")
                batch = []
                for row in reader:
                    if (row["감염목구분"] or "").strip() != "감염목":
                        skipped["감염목 아님"] += 1
                        continue
                    try:
                        lat, lon = convert(float(row["지역X좌표"]), float(row["지역Y좌표"]))
                        if not (32 <= lat <= 43 and 123 <= lon <= 133):
                            raise ValueError("좌표 범위 오류")
                    except (TypeError, ValueError, RuntimeError):
                        skipped["좌표 오류"] += 1
                        continue
                    try:
                        survey = date.fromisoformat((row["조사일자"] or "").strip()).isoformat()
                    except ValueError:
                        survey = None
                        skipped["조사일자 확인 불가"] += 1
                    treatment = (row["방제완료여부"] or "").strip()
                    batch.append((lat, lon, survey, treatment if treatment in {"완료", "미완료"} else "확인 불가"))
                    if len(batch) >= 10_000:
                        db.executemany("INSERT INTO history VALUES(?,?,?,?)", batch)
                        imported += len(batch)
                        batch.clear()
                db.executemany("INSERT INTO history VALUES(?,?,?,?)", batch)
                imported += len(batch)
        db.execute("CREATE INDEX history_location ON history(lat, lon)")
        db.execute("CREATE INDEX history_survey ON history(survey)")
    print(f"저장: {imported:,}건 | {dict(skipped)}")


if __name__ == "__main__":
    main()
