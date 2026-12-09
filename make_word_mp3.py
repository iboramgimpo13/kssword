#!/usr/bin/env python3
"""
단어장 엑셀 -> Kokoro TTS(af_sarah) mp3 자동 생성

생성 파일 (행 순서대로 0001부터 번호):
    0001 coral_word.mp3     : 단어명만, 1.0배속
    0001 coral_defex.mp3    : 정의문 + 예문, 0.8배속

사용법:
    python make_word_mp3.py                       # 같은 폴더의 엑셀 파일 사용, ./mp3 폴더에 저장
    python make_word_mp3.py -i 단어장.xlsx -o mp3
    python make_word_mp3.py --start 1             # 번호 시작값 (예: 다음 파일은 --start 301)
    python make_word_mp3.py --dry-run             # 음성 생성 없이 파일명만 확인
    python make_word_mp3.py --limit 3             # 앞 3개만 테스트

사전 준비:
    pip install kokoro soundfile numpy openpyxl
    espeak-ng 설치 필요 (Windows: espeak-ng 설치 프로그램 / mac: brew install espeak-ng /
                         Ubuntu: sudo apt install espeak-ng)
    mp3 저장: soundfile(libsndfile 1.1+)이 mp3를 지원하면 그대로 저장,
              아니면 ffmpeg가 설치되어 있을 때 ffmpeg로 변환합니다.
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import openpyxl

SAMPLE_RATE = 24000          # Kokoro 출력 샘플레이트
VOICE = "af_sarah"           # Kokoro의 Sarah (American English, female)
WORD_SPEED = 1.0             # 단어 읽기 배속
DEFEX_SPEED = 0.8            # 정의문+예문 읽기 배속
DEFAULT_XLSX = "Kyungsunsik_word_01-10.xlsx"


# ---------------------------------------------------------------- espeak-ng 경로 설정 (윈도우 대응)
def setup_espeak():
    """espeak-ng 데이터 폴더를 못 찾는 오류(phontab not found) 방지.
    1순위: 직접 설치한 eSpeak NG (C:\\Program Files\\eSpeak NG)
    2순위: pip의 espeakng_loader가 가진 데이터 폴더"""
    import os
    for d in (r"C:\Program Files\eSpeak NG", r"C:\Program Files (x86)\eSpeak NG"):
        dll = os.path.join(d, "libespeak-ng.dll")
        if os.path.exists(dll):
            os.environ["PHONEMIZER_ESPEAK_LIBRARY"] = dll
            os.environ["PHONEMIZER_ESPEAK_PATH"] = d
            os.environ["ESPEAK_DATA_PATH"] = os.path.join(d, "espeak-ng-data")
            print(f"espeak-ng 사용: {d}")
            return
    try:
        import espeakng_loader
        data = espeakng_loader.get_data_path()
        try:
            data.encode("ascii")
        except UnicodeEncodeError:
            # 경로에 한글 등이 있으면 espeak-ng가 파일을 못 읽음(Illegal byte sequence)
            # -> 영문 경로(C:\Users\Public)로 복사해서 사용
            dst = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "espeak-ng-data")
            if not os.path.exists(os.path.join(dst, "phontab")):
                shutil.copytree(data, dst, dirs_exist_ok=True)
                print(f"espeak 데이터를 영문 경로로 복사: {dst}")
            data = dst
        os.environ.setdefault("PHONEMIZER_ESPEAK_LIBRARY", espeakng_loader.get_library_path())
        os.environ["ESPEAK_DATA_PATH"] = data
        print(f"espeak-ng 사용(pip): {data}")
    except Exception as e:
        print(f"espeak 경로 설정 실패: {e}")


# ---------------------------------------------------------------- 엑셀 읽기
def load_rows(xlsx_path):
    """A열=영단어, C열=정의문, D열=예문, E열=정의문+예문(있으면 우선 사용)."""
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    ws = wb.active
    rows = []
    for r in range(2, ws.max_row + 1):
        word = ws.cell(r, 1).value
        if word is None or not str(word).strip():
            continue
        word = str(word).strip()
        definition = str(ws.cell(r, 3).value or "").strip()
        example = str(ws.cell(r, 4).value or "").strip()
        combined = ws.cell(r, 5).value
        if combined is None or not str(combined).strip():
            # E열 수식의 계산값이 없을 때(엑셀에서 저장 전 등) 직접 합침
            combined = f"{definition} {example}".strip()
        rows.append((word, str(combined).strip()))
    return rows


# ---------------------------------------------------------------- 파일명
def safe_name(text):
    """윈도우/맥/리눅스에서 쓸 수 없는 문자를 제거."""
    text = re.sub(r'[\\/:*?"<>|]', "", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------------------------------------------------------- TTS
def synthesize(pipeline, text, speed):
    chunks = []
    for _, _, audio in pipeline(text, voice=VOICE, speed=speed):
        if audio is None:
            continue
        if hasattr(audio, "cpu"):          # torch.Tensor -> numpy
            audio = audio.cpu().numpy()
        chunks.append(np.asarray(audio, dtype=np.float32))
    if not chunks:
        raise RuntimeError(f"음성이 생성되지 않았습니다: {text[:40]!r}")
    return np.concatenate(chunks)


def save_mp3(audio, path):
    import soundfile as sf
    path = Path(path)
    try:                                    # 1) soundfile 직접 mp3 저장
        sf.write(str(path), audio, SAMPLE_RATE, format="MP3")
        return
    except Exception:
        pass
    if not shutil.which("ffmpeg"):
        raise RuntimeError(
            "mp3 저장 실패: soundfile이 mp3를 지원하지 않고 ffmpeg도 없습니다. "
            "ffmpeg를 설치하거나 soundfile을 최신 버전으로 업데이트하세요."
        )
    with tempfile.TemporaryDirectory() as tmp:  # 2) wav 저장 후 ffmpeg 변환
        wav = Path(tmp) / "tmp.wav"
        sf.write(str(wav), audio, SAMPLE_RATE)
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
             "-codec:a", "libmp3lame", "-qscale:a", "2", str(path)],
            check=True,
        )


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="단어장 -> Kokoro(af_sarah) mp3 생성")
    ap.add_argument("-i", "--input", default=DEFAULT_XLSX, help="엑셀 파일 경로")
    ap.add_argument("-o", "--output", default="mp3", help="mp3 저장 폴더")
    ap.add_argument("--start", type=int, default=1, help="첫 단어의 번호 (기본 1)")
    ap.add_argument("--limit", type=int, default=None, help="앞에서 N개만 처리")
    ap.add_argument("--overwrite", action="store_true", help="이미 있는 파일도 다시 생성")
    ap.add_argument("--dry-run", action="store_true", help="파일명만 출력하고 종료")
    args = ap.parse_args()

    xlsx = Path(args.input)
    if not xlsx.exists():
        sys.exit(f"엑셀 파일을 찾을 수 없습니다: {xlsx}")

    rows = load_rows(xlsx)
    if args.limit:
        rows = rows[: args.limit]
    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs = []
    for i, (word, combined) in enumerate(rows, start=args.start):
        base = f"{i:04d} {safe_name(word)}"
        jobs.append((out_dir / f"{base}_word.mp3", word, WORD_SPEED))
        jobs.append((out_dir / f"{base}_defex.mp3", combined, DEFEX_SPEED))

    if args.dry_run:
        for path, text, speed in jobs:
            print(f"{path.name:<40} x{speed}  {text[:60]}")
        print(f"\n총 {len(jobs)}개 파일 ({len(rows)}단어)")
        return

    setup_espeak()
    from kokoro import KPipeline
    try:
        import os
        from phonemizer.backend.espeak.wrapper import EspeakWrapper
        if os.environ.get("ESPEAK_DATA_PATH"):
            EspeakWrapper.set_data_path(os.environ["ESPEAK_DATA_PATH"])
    except Exception:
        pass
    pipeline = KPipeline(lang_code="a")     # 'a' = American English

    total = len(jobs)
    for n, (path, text, speed) in enumerate(jobs, start=1):
        if path.exists() and not args.overwrite:
            print(f"[{n}/{total}] 건너뜀(이미 있음): {path.name}")
            continue
        audio = synthesize(pipeline, text, speed)
        save_mp3(audio, path)
        print(f"[{n}/{total}] 저장: {path.name}")

    print(f"\n완료! 저장 위치: {out_dir.resolve()}")


if __name__ == "__main__":
    main()
