import cv2
import numpy as np


def apply_manual_vessels(binary_image, corrections):
    """
    Apply manually outlined vessel corrections.

    Add mode: selected pixels become white.
    Remove mode: selected pixels become black.
    """

    output = binary_image.copy()

    for correction in corrections:

        points = np.array(correction["points"],dtype=np.int32)

        if len(points) < 3:
            continue

        color = (255 if correction["mode"] == "add" else 0)

        cv2.fillPoly(output, [points], color)

    return output