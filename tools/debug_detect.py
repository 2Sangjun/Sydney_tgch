"""Visual check of detector output: python tools/debug_detect.py photo.jpg out.jpg [yolo|sam]"""
import sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from yolo_seg import Segmenter, load_image, MODEL_PATH

src, dst = sys.argv[1], sys.argv[2]
which = sys.argv[3] if len(sys.argv) > 3 else "yolo"
seg = Segmenter() if which == "yolo" else Segmenter(MODEL_PATH.with_name("fastsam_s.onnx"), nc=1)
img = load_image(Path(src))
img = cv2.resize(img, (1400, round(img.shape[0] * 1400 / img.shape[1])))
dets = seg.detect(img, conf=0.25 if which == "yolo" else 0.4)
vis = img.copy()
rng = np.random.default_rng(1)
for d in dets:
    col = tuple(int(c) for c in rng.integers(60, 255, 3))
    vis[d.mask > 0] = (0.45 * vis[d.mask > 0] + 0.55 * np.array(col)).astype(np.uint8)
    x, y, w, h = d.box
    cv2.rectangle(vis, (x, y), (x + w, y + h), col, 2)
    cv2.putText(vis, f"{d.class_name} {d.confidence:.2f}", (x, max(14, y - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, col, 2)
cv2.imwrite(dst, vis)
print(len(dets), [d.class_name for d in dets])
