"""Classify a folder as in-game vs 5x2 loading screen using the monitor gates."""

from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.gate import BORDER_GATE, MAX_GREEN, frame_border_score, green_fraction  # noqa: E402
from src.grid import detect_grid  # noqa: E402
from src.io_utils import imread, imwrite  # noqa: E402

FOLDER = Path.home() / "Desktop" / "\u5224\u65ad"
OUT = ROOT / "outputs" / "judge_15"


def label_frame(img: np.ndarray, text: str, color=(0, 255, 0)) -> np.ndarray:
    vis = img.copy()
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
    cv2.rectangle(vis, (8, 8), (8 + tw + 16, 8 + th + 18), (0, 0, 0), -1)
    cv2.putText(
        vis, text, (16, 8 + th + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2, cv2.LINE_AA
    )
    return vis


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(
        p
        for p in FOLDER.iterdir()
        if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg")
    )
    rows = []
    for index, path in enumerate(files, 1):
        img = imread(str(path))
        if img is None:
            rows.append(
                {
                    "index": index,
                    "file": path.name,
                    "w": 0,
                    "h": 0,
                    "green": None,
                    "in_game": False,
                    "grid": False,
                    "gate_score": None,
                    "gate_pass": False,
                    "verdict": "读取失败",
                }
            )
            continue

        h, w = img.shape[:2]
        green = green_fraction(img)
        in_game = green > MAX_GREEN
        det = detect_grid(img)
        gate_score = None
        gate_pass = False
        boxes = []
        if det is not None:
            s = det.scale
            cards = []
            for x1, y1, x2, y2 in det.boxes:
                x1, y1, x2, y2 = x1 / s, y1 / s, x2 / s, y2 / s
                x1 = int(max(0, round(x1)))
                y1 = int(max(0, round(y1)))
                x2 = int(min(w, round(x2)))
                y2 = int(min(h, round(y2)))
                cards.append(img[y1:y2, x1:x2])
                boxes.append((x1, y1, x2, y2))
            gate_score = frame_border_score(cards)
            # The monitor gate also rejects obvious gameplay via the green test.
            gate_pass = gate_score >= BORDER_GATE and green <= MAX_GREEN

        if in_game:
            verdict = "游戏内"
        elif det is not None and gate_pass:
            verdict = "5×2 加载"
        elif det is not None:
            verdict = "其他（有 5×2 候选，门控未过）"
        else:
            verdict = "其他"

        if verdict == "5×2 加载":
            vis = img.copy()
            for x1, y1, x2, y2 in boxes:
                cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 255, 0), 3)
            vis = label_frame(
                vis,
                f"#{index} LOADING 5x2  gate={gate_score:.1f} green={green:.3f}",
                (0, 255, 0),
            )
        elif in_game:
            vis = img.copy()
            cv2.rectangle(
                vis,
                (int(w * 0.03), int(h * 0.10)),
                (int(w * 0.97), int(h * 0.90)),
                (0, 215, 255),
                2,
            )
            vis = label_frame(
                vis, f"#{index} IN GAME  green={green:.3f}", (0, 215, 255)
            )
        else:
            vis = img.copy()
            if det is not None:
                for x1, y1, x2, y2 in boxes:
                    cv2.rectangle(vis, (x1, y1), (x2, y2), (80, 80, 255), 2)
            gate_text = "-" if gate_score is None else f"{gate_score:.1f}"
            vis = label_frame(
                vis,
                f"#{index} OTHER  grid={det is not None} gate={gate_text} green={green:.3f}",
                (80, 80, 255),
            )
        imwrite(str(OUT / f"{index:02d}_{path.stem}.jpg"), vis, 92)

        rows.append(
            {
                "index": index,
                "file": path.name,
                "w": w,
                "h": h,
                "green": round(green, 4),
                "in_game": in_game,
                "grid": det is not None,
                "gate_score": None if gate_score is None else round(gate_score, 2),
                "gate_pass": gate_pass,
                "verdict": verdict,
            }
        )
        print(
            f"#{index:02d} {path.name}  {w}x{h}  green={green:.3f} "
            f"in_game={in_game} grid={det is not None} "
            f"gate={gate_score if gate_score is None else round(gate_score, 1)} "
            f"pass={gate_pass} -> {verdict}",
            flush=True,
        )

    with open(OUT / "results.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    with open(OUT / "summary.csv", "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else [])
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# 15 张截图判定",
        "",
        f"- 目录：`{FOLDER}`",
        f"- 阈值：`green > {MAX_GREEN}` 判为游戏内；`5×2` 网格 + 门控 `>= {BORDER_GATE}` 判为加载界面。",
        "",
        "| # | 文件 | 尺寸 | 绿色占比 | 游戏内 | 5×2 网格 | 门控分 | 最终判定 |",
        "|---:|---|---:|---:|:---:|:---:|---:|---|",
    ]
    for row in rows:
        gate = "-" if row["gate_score"] is None else f"{row['gate_score']:.1f}"
        green = "-" if row["green"] is None else f"{row['green']:.3f}"
        lines.append(
            f"| {row['index']} | {row['file']} | {row['w']}×{row['h']} | {green} | "
            f"{'是' if row['in_game'] else '否'} | {'是' if row['grid'] else '否'} | "
            f"{gate} | {row['verdict']} |"
        )
    lines += [
        "",
        "## 汇总",
        "",
        f"- 游戏内：{sum(1 for r in rows if r['verdict'] == '游戏内')}",
        f"- 5×2 加载：{sum(1 for r in rows if r['verdict'] == '5×2 加载')}",
        f"- 其他：{sum(1 for r in rows if r['verdict'].startswith('其他'))}",
        "",
        "标注图在 `outputs/judge_15/` 下，文件名前两位对应序号。",
    ]
    (OUT / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nsaved {OUT}")


if __name__ == "__main__":
    main()
