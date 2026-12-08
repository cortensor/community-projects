"""Slide-specific Pillow layouts for the offline ClaimLedger film."""
import math

from PIL import Image, ImageDraw

from drawing import (
    CARD,
    DIM,
    FONTS,
    H,
    MUTED,
    PALETTES,
    TEXT,
    W,
    base,
    bullet_list,
    draw_wrapped,
    font,
    rounded,
)


def title_slide(slide):
    image = Image.new("RGB", (W, H), (10, 17, 35))
    draw = ImageDraw.Draw(image, "RGBA")
    for y in range(H):
        t = y / H
        draw.line((0, y, W, y), fill=(10 + int(9 * t), 17 + int(16 * t), 35 + int(25 * t)))
    for x in range(0, W, 96):
        draw.line((x, 0, x, H), fill=(105, 224, 190, 8))
    for y in range(0, H, 96):
        draw.line((0, y, W, y), fill=(105, 224, 190, 8))
    accent = (85, 229, 184)
    draw.line((110, 165, W - 110, 165), fill=(*accent, 80), width=2)
    draw.text((112, 96), slide["kicker"], font=FONTS["kicker"], fill=accent)
    rounded(draw, (112, 258, 292, 310), (*accent, 25), (*accent, 110), radius=12)
    draw.text((132, 269), "OPENMINION 0.1.25", font=FONTS["small_mono"], fill=accent)
    draw.text((106, 350), slide["title"], font=FONTS["title_large"], fill=TEXT)
    draw.text((112, 550), slide["subtitle"], font=font(40), fill=(191, 211, 230))
    draw.line((112, 650, 185, 650), fill=accent, width=5)
    draw_wrapped(draw, slide["body"][0], (112, 700), 1250, font(33), fill=MUTED, spacing=12)
    draw.text((112, 828), slide["body"][1], font=FONTS["body_bold"], fill=TEXT)
    draw.text((112, 991), slide["footer"], font=FONTS["small"], fill=DIM)
    draw.text((W - 112, 991), "01 / 10", font=FONTS["small_mono"], fill=DIM, anchor="ra")
    # Offline mark: three evidence lines feeding one audit point.
    for i, label in enumerate(("CLAIM", "SOURCE", "REVIEW")):
        yy = 712 + i * 62
        rounded(draw, (1470, yy, 1808, yy + 48), (255, 255, 255, 10), (255, 255, 255, 35), radius=10)
        draw.text((1492, yy + 11), label, font=FONTS["small_mono"], fill=MUTED)
        draw.line((1450, yy + 24, 1470, yy + 24), fill=(*accent, 150), width=2)
        draw.line((1450, yy + 24, 1430, 804), fill=(*accent, 70), width=2)
    draw.ellipse((1402, 776, 1458, 832), fill=(*accent, 35), outline=accent, width=3)
    draw.line((1420, 804, 1432, 816, 1447, 791), fill=accent, width=4)
    return image


def architecture_slide(slide):
    image = base(slide)
    draw = ImageDraw.Draw(image, "RGBA")
    accent = PALETTES["architecture"][2]
    draw.text((94, 206), slide["title"], font=FONTS["title"], fill=TEXT)
    draw.text((96, 304), slide["subtitle"], font=FONTS["subtitle"], fill=MUTED)
    stages = [
        ("01", "EXTRACT", "OpenMinion Agent.run", "One atomic, checkable claim"),
        ("02", "READ + SCORE", "READ_ONLY tools", "Local text and lexical overlap"),
        ("03", "CHECK", "Deterministic Python", "Numbers, negation, antonyms"),
        ("04", "PERSIST", "persist_audit", "Validated, approved, atomic"),
    ]
    left, top, box_w, box_h, gap = 96, 420, 404, 310, 30
    for index, (num, label, name, detail) in enumerate(stages):
        x = left + index * (box_w + gap)
        rounded(draw, (x, top, x + box_w, top + box_h), CARD, (255, 255, 255, 38), radius=20)
        draw.text((x + 25, top + 22), num, font=FONTS["small_mono"], fill=accent)
        draw.text((x + 25, top + 66), label, font=FONTS["body_bold"], fill=TEXT)
        draw_wrapped(draw, name, (x + 25, top + 125), box_w - 50, font(24, bold=True), fill=accent, spacing=8)
        draw_wrapped(draw, detail, (x + 25, top + 208), box_w - 50, FONTS["small"], fill=MUTED, spacing=8)
        if index < 3:
            cy = top + box_h // 2
            draw.line((x + box_w + 4, cy, x + box_w + gap - 5, cy), fill=(*accent, 170), width=3)
            draw.polygon([(x + box_w + gap - 5, cy), (x + box_w + gap - 14, cy - 7), (x + box_w + gap - 14, cy + 7)], fill=accent)
    rounded(draw, (96, 786, 1824, 901), (*accent, 15), (*accent, 80), radius=18)
    draw.text((124, 812), "MODEL BOUNDARY", font=FONTS["small_mono"], fill=accent)
    draw_wrapped(draw, slide["body"][-1], (400, 808), 1370, font(28, bold=True), fill=TEXT, spacing=8)
    return image


def commands_slide(slide, demo):
    image = base(slide)
    draw = ImageDraw.Draw(image, "RGBA")
    accent = PALETTES["code"][2]
    draw.text((94, 206), slide["title"], font=FONTS["title"], fill=TEXT)
    draw.text((96, 304), slide["subtitle"], font=FONTS["subtitle"], fill=MUTED)
    rounded(draw, (96, 407, 1824, 910), (5, 9, 18, 165), (255, 255, 255, 40), radius=22)
    for x, color in ((126, (255, 126, 144, 210)), (158, (255, 210, 117, 210)), (190, (*accent, 220))):
        draw.ellipse((x, 435, x + 19, 454), fill=color)
    draw.text((1840, 434), "bash / repository root", font=FONTS["small_mono"], fill=DIM, anchor="ra")
    y = 494
    for command in slide["body"]:
        draw.text((132, y + 4), "$", font=FONTS["mono_large"], fill=accent)
        draw.text((180, y), command, font=FONTS["mono_large"], fill=TEXT)
        y += 74
    draw.line((132, 730, 1788, 730), fill=(255, 255, 255, 28), width=1)
    results = demo["results"]
    labels = [
        ("contradicted", float(results[0]["confidence"]), (255, 126, 144)),
        ("supported", float(results[1]["confidence"]), (85, 229, 184)),
        ("uncertain", float(results[2]["confidence"]), (255, 210, 117)),
    ]
    x = 136
    for label, value, color in labels:
        rounded(draw, (x, 768, x + 505, 870), (*color, 15), (*color, 90), radius=16)
        draw.text((x + 22, 784), label.upper(), font=FONTS["small_mono"], fill=color)
        draw.text((x + 22, 817), f"confidence {value:.1f}", font=font(27, bold=True), fill=TEXT)
        x += 550
    return image


def evidence_slide(slide, row):
    image = base(slide)
    draw = ImageDraw.Draw(image, "RGBA")
    accent = PALETTES[slide["tone"]][2]
    status_color = (85, 229, 184) if row["status"] == "supported" else (255, 126, 144)
    draw.text((94, 201), slide["title"], font=FONTS["title"], fill=TEXT)
    draw.text((96, 296), slide["subtitle"], font=FONTS["subtitle"], fill=MUTED)
    rounded(draw, (96, 394, 1218, 895), (4, 9, 17, 120), (255, 255, 255, 35), radius=20)
    rounded(draw, (1254, 394, 1824, 895), (*status_color, 12), (*status_color, 80), radius=20)
    draw.text((130, 425), "CLAIM", font=FONTS["small_mono"], fill=accent)
    draw_wrapped(draw, slide["body"][0][7:], (130, 466), 1050, font(34, bold=True), fill=TEXT, spacing=10)
    draw.line((130, 565, 1182, 565), fill=(255, 255, 255, 25), width=1)
    draw.text((130, 594), "LOCAL EVIDENCE", font=FONTS["small_mono"], fill=MUTED)
    source = row["claim"] if slide["id"] == "symptom" else slide["body"][1][8:]
    draw_wrapped(draw, source, (130, 635), 1050, font(29), fill=TEXT, spacing=12)
    draw.text((130, 791), "SIGNAL", font=FONTS["small_mono"], fill=MUTED)
    draw_wrapped(draw, slide["body"][2][8:], (130, 830), 1050, font(25, bold=True), fill=accent, spacing=8)
    draw.text((1290, 434), "VERDICT", font=FONTS["small_mono"], fill=MUTED)
    draw.text((1286, 485), row["status"].upper(), font=FONTS["status"], fill=status_color)
    draw.text((1290, 589), "CONFIDENCE", font=FONTS["small_mono"], fill=MUTED)
    draw.text((1282, 630), f"{row['confidence']:.1f}", font=FONTS["confidence"], fill=TEXT)
    draw.line((1290, 750, 1788, 750), fill=(255, 255, 255, 25), width=1)
    draw.text((1290, 781), "EVIDENCE REFERENCE", font=FONTS["small_mono"], fill=MUTED)
    draw.text((1288, 824), ", ".join(row["evidence_ids"]), font=font(31, mono=True, bold=True), fill=accent)
    return image


def review_slide(slide, row):
    image = base(slide)
    draw = ImageDraw.Draw(image, "RGBA")
    accent = PALETTES["review"][2]
    draw.text((94, 201), slide["title"], font=FONTS["title"], fill=TEXT)
    draw.text((96, 296), slide["subtitle"], font=FONTS["subtitle"], fill=MUTED)
    rounded(draw, (96, 389, 1824, 574), (4, 9, 17, 125), (255, 255, 255, 38), radius=18)
    draw.text((128, 416), "NEW LOCAL SOURCE / SRC2:S001", font=FONTS["small_mono"], fill=accent)
    draw_wrapped(draw, slide["body"][0][14:], (128, 460), 1640, font(34, bold=True), fill=TEXT, spacing=10)
    draw.text((98, 618), "PARENT AUDIT", font=FONTS["small_mono"], fill=MUTED)
    rounded(draw, (96, 656, 774, 881), (85, 229, 184, 13), (85, 229, 184, 70), radius=18)
    draw.text((128, 683), "BEFORE", font=FONTS["small_mono"], fill=(85, 229, 184))
    draw.text((124, 731), "supported", font=font(47, bold=True), fill=TEXT)
    draw.text((128, 805), "confidence 1.0", font=font(31), fill=MUTED)
    draw.text((820, 733), "->", font=font(55, bold=True), fill=accent)
    draw.text((930, 618), "LINKED REVIEW", font=FONTS["small_mono"], fill=MUTED)
    rounded(draw, (928, 656, 1824, 881), (255, 126, 144, 13), (255, 126, 144, 75), radius=18)
    draw.text((960, 683), "AFTER / negation_mismatch", font=FONTS["small_mono"], fill=(255, 126, 144))
    draw.text((956, 731), "contradicted", font=font(47, bold=True), fill=TEXT)
    draw.text((960, 805), "confidence 0.7", font=font(31), fill=MUTED)
    draw.text((1788, 846), row["evidence_ids"][0], font=FONTS["small_mono"], fill=accent, anchor="ra")
    return image


def standard_slide(slide):
    image = base(slide)
    draw = ImageDraw.Draw(image, "RGBA")
    accent = PALETTES[slide["tone"]][2]
    draw.text((94, 202), slide["title"], font=FONTS["title"], fill=TEXT)
    draw.text((96, 300), slide["subtitle"], font=FONTS["subtitle"], fill=MUTED)
    if slide["id"] == "approval":
        y = 413
        for i, item in enumerate(slide["body"][:2]):
            rounded(draw, (96, y, 1824, y + 163), (*accent, 12), (*accent, 70), radius=18)
            draw.text((128, y + 30), "WITHOUT APPROVAL" if i == 0 else "WITH APPROVAL", font=FONTS["small_mono"], fill=accent)
            draw_wrapped(draw, item, (128, y + 72), 1640, font(29, bold=True), fill=TEXT, spacing=8)
            y += 190
        rounded(draw, (96, 809, 1824, 901), (255, 255, 255, 7), (255, 255, 255, 30), radius=16)
        draw.text((126, 832), "EVIDENCE LINK", font=FONTS["small_mono"], fill=MUTED)
        draw.text((402, 827), slide["body"][2], font=font(28, bold=True), fill=TEXT)
    elif slide["id"] == "limits":
        y = 416
        for i, item in enumerate(slide["body"]):
            rounded(draw, (96, y, 1824, y + 91), (255, 255, 255, 7), (255, 255, 255, 28), radius=15)
            draw.text((124, y + 25), f"0{i + 1}", font=FONTS["small_mono"], fill=accent)
            draw.text((205, y + 22), item, font=font(28), fill=TEXT)
            y += 112
    else:
        bullet_list(draw, slide["body"], 104, 428, 1660, accent, gap=28, face=font(32))
    return image


def closing_slide(slide):
    image = base(slide)
    draw = ImageDraw.Draw(image, "RGBA")
    accent = PALETTES["closing"][2]
    draw.text((94, 231), slide["title"], font=font(88, bold=True), fill=TEXT)
    draw.text((98, 357), slide["subtitle"], font=font(36), fill=MUTED)
    rounded(draw, (96, 476, 1050, 856), (*accent, 13), (*accent, 75), radius=22)
    draw.text((134, 516), "THE BOUNDARY", font=FONTS["small_mono"], fill=accent)
    y = 577
    for item in slide["body"]:
        draw.text((136, y), item, font=font(30, mono=True, bold=True), fill=TEXT)
        y += 77
    cx, cy = 1460, 650
    for radius in (180, 138, 96):
        draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), outline=(*accent, 35 + radius // 6), width=2)
    draw.ellipse((cx - 58, cy - 58, cx + 58, cy + 58), fill=(*accent, 24), outline=accent, width=4)
    draw.line((cx - 24, cy, cx - 4, cy + 22, cx + 31, cy - 25), fill=accent, width=7)
    for angle, label in ((210, "LOCAL"), (330, "EXPLICIT"), (90, "APPROVED")):
        rad = math.radians(angle)
        draw.text((cx + math.cos(rad) * 180, cy + math.sin(rad) * 180), label, font=FONTS["small_mono"], fill=MUTED, anchor="mm")
    return image


def render_slide(slide, row=None, demo=None):
    if slide["id"] == "title":
        return title_slide(slide)
    if slide["id"] == "architecture":
        return architecture_slide(slide)
    if slide["id"] == "commands":
        return commands_slide(slide, demo)
    if slide["id"] in ("numeric", "symptom"):
        return evidence_slide(slide, row)
    if slide["id"] == "review":
        return review_slide(slide, row)
    if slide["id"] == "closing":
        return closing_slide(slide)
    return standard_slide(slide)
