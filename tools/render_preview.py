"""Render the host display driver's commands to a native-resolution PNG."""
import sys
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont


@lru_cache
def font(size):
    return ImageFont.truetype("DejaVuSansMono-Bold.ttf", size)


def render(lines):
    screen = Image.new("RGB", (240, 240))
    draw = ImageDraw.Draw(screen)
    for line in lines:
        op, x, y, rest = line.rstrip().split(" ", 3)
        x, y = int(x), int(y)
        if op == "fill":
            w, h, colour = rest.split()
            draw.rectangle((x, y, x + int(w) - 1, y + int(h) - 1), fill="#" + colour)
        else:
            size, colour, label = rest.split(" ", 2)
            face = font(int(size))
            while label and draw.textlength(label, font=face) > 232 - x:
                label = label[:-1]
            draw.text((x, y), label, font=face, fill="#" + colour, anchor="lt")
    return screen


if __name__ == "__main__":
    render(sys.stdin).save(sys.argv[1])
