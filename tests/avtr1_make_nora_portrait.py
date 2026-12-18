import cv2
import numpy as np
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
src = cv2.imread(str(ROOT / 'assets' / 'src' / 'avatar_base.png'))
assert src is not None
out_w, out_h = 1280, 720
# AVTR-1's AvatarLoader resizes any input directly to 1280x720. Preserve the
# portrait's aspect ratio: fit the square source to 720x720 and fill the two
# 280px side panels with a blurred edge-extension instead of stretching the face.
scale = out_h / src.shape[0]
new_w = int(round(src.shape[1] * scale))
resized = cv2.resize(src, (new_w, out_h), interpolation=cv2.INTER_AREA)
pad_total = out_w - new_w
left = pad_total // 2
right = pad_total - left
padded = cv2.copyMakeBorder(resized, 0, 0, left, right, cv2.BORDER_REPLICATE)
bg = cv2.GaussianBlur(padded, (0, 0), 24.0)
canvas = bg.copy()
# Blend the sharp portrait into the blurred edge-extension over 40 px.
alpha = np.ones((out_h, new_w), np.float32)
f = 40
alpha[:, :f] = np.linspace(0, 1, f, dtype=np.float32)[None, :]
alpha[:, -f:] = np.linspace(1, 0, f, dtype=np.float32)[None, :]
a = alpha[..., None]
canvas[:, left:left + new_w] = (resized.astype(np.float32) * a + bg[:, left:left + new_w].astype(np.float32) * (1 - a)).astype(np.uint8)
assert canvas.shape[:2] == (720, 1280), canvas.shape
out = ROOT / 'models' / 'avtr-1' / 'main' / 'avatars_artifacts' / 'reference_frames' / 'nora.png'
cv2.imwrite(str(out), canvas)
print('wrote', out, canvas.shape)
