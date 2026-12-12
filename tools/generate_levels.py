"""Generate spot-the-difference pairs from the downloaded photos.

Usage: python tools/generate_levels.py [--force] [slug ...]
       (levels whose photo is unchanged are reused from tools/level_cache)

Unlike a random-blob approach, differences are built from *real objects*:

  1. YOLOv8-seg (COCO) finds named objects - people, boats, birds, cups, cakes...
  2. FastSAM finds class-agnostic things - towels, windows, pastries, souvenirs...
     Both run on the whole photo and on enlarged crops so small objects count.
  3. Each chosen object is edited through its own mask:
       remove   - the object is inpainted away
       add      - the object is cloned into a compatible spot nearby
       move     - removed here, re-appears somewhere else
       recolor  - hue/chroma of just that object changes

Photo n=1 becomes a "보통" round and n=2 an "어려움" round (smaller objects,
subtler edits). Outputs

  assets/levels/<id>-a.jpg / -b.jpg   1400px wide pair
  assets/thumbs/<id>.jpg              level-select thumbnail
  data/levels.js                      window.LEVELS / window.CATEGORIES
  data/credits.js                     window.CREDITS
"""

from __future__ import annotations

import json
import math
import random
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog import CATEGORIES, SUBJECTS  # noqa: E402
from yolo_seg import MODEL_PATH, Detection, Segmenter, detect_tiled, load_image  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PHOTO_DIR = ROOT / "assets" / "photos"
LEVEL_DIR = ROOT / "assets" / "levels"
CACHE_DIR = ROOT / "tools" / "level_cache"
THUMB_DIR = ROOT / "assets" / "thumbs"
DATA_DIR = ROOT / "data"
META_PATH = ROOT / "tools" / "image_meta.json"
SAM_PATH = MODEL_PATH.with_name("fastsam_s.onnx")

TARGET_W = 1400
MIN_DIFFS = 4  # rounds with fewer differences are not shipped
DIFFS_PER_ROUND = 6

# FastSAM happily segments the sky, a river or a whole wall. Editing those reads
# as a random coloured blob rather than "that object changed", so segments that
# are huge, near-flat in tone or stretch across the frame are dropped.
SAM_MAX_FRAC = 0.055
SAM_MAX_W = 0.42
SAM_MAX_H = 0.55
SAM_MIN_TEXTURE = 24.0
JPEG = [cv2.IMWRITE_JPEG_QUALITY, 84, cv2.IMWRITE_JPEG_OPTIMIZE, 1, cv2.IMWRITE_JPEG_PROGRESSIVE, 1]

DIFFICULTY = {
    1: {"label": "보통", "min_area": 0.0007, "max_area": 0.030, "min_frac": 0.42, "hue": (34, 70),
        "weights": {"remove": 0.30, "add": 0.25, "move": 0.15, "recolor": 0.30}, "seed": 11},
    2: {"label": "어려움", "min_area": 0.00030, "max_area": 0.018, "min_frac": 0.30, "hue": (24, 44),
        "weights": {"remove": 0.28, "add": 0.24, "move": 0.28, "recolor": 0.20}, "seed": 29},
}

LABEL_KO = {
    "person": "사람", "bicycle": "자전거", "car": "자동차", "motorcycle": "오토바이", "airplane": "비행기",
    "bus": "버스", "train": "기차", "truck": "트럭", "boat": "보트", "traffic light": "신호등",
    "fire hydrant": "소화전", "stop sign": "표지판", "parking meter": "주차 미터기", "bench": "벤치",
    "bird": "새", "cat": "고양이", "dog": "강아지", "horse": "말", "backpack": "배낭", "umbrella": "우산",
    "handbag": "가방", "tie": "넥타이", "suitcase": "여행 가방", "frisbee": "원반", "skis": "스키",
    "snowboard": "스노보드", "sports ball": "공", "kite": "연", "baseball bat": "배트", "skateboard": "스케이트보드",
    "surfboard": "서프보드", "tennis racket": "라켓", "bottle": "병", "wine glass": "와인잔", "cup": "컵",
    "fork": "포크", "knife": "칼", "spoon": "숟가락", "bowl": "그릇", "banana": "바나나", "apple": "사과",
    "sandwich": "샌드위치", "orange": "오렌지", "broccoli": "브로콜리", "carrot": "당근", "hot dog": "핫도그",
    "pizza": "피자", "donut": "도넛", "cake": "케이크", "chair": "의자", "couch": "소파", "potted plant": "화분",
    "bed": "침대", "dining table": "테이블", "tv": "TV", "laptop": "노트북", "cell phone": "휴대폰",
    "book": "책", "clock": "시계", "vase": "꽃병", "scissors": "가위", "teddy bear": "곰 인형",
    "object": "물체",
}


# --------------------------------------------------------------------------- #
# candidates
# --------------------------------------------------------------------------- #
@dataclass(eq=False)
class Cand:
    mask: np.ndarray
    box: tuple[int, int, int, int]
    name: str
    source: str  # "yolo" | "sam"
    conf: float
    area: int
    ring_contrast: float = 0.0
    used: bool = False
    label: str = field(init=False)

    def __post_init__(self) -> None:
        # the COCO classifier is unreliable on food / souvenirs: only name an
        # object when it is confident, otherwise stay generic
        trusted = self.source == "yolo" and self.conf >= 0.5
        self.label = LABEL_KO.get(self.name, "물체") if trusted else "물체"


def ellipse(k: int) -> np.ndarray:
    k = max(1, int(k)) | 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))


def ring_of(mask: np.ndarray, grow: int) -> np.ndarray:
    return (cv2.dilate(mask, ellipse(grow * 2 + 1)) > 0) & (mask == 0)


def solidity(mask: np.ndarray) -> float:
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return 0.0
    c = max(cnts, key=cv2.contourArea)
    hull = cv2.contourArea(cv2.convexHull(c))
    return cv2.contourArea(c) / hull if hull > 0 else 0.0


_models: dict[str, Segmenter] = {}


def models() -> tuple[Segmenter, Segmenter]:
    if not _models:
        _models["yolo"] = Segmenter()
        _models["sam"] = Segmenter(SAM_PATH, nc=1)
    return _models["yolo"], _models["sam"]


# search gets looser level by level until enough objects are found
TIERS = [
    {"min": 1.0, "max": 1.0, "bw": 0.30, "bh": 0.42, "yolo": 0.30, "sam": 0.45, "contrast": 20, "solid": 0.58, "tol": 26.0, "thr": 1.0},
    {"min": 0.6, "max": 3.0, "bw": 0.45, "bh": 0.60, "yolo": 0.22, "sam": 0.35, "contrast": 12, "solid": 0.45, "tol": 38.0, "thr": 0.8},
    {"min": 0.4, "max": 6.0, "bw": 0.60, "bh": 0.80, "yolo": 0.15, "sam": 0.28, "contrast": 8, "solid": 0.35, "tol": 60.0, "thr": 0.65},
]


def to_cand(d: Detection, source: str, img: np.ndarray, cfg: dict, tier: dict) -> Cand | None:
    h, w = img.shape[:2]
    x, y, bw, bh = d.box
    area = int(np.count_nonzero(d.mask))
    frac = area / (w * h)
    if not (cfg["min_area"] * tier["min"] <= frac <= min(0.2, cfg["max_area"] * tier["max"])):
        return None
    if bw < 12 or bh < 12 or bw > tier["bw"] * w or bh > tier["bh"] * h:
        return None
    if x < 3 or y < 3 or x + bw > w - 3 or y + bh > h - 3:
        return None
    if solidity(d.mask) < tier["solid"]:
        return None
    if source == "sam":
        if frac > SAM_MAX_FRAC or bw > SAM_MAX_W * w or bh > SAM_MAX_H * h:
            return None
        if float(img[d.mask > 0].std()) < SAM_MIN_TEXTURE:
            return None
    ring = ring_of(d.mask, 10)
    if ring.sum() < 20:
        return None
    inside = img[d.mask > 0].mean(axis=0)
    outside = img[ring].mean(axis=0)
    contrast = float(np.linalg.norm(inside - outside))
    if source == "sam" and contrast < tier["contrast"]:
        return None
    return Cand(d.mask, d.box, d.class_name, source, d.confidence, area, contrast)


def gather(img: np.ndarray, cfg: dict, tier: dict) -> list[Cand]:
    yolo, sam = models()
    out: list[Cand] = []
    for d in detect_tiled(yolo, img, conf=tier["yolo"]):
        c = to_cand(d, "yolo", img, cfg, tier)
        if c:
            out.append(c)
    n_yolo = len(out)
    sam_dets = detect_tiled(sam, img, conf=tier["sam"])
    sam_dets.sort(key=lambda d: -d.confidence)
    for d in sam_dets:
        c = to_cand(d, "sam", img, cfg, tier)
        if not c:
            continue
        # drop SAM segments that duplicate a YOLO object or sit inside a kept one
        dup = False
        for k in out:
            inter = np.count_nonzero((k.mask > 0) & (c.mask > 0))
            if inter > 0.35 * min(k.area, c.area):
                dup = True
                break
        if not dup:
            out.append(c)
    print(f"      candidates: {n_yolo} yolo + {len(out) - n_yolo} sam")
    return out


# --------------------------------------------------------------------------- #
# edits (all operate on BGR uint8 and return a new image)
# --------------------------------------------------------------------------- #
def alpha_of(mask: np.ndarray, grow: int = 1, blur: float = 1.4) -> np.ndarray:
    m = cv2.dilate(mask, ellipse(grow * 2 + 1)) if grow else mask
    return cv2.GaussianBlur(m.astype(np.float32) / 255.0, (0, 0), blur)[..., None]


def composite(base: np.ndarray, new: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    return np.clip(base.astype(np.float32) * (1 - alpha) + new.astype(np.float32) * alpha, 0, 255).astype(np.uint8)


def fx_remove(img: np.ndarray, c: Cand, nrng: np.random.Generator) -> np.ndarray:
    x, y, w, h = c.box
    g = max(3, int(0.12 * min(w, h)) + 2)
    m = cv2.dilate(c.mask, ellipse(g * 2 + 1))
    filled = cv2.inpaint(img, m, 6, cv2.INPAINT_TELEA)
    ring = ring_of(m, 14)
    if ring.sum() > 30:
        sd = img[ring].astype(np.float32).std(axis=0)
        noise = nrng.normal(0.0, 1.0, img.shape).astype(np.float32) * (sd * 0.55)
        # keep the grain soft-ish so it does not read as static
        noise = cv2.GaussianBlur(noise, (0, 0), 0.8)
        filled = np.clip(filled.astype(np.float32) + noise * (m[..., None] > 0), 0, 255).astype(np.uint8)
    return composite(img, filled, alpha_of(m, 0, 1.6))


def find_spot(img: np.ndarray, c: Cand, occupied: np.ndarray, rng: random.Random,
              tol: float) -> tuple[int, int] | None:
    """Return the top-left corner (in the padded patch frame) of a good paste spot."""
    H, W = img.shape[:2]
    x, y, w, h = c.box
    pad = 6
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    pm = c.mask[y0:y1, x0:x1] > 0
    bg = ~pm
    if bg.sum() < 20 or pm.sum() < 20:
        return None
    src_bg = img[y0:y1, x0:x1][bg].mean(axis=0)
    ph, pw = pm.shape
    best, best_score = None, 1e9
    for _ in range(160):
        dx = int(rng.choice([-1, 1]) * rng.uniform(1.2, 4.5) * max(w, 26))
        dy = int(rng.uniform(-0.9, 0.9) * max(h, 26))
        nx, ny = x0 + dx, y0 + dy
        if nx < 3 or ny < 3 or nx + pw > W - 3 or ny + ph > H - 3:
            continue
        occ = occupied[ny:ny + ph, nx:nx + pw] > 0
        if np.count_nonzero(occ & pm) > 0.01 * pm.sum():
            continue
        dest_bg = img[ny:ny + ph, nx:nx + pw][bg].mean(axis=0)
        score = float(np.linalg.norm(src_bg - dest_bg))
        if score < best_score:
            best, best_score = (nx, ny), score
    if best is None or best_score > tol:
        return None
    return best


def paste_copy(img: np.ndarray, src: np.ndarray, c: Cand, spot: tuple[int, int]) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    H, W = img.shape[:2]
    x, y, w, h = c.box
    pad = 6
    x0, y0 = max(0, x - pad), max(0, y - pad)
    x1, y1 = min(W, x + w + pad), min(H, y + h + pad)
    patch = src[y0:y1, x0:x1]
    a = alpha_of(c.mask[y0:y1, x0:x1], 1, 1.1)
    nx, ny = spot
    ph, pw = patch.shape[:2]
    out = img.copy()
    out[ny:ny + ph, nx:nx + pw] = composite(out[ny:ny + ph, nx:nx + pw], patch, a)
    return out, (nx + (x - x0), ny + (y - y0), w, h)


def fx_add(img: np.ndarray, c: Cand, occupied: np.ndarray, rng: random.Random, tol: float):
    spot = find_spot(img, c, occupied, rng, tol)
    if spot is None:
        return None
    out, box = paste_copy(img, img, c, spot)
    return out, [box], [box]


def fx_move(img: np.ndarray, c: Cand, occupied: np.ndarray, rng: random.Random,
            nrng: np.random.Generator, tol: float):
    spot = find_spot(img, c, occupied, rng, tol)
    if spot is None:
        return None
    cleared = fx_remove(img, c, nrng)
    out, box = paste_copy(cleared, img, c, spot)
    return out, [c.box, box], [c.box, box]


def fx_recolor(img: np.ndarray, c: Cand, rng: random.Random, hue_range: tuple[int, int]) -> np.ndarray:
    m = c.mask > 0
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    mean_s = float(hsv[..., 1][m].mean())
    a = alpha_of(c.mask, 1, 1.3)
    if mean_s >= 55:
        shift = rng.choice([-1, 1]) * rng.uniform(*hue_range) / 2.0  # OpenCV hue is 0..179
        hsv2 = hsv.copy()
        hsv2[..., 0] = (hsv2[..., 0] + shift) % 180
        hsv2[..., 1] = np.clip(hsv2[..., 1] * 1.12, 0, 255)
        new = cv2.cvtColor(hsv2.astype(np.uint8), cv2.COLOR_HSV2BGR)
    else:
        # grey / white / black objects have no hue to rotate: push chroma in LAB
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
        ang = rng.uniform(0, math.tau)
        mag = rng.uniform(34, 52)
        lab[..., 1] = np.clip(lab[..., 1] + math.cos(ang) * mag, 0, 255)
        lab[..., 2] = np.clip(lab[..., 2] + math.sin(ang) * mag, 0, 255)
        if float(lab[..., 0][m].mean()) < 70:
            lab[..., 0] = np.clip(lab[..., 0] + 38, 0, 255)
        new = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2BGR)
    return composite(img, new, a)


def change_fraction(base: np.ndarray, out: np.ndarray, masks: list[np.ndarray]) -> float:
    delta = np.abs(base.astype(np.int16) - out.astype(np.int16)).sum(axis=2)
    fracs = []
    for mk in masks:
        sel = mk > 0
        if not sel.any():
            return 0.0
        fracs.append(float((delta[sel] > 55).mean()))
    return min(fracs)


def shifted_mask(c: Cand, box: tuple[int, int, int, int]) -> np.ndarray:
    """Mask of a copied object at its new location."""
    H, W = c.mask.shape
    x, y, w, h = c.box
    nx, ny, _, _ = box
    out = np.zeros_like(c.mask)
    sub = c.mask[y:y + h, x:x + w]
    out[ny:ny + h, nx:nx + w] = sub[:min(h, H - ny), :min(w, W - nx)]
    return out


# --------------------------------------------------------------------------- #
# round generation
# --------------------------------------------------------------------------- #
def region_of(box: tuple[int, int, int, int], W: int, H: int) -> dict:
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    r = max(w, h) * 0.62 / W
    return {
        "x": round(cx / W, 4), "y": round(cy / H, 4),
        "w": round(w / W, 4), "h": round(h / H, 4),
        "r": round(max(r, 0.03), 4),
    }


MESSAGES = {
    "remove": "{l} 하나가 사라졌어요",
    "add": "{l} 하나가 더 생겼어요",
    "move": "{l} 하나가 다른 곳으로 옮겨졌어요",
    "recolor": "{l}의 색이 바뀌었어요",
}


def pick_weighted(pool: list[Cand], rng: random.Random) -> Cand:
    weights = []
    for c in pool:
        w = (3.0 if c.source == "yolo" else 1.0) * math.sqrt(c.area)
        weights.append(max(w, 1.0))
    return rng.choices(pool, weights=weights, k=1)[0]


def build_round(img: np.ndarray, rnd: int, rng: random.Random):
    cfg = DIFFICULTY[rnd]
    H, W = img.shape[:2]
    nrng = np.random.default_rng(rng.getrandbits(32))
    out = img.copy()
    diffs: list[dict] = []
    chosen_boxes: list[tuple[int, int, int, int]] = []
    chosen_centers: list[tuple[float, float]] = []
    kinds_used: dict[str, int] = {}

    def far_enough(c: Cand, extra: list[tuple[int, int, int, int]] | None = None) -> bool:
        boxes = [c.box] + (extra or [])
        for bx in boxes:
            cx, cy = bx[0] + bx[2] / 2, bx[1] + bx[3] / 2
            for (ox, oy), ob in zip(chosen_centers, chosen_boxes):
                if math.hypot(cx - ox, cy - oy) < 0.085 * W:
                    return False
                pad = 16
                if (bx[0] - pad < ob[0] + ob[2] and ob[0] - pad < bx[0] + bx[2]
                        and bx[1] - pad < ob[1] + ob[3] and ob[1] - pad < bx[1] + bx[3]):
                    return False
        return True

    for tier in TIERS:
        if len(diffs) >= DIFFS_PER_ROUND:
            break
        cands = gather(img, cfg, tier)
        occupied = np.zeros((H, W), np.uint8)
        for c in cands:
            occupied = np.maximum(occupied, cv2.dilate(c.mask, ellipse(13)))
        for bx in chosen_boxes:
            occupied[max(0, bx[1] - 10):bx[1] + bx[3] + 10, max(0, bx[0] - 10):bx[0] + bx[2] + 10] = 255
        pool = [c for c in cands if not c.used]
        tol = tier["tol"]
        thr = cfg["min_frac"] * tier["thr"]
        tries = 0
        while pool and len(diffs) < DIFFS_PER_ROUND and tries < 400:
            tries += 1
            c = pick_weighted(pool, rng)
            pool.remove(c)
            if not far_enough(c):
                continue
            kinds = list(cfg["weights"])
            wts = [cfg["weights"][k] / (1 + 0.9 * kinds_used.get(k, 0)) for k in kinds]
            order: list[str] = []
            while kinds:
                k = rng.choices(kinds, weights=wts, k=1)[0]
                i = kinds.index(k)
                order.append(k)
                kinds.pop(i)
                wts.pop(i)
            # big objects are poor candidates for inpainting
            if c.area > 0.011 * W * H:
                order = [k for k in order if k != "remove"] or order

            result = None
            for kind in order:
                if kind == "remove":
                    new = fx_remove(out, c, nrng)
                    boxes, masks = [c.box], [c.mask]
                elif kind == "recolor":
                    new = fx_recolor(out, c, rng, cfg["hue"])
                    boxes, masks = [c.box], [c.mask]
                elif kind == "add":
                    r = fx_add(out, c, occupied, rng, tol)
                    if r is None:
                        continue
                    new, boxes, tboxes = r
                    masks = [shifted_mask(c, b) for b in tboxes]
                else:
                    r = fx_move(out, c, occupied, rng, nrng, tol)
                    if r is None:
                        continue
                    new, boxes, tboxes = r
                    masks = [c.mask, shifted_mask(c, tboxes[1])]
                if kind in ("add", "move") and not far_enough(c, boxes[-1:]):
                    continue
                if change_fraction(out, new, masks) < thr:
                    continue
                result = (kind, new, boxes)
                break
            if result is None:
                continue
            kind, out, boxes = result
            c.used = True
            kinds_used[kind] = kinds_used.get(kind, 0) + 1
            for bx in boxes:
                chosen_boxes.append(bx)
                chosen_centers.append((bx[0] + bx[2] / 2, bx[1] + bx[3] / 2))
                occupied[max(0, bx[1] - 10):bx[1] + bx[3] + 10, max(0, bx[0] - 10):bx[0] + bx[2] + 10] = 255
            regs = [region_of(bx, W, H) for bx in boxes]
            diffs.append({
                "x": regs[0]["x"], "y": regs[0]["y"], "r": regs[0]["r"], "w": regs[0]["w"], "h": regs[0]["h"],
                "regions": regs,
                "kind": kind,
                "label": c.label,
                "msg": MESSAGES[kind].format(l=c.label),
                "src": c.source,
            })
            print(f"      + {kind:8s} {c.name:14s} ({c.source}) at {regs[0]['x']:.2f},{regs[0]['y']:.2f}")
    return out, diffs


def verify(a: np.ndarray, b: np.ndarray, diffs: list[dict]) -> list[str]:
    problems = []
    H, W = a.shape[:2]
    if len(diffs) < DIFFS_PER_ROUND:
        problems.append(f"only {len(diffs)} diffs")
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16)).sum(axis=2)
    for d in diffs:
        for r in d["regions"]:
            x0, x1 = int(max(0, (r["x"] - r["w"] / 2) * W)), int(min(W, (r["x"] + r["w"] / 2) * W))
            y0, y1 = int(max(0, (r["y"] - r["h"] / 2) * H)), int(min(H, (r["y"] + r["h"] / 2) * H))
            reg = delta[y0:y1, x0:x1]
            if not reg.size or (reg > 45).mean() < 0.08:
                problems.append(f"weak {d['kind']} at ({r['x']:.2f},{r['y']:.2f})")
    return problems


# --------------------------------------------------------------------------- #
# driver
# --------------------------------------------------------------------------- #
def load_scaled(path: Path) -> np.ndarray:
    img = load_image(path)
    if img.shape[1] != TARGET_W:
        h = round(img.shape[0] * TARGET_W / img.shape[1])
        img = cv2.resize(img, (TARGET_W, h), interpolation=cv2.INTER_AREA if img.shape[1] > TARGET_W else cv2.INTER_CUBIC)
    return img


def main(argv: list[str]) -> int:
    LEVEL_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}
    force = "--force" in argv
    only = {a for a in argv if not a.startswith("--")}

    levels: list[dict] = []
    credits: list[dict] = []
    for subj in SUBJECTS:
        slug = subj["slug"]
        for entry in meta.get(slug, []):
            photo = PHOTO_DIR / entry["file"]
            if not photo.exists():
                continue
            rnd = int(photo.stem.rsplit("-", 1)[1])
            if rnd not in DIFFICULTY:
                continue
            level_id = f"{slug}-{rnd}"
            a_path = LEVEL_DIR / f"{level_id}-a.jpg"
            b_path = LEVEL_DIR / f"{level_id}-b.jpg"
            src_sig = [photo.stat().st_size, int(photo.stat().st_mtime)]
            cache_file = CACHE_DIR / f"{level_id}.json"
            cached = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else None
            # a level that was rejected for having too few differences keeps its
            # cache but deliberately has no output files, so do not regenerate it
            cached_skip = bool(cached) and len(cached.get("diffs", [])) < MIN_DIFFS
            reuse = (cached and cached.get("src") == src_sig and not force and slug not in only
                     and ((a_path.exists() and b_path.exists()) or cached_skip))

            if reuse:
                diffs, width, height = cached["diffs"], cached["width"], cached["height"]
                status = "cached"
            else:
                print(f"[{level_id}]")
                rng = random.Random(zlib.crc32(f"{slug}-{rnd}-{DIFFICULTY[rnd]['seed']}".encode()))
                base = load_scaled(photo)
                altered, diffs = build_round(base, rnd, rng)
                cv2.imwrite(str(a_path), base, JPEG)
                cv2.imwrite(str(b_path), altered, JPEG)
                a, b = cv2.imread(str(a_path)), cv2.imread(str(b_path))
                problems = verify(a, b, diffs)
                height, width = a.shape[:2]
                status = "OK" if not problems else "; ".join(problems)
                thumb = a.copy()
                scale = 480 / max(thumb.shape[:2])
                thumb = cv2.resize(thumb, (round(thumb.shape[1] * scale), round(thumb.shape[0] * scale)), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(THUMB_DIR / f"{level_id}.jpg"), thumb, [cv2.IMWRITE_JPEG_QUALITY, 82, cv2.IMWRITE_JPEG_OPTIMIZE, 1])
                (CACHE_DIR / f"{level_id}.json").write_text(
                    json.dumps({"diffs": diffs, "width": width, "height": height, "src": src_sig}, ensure_ascii=False), encoding="utf-8")
            print(f"   {level_id:30s} {width}x{height} diffs={len(diffs)} -> {status}")

            if len(diffs) < MIN_DIFFS:
                print(f"   !! skipped {level_id}: too few differences")
                continue

            levels.append({
                "id": level_id, "slug": slug, "category": subj["category"],
                "season": subj.get("season", "sydney"),
                "name": subj["name"], "en": subj["en"], "place": subj["place"], "desc": subj["desc"],
                "round": rnd, "difficulty": DIFFICULTY[rnd]["label"],
                "photo": f"assets/levels/{level_id}-a.jpg",
                "altered": f"assets/levels/{level_id}-b.jpg",
                "thumb": f"assets/thumbs/{level_id}.jpg",
                "width": width, "height": height, "diffs": diffs,
            })
            credits.append({
                "id": level_id, "landmark": subj["name"],
                "title": entry["title"].replace("File:", ""), "artist": entry["artist"],
                "license": entry["license"], "page": entry["page"],
            })

    keep = {Path(l["photo"]).name for l in levels} | {Path(l["altered"]).name for l in levels}
    for f in LEVEL_DIR.glob("*.jpg"):
        if f.name not in keep:
            f.unlink()
    keep_t = {Path(l["thumb"]).name for l in levels}
    for f in THUMB_DIR.glob("*.jpg"):
        if f.name not in keep_t:
            f.unlink()

    payload = ("window.CATEGORIES = " + json.dumps(CATEGORIES, ensure_ascii=False) + ";\n"
               "window.LEVELS = " + json.dumps(levels, ensure_ascii=False, separators=(",", ":")) + ";\n")
    (DATA_DIR / "levels.js").write_text(payload, encoding="utf-8")
    (DATA_DIR / "credits.js").write_text(
        "window.CREDITS = " + json.dumps(credits, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    print(f"\n{len(levels)} levels written to {DATA_DIR / 'levels.js'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
