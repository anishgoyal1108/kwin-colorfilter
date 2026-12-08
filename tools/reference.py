#!/usr/bin/env python3
"""Independent reference model for the color filter.

Re-derives every profile matrix *without* the C++ code path:
  - Monochrome: Rec.709 luminance blend.
  - Simulation: Machado 2009 table interpolation.
  - Correction: runs KWin's upstream colorblindnesscorrection shader math literally
    (GLSL column-major constants) on the three basis vectors.
Also predicts 8-bit output pixels for given input sRGB pixels.
"""
import json
import pathlib

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
MACHADO = json.loads((ROOT / "data" / "machado2009.json").read_text())

PROFILE_IDS = [
    "monochrome",
    "sepia",
    "amber",
    "deuteranopia",
    "protanopia",
    "tritanopia",
    "deuteranopia-correction",
    "protanopia-correction",
    "tritanopia-correction",
]


def glsl_mat3(*vals):
    """GLSL mat3(...) constructor: values fill columns first."""
    return np.array(vals, dtype=np.float64).reshape(3, 3).T


SRGB_TO_LMS = glsl_mat3(17.8824, 3.45565, 0.0299566,
                        43.5161, 27.1554, 0.184309,
                        4.11935, 3.86714, 1.46709)
ERROR_MAT = glsl_mat3(0.0809444479, -0.0102485335, -0.000365296938,
                      -0.130504409, 0.0540193266, -0.00412161469,
                      0.116721066, -0.113614708, 0.693511405)


def qmatrix(entries):
    """Upstream sets QMatrix3x3 via defectMatrix(row, col) = value."""
    m = np.zeros((3, 3))
    for (r, c), v in entries.items():
        m[r, c] = v
    return m


DEFECT = {
    "deuteranopia-correction": qmatrix({(0, 0): 1.0, (1, 0): 0.494207, (2, 0): 0.0,
                                        (0, 1): 0.0, (1, 1): 0.0, (2, 1): 0.0,
                                        (0, 2): 0.0, (1, 2): 1.24827, (2, 2): 1.0}),
    "tritanopia-correction": qmatrix({(0, 0): 1.0, (1, 0): 0.0, (2, 0): -0.395913,
                                      (0, 1): 0.0, (1, 1): 1.0, (2, 1): 0.801109,
                                      (0, 2): 0.0, (1, 2): 0.0, (2, 2): 0.0}),
    "protanopia-correction": qmatrix({(0, 0): 0.0, (1, 0): 0.0, (2, 0): 0.0,
                                      (0, 1): 2.02344, (1, 1): 1.0, (2, 1): 0.0,
                                      (0, 2): -2.52581, (1, 2): 0.0, (2, 2): 1.0}),
}


def upstream_correction_shader(rgb, defect, intensity):
    """Literal transcription of upstream colorblindnesscorrection.frag (rgb part)."""
    lms_full = SRGB_TO_LMS @ rgb
    lms = defect @ lms_full
    error = ERROR_MAT @ lms
    diff = (rgb - error) * intensity
    correction = np.array([0.0, diff[0] * 0.7 + diff[1] * 1.0, diff[0] * 0.7 + diff[2] * 1.0])
    return rgb + correction


# Tinted monochromes: the 8-bit display color white maps to.
TINTS = {"monochrome": (255, 255, 255), "sepia": (255, 214, 150), "amber": (255, 176, 0)}


def profile_matrix(profile, strength):
    pid = PROFILE_IDS[profile] if isinstance(profile, int) else profile
    s = float(np.clip(strength, 0.0, 1.0))
    if pid in TINTS:
        # Y = luminance of the linear input; output = Y * linear(tint).
        tint = gamma22_decode(np.array(TINTS[pid]) / 255.0)
        mono = np.outer(tint, [0.2126, 0.7152, 0.0722])
        return (1 - s) * np.eye(3) + s * mono
    if pid in ("deuteranopia", "protanopia", "tritanopia"):
        table = np.array(MACHADO[{"deuteranopia": "deutan", "protanopia": "protan", "tritanopia": "tritan"}[pid]])
        x = s * 10
        lo = min(int(np.floor(x)), 9)
        t = x - lo
        return ((1 - t) * table[lo] + t * table[lo + 1]).reshape(3, 3)
    defect = DEFECT[pid]
    cols = [upstream_correction_shader(e, defect, s) for e in np.eye(3)]
    return np.stack(cols, axis=1)


# --- pixel pipeline ----------------------------------------------------------

def srgb_decode(v):
    v = np.asarray(v, dtype=np.float64)
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def srgb_encode(v):
    v = np.clip(np.asarray(v, dtype=np.float64), 0.0, 1.0)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - 0.055)


def gamma22_decode(v):
    return np.asarray(v, dtype=np.float64) ** 2.2


def gamma22_encode(v):
    return np.clip(np.asarray(v, dtype=np.float64), 0.0, 1.0) ** (1 / 2.2)


TRANSFER = {
    "srgb": (srgb_decode, srgb_encode),
    "gamma22": (gamma22_decode, gamma22_encode),
}


def predict_pixels(matrix, pixels8, transfer="gamma22"):
    """pixels8: (N,3) uint8 sRGB input -> (N,3) float predicted 8-bit output."""
    dec, enc = TRANSFER[transfer]
    lin = dec(np.asarray(pixels8, dtype=np.float64) / 255.0)
    out = np.clip(lin @ np.asarray(matrix).T, 0.0, None)
    return enc(out) * 255.0


if __name__ == "__main__":
    np.set_printoptions(precision=5, suppress=True)
    for p in range(len(PROFILE_IDS)):
        print(PROFILE_IDS[p])
        print(profile_matrix(p, 1.0))
