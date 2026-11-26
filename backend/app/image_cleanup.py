"""Make a photographed table easier for Tesseract: enlarge, even out light, straighten, erase lines."""

import cv2
import numpy as np
from PIL import Image


def enlarge(gray: np.ndarray, min_width: int = 2300) -> np.ndarray:
    if gray.shape[1] >= min_width:
        return gray
    scale = min_width / gray.shape[1]
    return cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)


def even_light(gray: np.ndarray) -> np.ndarray:
    """Divide out shadows by comparing each pixel with its blurred surroundings."""
    background = cv2.medianBlur(cv2.dilate(gray, np.ones((15, 15), np.uint8)), 41)
    return cv2.normalize(255 - cv2.absdiff(gray, background), None, 0, 255, cv2.NORM_MINMAX)


def tilt(gray: np.ndarray) -> float:
    """Angle of the table's long lines, in degrees. 0 if none are found."""
    lines = cv2.HoughLinesP(
        cv2.Canny(gray, 50, 150), 1, np.pi / 1800, 200,
        minLineLength=gray.shape[1] // 4, maxLineGap=20,
    )
    if lines is None:
        return 0.0
    angles = [np.degrees(np.arctan2(y2 - y1, x2 - x1)) for x1, y1, x2, y2 in lines.reshape(-1, 4)]
    angles = [a for a in angles if abs(a) < 15]
    return float(np.median(angles)) if angles else 0.0


def straighten(gray: np.ndarray) -> np.ndarray:
    h, w = gray.shape
    turn = cv2.getRotationMatrix2D((w / 2, h / 2), tilt(gray), 1)
    return cv2.warpAffine(gray, turn, (w, h), flags=cv2.INTER_CUBIC, borderValue=255)


def erase_lines(gray: np.ndarray) -> np.ndarray:
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    long = gray.shape[1] // 25
    across = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, long), np.uint8))
    down = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(50, long // 2), 1), np.uint8))
    out = gray.copy()
    out[cv2.dilate(across | down, np.ones((5, 5), np.uint8)) > 0] = 255
    return out


def clean(img: Image.Image) -> Image.Image:
    gray = np.array(img.convert("L"))
    return Image.fromarray(erase_lines(straighten(even_light(enlarge(gray)))))
