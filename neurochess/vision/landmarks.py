"""Named MediaPipe FaceMesh / FaceLandmarker landmark indices (478-point model).

Iris landmarks exist because the model is iris-refined (468-477). MediaPipe labels eyes
from the image's point of view; we don't rely on that naming — we pair each iris group
with its own eye's corner/lid landmarks and compute everything per-eye, so left/right
labelling never matters for the math.
"""
from __future__ import annotations

# iris rings (index 0 of each is the center landmark)
IRIS_A = [468, 469, 470, 471, 472]   # one eye
IRIS_B = [473, 474, 475, 476, 477]   # the other eye

# Eye A (goes with IRIS_A): outer/inner corners + top/bottom lid
EYE_A = {"outer": 33, "inner": 133, "top": 159, "bottom": 145}
# Eye B (goes with IRIS_B)
EYE_B = {"outer": 263, "inner": 362, "top": 386, "bottom": 374}

EYES = [
    {"iris": IRIS_A, **EYE_A},
    {"iris": IRIS_B, **EYE_B},
]

NUM_LANDMARKS = 478
