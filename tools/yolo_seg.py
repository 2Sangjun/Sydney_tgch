"""Small YOLOv8-seg ONNX runner used by the level generator.

The browser game itself stays tiny: this model is only used offline when the
level images are generated. It finds real objects (people, boats, cars, birds,
surfboards, benches, ...) and returns their instance masks so the difference
effects can recolour or replace an actual object instead of a random blob.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

MODEL_PATH = Path(__file__).resolve().parent / "models" / "yolov8n-seg.onnx"
INPUT_SIZE = 640
COCO_NAMES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train",
    "truck", "boat", "traffic light", "fire hydrant", "stop sign",
    "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
    "elephant", "bear", "zebra", "giraffe", "backpack", "umbrella", "handbag",
    "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite",
    "baseball bat", "baseball glove", "skateboard", "surfboard",
    "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon",
    "bowl", "banana", "apple", "sandwich", "orange", "broccoli", "carrot",
    "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
    "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote",
    "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)


@dataclass
class Detection:
    box: tuple[int, int, int, int]  # x, y, w, h in original pixels
    confidence: float
    class_id: int
    class_name: str
    mask: np.ndarray  # uint8, 0/255, original image size
    center: tuple[int, int]


def letterbox(img: np.ndarray, size: int = INPUT_SIZE):
    h, w = img.shape[:2]
    scale = min(size / w, size / h)
    nw, nh = round(w * scale), round(h * scale)
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    pad_x = (size - nw) // 2
    pad_y = (size - nh) // 2
    canvas[pad_y:pad_y + nh, pad_x:pad_x + nw] = resized
    return canvas, scale, pad_x, pad_y


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 0] + boxes[:, 2]
    y2 = boxes[:, 1] + boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        union = areas[i] + areas[order[1:]] - inter
        iou_values = np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)
        order = order[1:][iou_values <= iou]
    return keep


class Segmenter:
    def __init__(self, model_path: Path = MODEL_PATH, nc: int = len(COCO_NAMES)):
        if not model_path.exists():
            raise FileNotFoundError(f"missing model: {model_path}")
        self.nc = nc
        self.names = COCO_NAMES if nc == len(COCO_NAMES) else tuple(["object"] * nc)
        self.net = cv2.dnn.readNetFromONNX(str(model_path))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)

    def detect(self, img_bgr: np.ndarray, conf: float = 0.18, iou: float = 0.45) -> list[Detection]:
        h, w = img_bgr.shape[:2]
        padded, scale, pad_x, pad_y = letterbox(img_bgr)
        blob = cv2.dnn.blobFromImage(
            padded, 1.0 / 255.0, (INPUT_SIZE, INPUT_SIZE),
            swapRB=True, crop=False,
        )
        self.net.setInput(blob)
        outs = self.net.forward(self.net.getUnconnectedOutLayersNames())

        # output0: [1, 4 + classes + 32, anchors]
        # output1: [1, 32, 160, 160] mask prototypes
        # YOLOv8-seg: (1, 4+80+32, N); FastSAM: (1, 4+1+32, N) plus raw
        # branch tensors that must be ignored. Pick the tensor whose channel
        # count is 4 + classes + 32 for the class count this model was built for.
        pred = None
        protos = None
        for out in outs:
            if out.ndim == 3 and out.shape[1] == 36 + self.nc and out.shape[2] > 100:
                pred = out[0].T
            elif out.ndim == 4 and out.shape[1] == 32 and out.shape[2] >= 100:
                protos = out[0]
        if pred is None or protos is None:
            return []
        nc = self.nc

        boxes_xywh = pred[:, :4].copy()
        # Some ONNX exports keep boxes in 0..1 input coordinates, others in
        # 0..640 pixels. Normalise both to the 640px letterbox space.
        if float(boxes_xywh[:, :4].max()) <= 1.5:
            boxes_xywh *= INPUT_SIZE
        class_scores = pred[:, 4:4 + nc]
        class_ids = class_scores.argmax(axis=1)
        scores = class_scores[np.arange(class_scores.shape[0]), class_ids]
        keep = np.nonzero(scores >= conf)[0]
        if not keep.size:
            return []

        # Keep masks in input-space (640), and boxes in original image space.
        input_boxes = boxes_xywh[keep].copy()
        input_boxes[:, 0] -= input_boxes[:, 2] / 2
        input_boxes[:, 1] -= input_boxes[:, 3] / 2
        nms_keep = _nms(input_boxes, scores[keep], iou)
        if not nms_keep:
            return []
        selected = keep[nms_keep]

        coeffs = pred[selected, 4 + nc:]
        flat_protos = protos.reshape(32, -1)
        mask_logits = coeffs @ flat_protos
        mask_probs = 1.0 / (1.0 + np.exp(-np.clip(mask_logits, -30, 30)))
        mask_probs = mask_probs.reshape(-1, protos.shape[1], protos.shape[2])

        detections: list[Detection] = []
        for j, idx in enumerate(selected):
            bx, by, bw, bh = boxes_xywh[idx]
            # undo letterbox padding, then clip
            x0 = int(round((bx - bw / 2 - pad_x) / scale))
            y0 = int(round((by - bh / 2 - pad_y) / scale))
            x1 = int(round((bx + bw / 2 - pad_x) / scale))
            y1 = int(round((by + bh / 2 - pad_y) / scale))
            x0, x1 = max(0, min(w - 1, x0)), max(1, min(w, x1))
            y0, y1 = max(0, min(h - 1, y0)), max(1, min(h, y1))
            if x1 - x0 < 8 or y1 - y0 < 8:
                continue

            # full-resolution instance mask, then confine it to a padded box
            # prototypes live in the padded 640x640 letterbox space: upsample,
            # drop the grey padding, then stretch back to the original image.
            prob640 = cv2.resize(mask_probs[j], (INPUT_SIZE, INPUT_SIZE), interpolation=cv2.INTER_LINEAR)
            nw, nh = round(w * scale), round(h * scale)
            prob = prob640[pad_y:pad_y + nh, pad_x:pad_x + nw]
            prob = cv2.resize(prob, (w, h), interpolation=cv2.INTER_LINEAR)
            mask = (prob > 0.5).astype(np.uint8) * 255
            pad = max(4, int(0.08 * max(x1 - x0, y1 - y0)))
            confine = np.zeros_like(mask)
            confine[max(0, y0 - pad):min(h, y1 + pad),
                    max(0, x0 - pad):min(w, x1 + pad)] = 255
            mask = cv2.bitwise_and(mask, confine)
            # remove speckle and smooth object edges a little
            kernel = np.ones((3, 3), np.uint8)
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
            if int(mask.sum() / 255) < 100:
                continue

            ys, xs = np.nonzero(mask)
            if not len(xs):
                continue
            detections.append(Detection(
                box=(x0, y0, x1 - x0, y1 - y0),
                confidence=float(scores[idx]),
                class_id=int(class_ids[idx]),
                class_name=self.names[int(class_ids[idx])],
                mask=mask,
                center=(int(xs.mean()), int(ys.mean())),
            ))
        return detections


def _box_iou(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix = max(0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    iy = max(0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def detect_tiled(seg: Segmenter, img: np.ndarray, conf: float, grid: int = 2,
                 overlap: float = 0.25, iou: float = 0.45) -> list[Detection]:
    """Run the model on the whole image plus a grid of overlapping, enlarged crops.

    Small things (people far away, boats, windows, food garnish) are only
    resolved when the crop is upscaled to the network input size.
    """
    h, w = img.shape[:2]
    found = list(seg.detect(img, conf=conf, iou=iou))
    tw = int(w / (grid - (grid - 1) * overlap))
    th = int(h / (grid - (grid - 1) * overlap))
    xs = [int(i * (w - tw) / (grid - 1)) for i in range(grid)]
    ys = [int(i * (h - th) / (grid - 1)) for i in range(grid)]
    for y0 in ys:
        for x0 in xs:
            crop = img[y0:y0 + th, x0:x0 + tw]
            for d in seg.detect(crop, conf=conf, iou=iou):
                bx, by, bw, bh = d.box
                # drop objects cut off by an interior crop edge
                if (bx <= 2 and x0 > 0) or (by <= 2 and y0 > 0):
                    continue
                if (bx + bw >= tw - 2 and x0 + tw < w) or (by + bh >= th - 2 and y0 + th < h):
                    continue
                full = np.zeros((h, w), np.uint8)
                full[y0:y0 + th, x0:x0 + tw] = d.mask
                found.append(Detection(
                    box=(bx + x0, by + y0, bw, bh), confidence=d.confidence,
                    class_id=d.class_id, class_name=d.class_name, mask=full,
                    center=(d.center[0] + x0, d.center[1] + y0),
                ))
    # de-duplicate the same object seen by several crops
    found.sort(key=lambda d: -d.confidence)
    kept: list[Detection] = []
    for d in found:
        if all(_box_iou(d.box, k.box) < 0.55 for k in kept):
            kept.append(d)
    return kept


def load_image(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(path)
    return img
