"""
그림 파일을 앱용(img/0001.jpg ...)으로 이름 바꾸고 줄여서 저장합니다.
사용법 (words.csv와 같은 폴더에서):
    pip install pillow
    python prep_images.py 원본그림폴더 [출력폴더=img]

원본 파일 이름 규칙 (둘 중 하나):
    0001.png / 0001 coral.png   -> 앞 4자리 숫자를 번호로 사용
    coral.png / constitution.png -> 단어 이름으로 찾음
        (같은 단어가 여러 번 나오면 이름순으로 차례대로 배정: constitution_1.png, constitution_2.png)
결과: 가로세로 최대 800px, JPG(약 50~150KB)
"""
import csv, re, sys
from pathlib import Path
from PIL import Image

if len(sys.argv) < 2:
    sys.exit(__doc__)
src = Path(sys.argv[1])
out = Path(sys.argv[2] if len(sys.argv) > 2 else "img")
out.mkdir(parents=True, exist_ok=True)

rows = list(csv.DictReader(open(Path(__file__).parent / "words.csv", encoding="utf-8-sig")))
by = {}
for r in rows:
    by.setdefault(r["word"].lower(), []).append(int(r["no"]))
name = {int(r["no"]): r["word"] for r in rows}

done, unmatched = set(), []
files = sorted(p for p in src.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
for p in files:
    stem = p.stem.strip()
    m = re.match(r"^(\d{4})(?!\d)", stem)
    if m:
        no = int(m.group(1))
    else:
        key = re.sub(r"[\s_\-()\d]+$", "", stem).lower()
        cand = [n for n in by.get(key, []) if n not in done]
        no = cand[0] if cand else None
    if no is None or no not in name:
        unmatched.append(p.name)
        continue
    im = Image.open(p).convert("RGB")
    im.thumbnail((800, 800))
    im.save(out / f"{no:04d}.jpg", "JPEG", quality=82, optimize=True)
    done.add(no)

print(f"변환 완료: {len(done)}장 -> {out.resolve()}")
if unmatched:
    print("번호/단어를 찾지 못한 파일:", ", ".join(unmatched))
missing = [f"{n:04d} {name[n]}" for n in sorted(name) if n not in done]
if missing:
    print(f"그림이 없는 단어 {len(missing)}개:", ", ".join(missing[:20]), "..." if len(missing) > 20 else "")
