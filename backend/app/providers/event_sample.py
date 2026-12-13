"""Original deterministic storyboard sketches for the bundled buffet demo.

No news photos, likenesses, or live model calls are involved. These are
illustrations of the proposed adaptation, not visual records of the event.
"""

from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

_MATCHES = (
    "拇指在两大一小的套餐页停住",
    "同一家人兴冲冲来到餐厅",
    "家长举起紫色电子券",
    "家长把手机挪向门框上的黄色刻度",
    "孩子站到门框边",
    "一家人走过餐厅玻璃",
)
INK = "#28243a"
CREAM = "#fff4dc"
TEAL = "#739e92"
PURPLE = "#7555ac"
RED = "#b84052"


@lru_cache(maxsize=16)
def _font(size: int):
    try:
        return ImageFont.truetype(
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", size, index=2
        )
    except OSError:
        return ImageFont.load_default(size=size)


def _figure(d, x, y, s, role, direction=1, back=False, surprised=False):
    """x/y are the foot baseline; deliberate silhouettes survive reframing."""
    cloth, hair, shoes = {
        "kid": ("#f5c85b", "#3b2834", RED),
        "orange": ("#d47d62", "#403243", "#60566f"),
        "blue": ("#465d83", "#322b48", "#60566f"),
        "staff": ("#efe3bf", "#362d42", "#66533c"),
    }[role]

    def box(a, b, c, e):
        return tuple(round(v) for v in (x + a * s, y + b * s, x + c * s, y + e * s))

    def line(points, fill=INK, width=4):
        d.line(
            [tuple(round(v) for v in (x + a * s, y + b * s)) for a, b in points],
            fill=fill,
            width=max(1, round(width * s)),
            joint="curve",
        )

    def el(a, b, c, e, fill):
        d.ellipse(box(a, b, c, e), fill=fill, outline=INK, width=max(1, round(3 * s)))

    d.ellipse(box(-54, -8, 56, 10), fill="#74655e")
    line([(-19, -62), (-21, -9), (-32, -3)], width=17)
    line([(19, -62), (22, -10), (33, -3)], width=17)
    el(-44, -13, -10, 1, shoes)
    el(10, -13, 44, 1, shoes)
    line([(-34, -115), (-46, -77)], cloth, 16)
    line([(34, -114), (51, -91 if role != "staff" else -130)], cloth, 16)
    d.rounded_rectangle(
        box(-37, -126, 37, -48),
        radius=round(18 * s),
        fill=cloth,
        outline=INK,
        width=max(1, round(3 * s)),
    )
    if role == "kid":
        d.arc(box(-29, -129, 29, -95), 0, 180, fill="#b28335", width=max(1, round(3 * s)))
    if role == "staff":
        d.rectangle(box(-26, -91, 26, -52), fill="#b28971")
        d.rectangle(box(9, -111, 24, -101), fill="#fcfbec")
    el(-36, -187, 36, -119, hair if back else "#eeb391")
    if back:
        d.pieslice(box(-37, -188, 37, -120), 185, 360, fill=hair)
    else:
        d.pieslice(box(-37, -191, 37, -121), 180, 360, fill=hair)
        if role == "kid":
            d.rounded_rectangle(box(-35, -166, 33, -155), radius=round(3 * s), fill=hair)
        for vx in (-13, 12):
            d.ellipse(box(vx + direction * 4 - 2, -152, vx + direction * 4 + 2, -145), fill=INK)
            if role == "orange":
                d.ellipse(
                    box(vx + direction * 4 - 10, -157, vx + direction * 4 + 10, -140),
                    outline="#315044",
                    width=max(1, round(3 * s)),
                )
        if surprised:
            d.ellipse(box(-4, -141, 8, -130), fill=INK)
            for eye in (-11, 13):
                line([(eye - 5, -161), (eye, -165), (eye + 5, -162)], width=2)
        else:
            d.arc(
                box(-8 + direction * 4, -149, 15 + direction * 4, -132),
                10,
                143,
                fill=INK,
                width=max(1, round(2 * s)),
            )


def _phone(d, x, y, s=1.0, rules=False):
    def box(a, b, c, e):
        return (x + a * s, y + b * s, x + c * s, y + e * s)

    d.rounded_rectangle(box(0, 0, 216, 350), radius=round(22 * s), fill=INK)
    d.rounded_rectangle(box(13, 12, 203, 332), radius=round(14 * s), fill="#faf2e5")
    d.rounded_rectangle(box(28, 60, 188, 196), radius=round(13 * s), fill=PURPLE)
    d.text(
        box(108, 115, 108, 115)[:2],
        "60 cm" if rules else "2 + 1",
        font=_font(round(41 * s)),
        anchor="mm",
        fill="white",
    )
    d.text(
        box(108, 225, 108, 225)[:2],
        "儿童身高" if rules else "家庭自助餐",
        font=_font(round(23 * s)),
        anchor="mm",
        fill=INK,
    )
    for row in (254, 274):
        d.rounded_rectangle(box(46, row, 172, row + 7), radius=round(3 * s), fill="#d5c7bd")
    d.ellipse(box(101, 302, 115, 316), fill=PURPLE)


def _scale(d, x, ankle, mark, wider=False):
    d.rectangle((x - 15, mark - 135, x + 112 if wider else x + 62, ankle), fill="#996954")
    d.rectangle((x, mark - 120, x + 19, ankle), fill="#edc351")
    for y in range(ankle - 20, mark - 100, -20):
        d.line((x, y, x + 13, y), fill=INK, width=2)
    d.line((x - 50, mark, x + 120, mark), fill="#fff08d", width=8)
    d.rounded_rectangle((x + 16, mark - 50, x + 125, mark - 12), radius=8, fill="#fff9b9")
    d.text((x + 71, mark - 29), "60 cm", fill=INK, font=_font(21), anchor="mm")


def _interior(d, dusk=False):
    d.rectangle((0, 0, 768, 767), fill="#d9a789" if not dusk else "#615d79")
    d.rectangle((58, 77, 710, 559), fill="#8d6156")
    d.rectangle((76, 94, 692, 546), fill="#eac393" if not dusk else "#edbd7f")
    for x in (98, 290, 481, 677):
        d.rectangle((x, 99, x + 8, 545), fill="#846454")
    for x in (176, 366, 558):
        d.line((x, 95, x, 165), fill=INK, width=4)
        d.pieslice((x - 36, 151, x + 36, 226), 180, 360, fill=PURPLE)
        d.ellipse((x - 18, 183, x + 18, 193), fill="#fff2c0")
    d.rectangle((0, 549, 768, 768), fill="#95817b" if not dusk else "#6c657e")
    d.rectangle((105, 437, 658, 512), fill=TEAL)
    d.rectangle((105, 433, 658, 447), fill="#f5d7ac")
    for x in (142, 271, 407, 550):
        d.pieslice((x, 401, x + 77, 458), 180, 360, fill="#b48772", outline=INK, width=2)
        d.ellipse((x + 32, 397, x + 43, 405), fill=INK)


@lru_cache(maxsize=6)
def _sample(shot: int) -> bytes:
    image = Image.new("RGB", (768, 768), CREAM)
    d = ImageDraw.Draw(image)
    if shot == 0:
        d.rectangle((0, 470, 768, 768), fill=TEAL)
        d.ellipse((128, 71, 630, 573), fill="#eedaba")
        for x in (110, 185, 265, 346, 434, 502, 576, 653):
            d.line((x, 515, x - 75, 768), fill="#64847f", width=3)
        d.ellipse((257, 519, 499, 594), fill="#5d7d79")
        _phone(d, 209, 84, 1.32)
        d.rounded_rectangle((438, 338, 650, 419), radius=40, fill="#da987e", outline=INK, width=5)
        d.arc((447, 359, 491, 399), 66, 258, fill="#f5bcaa", width=4)
        for x, y in ((540, 591), (634, 565)):
            d.rounded_rectangle((x, y, x + 95, y + 51), radius=25, fill=RED, outline=INK, width=4)
            d.rounded_rectangle((x + 9, y + 31, x + 86, y + 45), radius=5, fill=CREAM)
    elif shot == 1:
        _interior(d)
        d.rounded_rectangle((211, 104, 564, 184), radius=12, fill=INK)
        d.text((388, 144), "自 助 餐 厅", font=_font(34), fill=CREAM, anchor="mm")
        _figure(d, 267, 663, 1.60, "orange", back=True)
        _figure(d, 508, 653, 1.66, "blue", back=True)
        _figure(d, 391, 674, 1.08, "kid", back=True)
    elif shot == 2:
        _interior(d)
        _figure(d, 230, 697, 2.73, "orange", surprised=True)
        _figure(d, 559, 635, 2.45, "staff", -1)
        d.rounded_rectangle((356, 433, 728, 617), radius=16, fill="#4d746a", outline=INK, width=7)
        d.polygon(((356, 433), (728, 433), (743, 399), (401, 390)), fill="#f6d7ad", outline=INK)
        _phone(d, 320, 265, 0.55)
    elif shot == 3:
        d.rectangle((0, 0, 768, 768), fill="#b57e67")
        d.rectangle((466, 0, 648, 768), fill="#db9f7b")
        d.rectangle((0, 679, 768, 768), fill="#8e756e")
        _scale(d, 540, 690, 398, wider=True)
        d.ellipse((78, 238, 433, 640), fill="#dbb289")
        _phone(d, 121, 166, 1.31, rules=True)
    elif shot == 4:
        _interior(d)
        d.rectangle((426, 196, 767, 615), fill="#b4836d")
        d.rectangle((426, 605, 767, 768), fill="#c8a390")
        _scale(d, 511, 656, 534, wider=True)
        _figure(d, 284, 657, 1.45, "kid", surprised=True)
        _figure(d, 125, 683, 2.08, "orange", surprised=True)
        d.line((451, 534, 338, 534), fill="#fff08d", width=3)
        _phone(d, 73, 551, 0.25)
    else:
        _interior(d, dusk=True)
        _figure(d, 222, 650, 1.51, "blue", back=True)
        _figure(d, 356, 681, 0.99, "kid", back=True)
        _figure(d, 478, 657, 1.57, "orange", back=True)
        d.line((130, 121, 329, 375), fill="#f2d29f", width=7)
        d.line((163, 123, 362, 377), fill="#f2d29f", width=2)
    d.rounded_rectangle((281, 709, 487, 751), radius=12, fill=INK)
    d.text((298, 721), f"OFFLINE SKETCH  /  {shot + 1:02}", font=_font(15), fill=CREAM)
    stream = BytesIO()
    image.save(stream, format="PNG", optimize=True)
    return stream.getvalue()


def sample_for_prompt(prompt: str) -> bytes | None:
    """Use only authored actions; a changed or unrelated prompt gets normal mock output."""
    for shot, marker in enumerate(_MATCHES):
        if marker in prompt:
            return _sample(shot)
    return None
