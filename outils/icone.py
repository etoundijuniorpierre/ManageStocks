"""Dessine l'icône (trois tranches de livres, une penchée). Demande Pillow, seulement pour fabriquer."""
from pathlib import Path
from PIL import Image, ImageDraw

def dessin(n):
    k = 8
    im = Image.new("RGBA", (n * k, n * k), (0, 0, 0, 0))
    u = n * k / 64
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((2 * u, 2 * u, 62 * u, 62 * u), 14 * u, fill="#22408f")
    for x, h, c in ((13, 34, "#f2b33d"), (24, 38, "#f6f8fc")):
        d.rounded_rectangle((x * u, (50 - h) * u, (x + 9) * u, 50 * u), 1.6 * u, fill=c)
        d.rectangle((x * u, (56 - h) * u, (x + 9) * u, (58.5 - h) * u), fill="#22408f")
    t = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(t).rounded_rectangle((36 * u, 14 * u, 45 * u, 50 * u), 1.6 * u, fill="#ee6a4d")
    ImageDraw.Draw(t).rectangle((36 * u, 20 * u, 45 * u, 22.5 * u), fill="#22408f")
    im.alpha_composite(t.rotate(14, center=(45 * u, 50 * u), resample=Image.BICUBIC))
    d.rounded_rectangle((9 * u, 50 * u, 55 * u, 53.5 * u), 1.5 * u, fill="#8fb0ff")
    return im.resize((n, n), Image.LANCZOS)

t = [16, 20, 24, 32, 48, 64, 128, 256]
l = [dessin(n) for n in t]
l[-1].save(Path(__file__).parent.parent / "donnees" / "trieur.ico", sizes=[(n, n) for n in t], append_images=l[:-1])
