"""Render the transparent relief used by the waves splash.

Each cross-section is the Fresnel intensity from two identical rectangular
slits under coherent plane-wave illumination. The direction receding toward
the upper-right is the propagation distance. Lengths use the slit width as
unit and the distance variable is wavelength times distance / width squared.
Reference for the rectangular aperture integral:
https://farside.ph.utexas.edu/teaching/315/Waveshtml/node101.html

Run offline with NumPy, SciPy and Pillow; the website serves only the result.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.special import fresnel


def intensity(position, distance):
    field = np.zeros_like(position, dtype=complex)
    for center in (-1.35, 1.35):
        lower = (center - .5 - position) * np.sqrt(2 / distance)
        upper = (center + .5 - position) * np.sqrt(2 / distance)
        low_s, low_c = fresnel(lower)
        high_s, high_c = fresnel(upper)
        field += (high_c - low_c) + 1j * (high_s - low_s)
    return abs(field) ** 2 / 2


def render():
    scale = 3
    width, height = 960, 930
    mask = Image.new("L", (width * scale, height * scale))
    draw = ImageDraw.Draw(mask)
    positions = np.linspace(-8, 8, 1201)
    depths = np.linspace(0, 1, 72)
    for near in depths:
        # The slit plane lies just past the back of this plot.
        distance = 1.1 + near * 13
        energy = intensity(positions, distance)
        x = 251 + (positions + 8) * 40 - 205 * near
        baseline = 205 + (positions + 8) * 10 + 443 * near
        y = baseline - 241 * energy
        ridge = list(zip(x * scale, y * scale))
        floor = list(zip(x[::-1] * scale, baseline[::-1] * scale))
        draw.polygon(ridge + floor, fill=0)
        # Wire brightness follows the height and local depth. The floor stays
        # light so the zero-intensity nodes read against the bright maxima.
        for j in range(0, len(ridge) - 1, 6):
            amplitude = min(1, energy[j] * 1.55)
            alpha = round(44 + 72 * near + amplitude * 139)
            draw.line(ridge[j:j + 7], fill=alpha, width=round((1.4 + amplitude * 1.3) * scale))
    # A narrow screen strip below the last cross-section shows what the
    # detector sees. The same intensity controls height above and tone here.
    far = intensity(positions, 14.1)
    monochrome = 255 * np.sqrt(far / far.max())
    for j in range(len(ridge) - 1):
        corners = [(x[j], baseline[j] + 15), (x[j + 1], baseline[j + 1] + 15),
                   (x[j + 1], baseline[j + 1] + 27), (x[j], baseline[j] + 27)]
        draw.polygon([(px * scale, py * scale) for px, py in corners], fill=round(monochrome[j]))
    mask = mask.resize((width * 2, height * 2), Image.Resampling.LANCZOS)
    image = Image.new("RGBA", mask.size, "white")
    image.putalpha(mask)
    # A tight optical crop keeps the physical object prominent in a narrow hero.
    image = image.crop(image.getbbox())
    image.save(Path(__file__).resolve().parents[1] / "public" / "waves.webp", lossless=True, method=6)


if __name__ == "__main__":
    render()
