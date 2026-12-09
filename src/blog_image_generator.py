from pathlib import Path
from typing import Dict, List, Tuple
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
FONT_DISPLAY = str(BASE_DIR / "assets" / "fonts" / "BlackHanSans-Regular.ttf")
FONT_BOLD_CANDIDATES = [
    "C:/Windows/Fonts/NotoSansKR-Bold.otf",
    "C:/Windows/Fonts/malgunbd.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/nanum/NanumSquareB.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
    FONT_DISPLAY,
]
FONT_REG_CANDIDATES = [
    "C:/Windows/Fonts/NotoSansKR-Medium.otf",
    "C:/Windows/Fonts/malgun.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/nanum/NanumSquareR.ttf",
    "/usr/share/fonts/truetype/nanum/NanumGothic.ttf",
    FONT_DISPLAY,
]
FONT_BOLD = FONT_BOLD_CANDIDATES[0]
FONT_REG = FONT_REG_CANDIDATES[0]

# 4종 순환 비주얼 테마 (다크 2종 + 라이트 매거진 2종 교차 배치로 공장형 획일화 방지)
THEMES: Dict[str, Dict[str, Tuple[int, int, int]]] = {
    "navy_editorial": {
        "bg_top": (15, 29, 64),
        "bg_bot": (28, 68, 178),
        "deco1": (37, 99, 235),
        "deco2": (20, 48, 118),
        "card_bg": (18, 36, 82),
        "card_border": (96, 165, 250),
        "badge_bg": (250, 204, 21),
        "badge_fg": (15, 23, 42),
        "title_fg": (255, 255, 255),
        "pill_bg": (16, 185, 129),
        "pill_fg": (255, 255, 255),
        "sub_fg": (191, 219, 254),
        "box_bg": (255, 255, 255),
        "box_fg": (30, 41, 59),
        "check_bg": (37, 99, 235),
        "foot_fg": (253, 224, 71),
        "info_head": (24, 49, 114),
        "info_tag": (59, 130, 246),
    },
    "warm_cream": {
        "bg_top": (251, 247, 239),
        "bg_bot": (242, 234, 220),
        "deco1": (245, 224, 198),
        "deco2": (236, 218, 196),
        "card_bg": (255, 253, 249),
        "card_border": (218, 198, 174),
        "badge_bg": (46, 38, 32),
        "badge_fg": (255, 248, 235),
        "title_fg": (34, 28, 24),
        "pill_bg": (224, 79, 56),
        "pill_fg": (255, 255, 255),
        "sub_fg": (108, 88, 72),
        "box_bg": (247, 241, 232),
        "box_fg": (42, 34, 28),
        "check_bg": (224, 79, 56),
        "foot_fg": (168, 62, 42),
        "info_head": (58, 44, 36),
        "info_tag": (224, 79, 56),
    },
    "forest_mint": {
        "bg_top": (16, 52, 44),
        "bg_bot": (24, 84, 68),
        "deco1": (32, 112, 88),
        "deco2": (14, 42, 35),
        "card_bg": (20, 62, 52),
        "card_border": (82, 183, 146),
        "badge_bg": (246, 208, 112),
        "badge_fg": (20, 42, 34),
        "title_fg": (255, 255, 255),
        "pill_bg": (217, 119, 36),
        "pill_fg": (255, 255, 255),
        "sub_fg": (187, 240, 218),
        "box_bg": (248, 253, 250),
        "box_fg": (22, 48, 38),
        "check_bg": (22, 132, 98),
        "foot_fg": (250, 224, 144),
        "info_head": (20, 66, 54),
        "info_tag": (22, 148, 108),
    },
    "slate_royal": {
        "bg_top": (239, 244, 252),
        "bg_bot": (226, 235, 248),
        "deco1": (210, 225, 248),
        "deco2": (218, 230, 246),
        "card_bg": (255, 255, 255),
        "card_border": (191, 209, 236),
        "badge_bg": (37, 99, 235),
        "badge_fg": (255, 255, 255),
        "title_fg": (18, 28, 48),
        "pill_bg": (24, 44, 86),
        "pill_fg": (255, 255, 255),
        "sub_fg": (78, 96, 126),
        "box_bg": (243, 247, 253),
        "box_fg": (28, 40, 64),
        "check_bg": (37, 99, 235),
        "foot_fg": (30, 74, 188),
        "info_head": (26, 44, 82),
        "info_tag": (37, 99, 235),
    },
}

THEME_ORDER = ("navy_editorial", "warm_cream", "forest_mint", "slate_royal")


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    if path == FONT_BOLD:
        candidates = FONT_BOLD_CANDIDATES
    elif path == FONT_REG:
        candidates = FONT_REG_CANDIDATES
    else:
        candidates = [path] + FONT_BOLD_CANDIDATES

    for cand in candidates:
        if Path(cand).exists():
            try:
                return ImageFont.truetype(cand, int(size))
            except Exception:
                continue
    return ImageFont.load_default()


def _fit_single_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_key: str,
    max_width: float,
    start_size: int,
    min_size: int = 16,
) -> Tuple[ImageFont.FreeTypeFont, str]:
    """픽셀 폭을 재며 말줄임표(...) 없이 1줄에 들어가는 최대 폰트 크기를 찾는다."""
    clean = " ".join(str(text or "").split())
    sz = int(start_size)
    while sz >= min_size:
        fnt = _load_font(font_key, sz)
        if draw.textlength(clean, font=fnt) <= max_width:
            return fnt, clean
        sz -= 2

    # min_size에서도 넘치면 더 축소해서라도 말줄임표 없이 전체 표시
    while sz >= 12:
        fnt = _load_font(font_key, sz)
        if draw.textlength(clean, font=fnt) <= max_width:
            return fnt, clean
        sz -= 1

    return _load_font(font_key, 12), clean


def _wrap_lines_exact(
    draw: ImageDraw.ImageDraw,
    text: str,
    fnt: ImageFont.FreeTypeFont,
    max_width: float,
) -> List[str]:
    """말줄임표(...) 없이 어절 경계 우선으로 모든 텍스트를 줄바꿈한다."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return [""]
    if draw.textlength(clean, font=fnt) <= max_width:
        return [clean]

    words = clean.split(" ")
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if draw.textlength(cand, font=fnt) <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
                cur = w
            else:
                chunk = ""
                for ch in w:
                    if draw.textlength(chunk + ch, font=fnt) <= max_width:
                        chunk += ch
                    else:
                        if chunk:
                            lines.append(chunk)
                        chunk = ch
                cur = chunk
    if cur:
        lines.append(cur)
    return lines


def _split_balanced_two_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    fnt: ImageFont.FreeTypeFont,
    max_width: float,
) -> List[str]:
    """긴 제목을 2줄로 나눌 때 두 줄의 시각적 폭이 가장 균형 잡히도록 어절 단위로 분할한다."""
    clean = " ".join(str(text or "").split())
    if draw.textlength(clean, font=fnt) <= max_width:
        return [clean]

    # 1) ' · ' 구분자가 있으면 우선 후보로 검토
    words = clean.split(" ")
    best_pair: List[str] = []
    best_diff = float("inf")

    for i in range(1, len(words)):
        left = " ".join(words[:i]).rstrip(" ·,/-")
        right = " ".join(words[i:]).lstrip(" ·,/-")
        if not left or not right:
            continue
        lw = draw.textlength(left, font=fnt)
        rw = draw.textlength(right, font=fnt)
        if lw <= max_width and rw <= max_width:
            diff = abs(lw - rw)
            # 구분자('·') 경계에서 자연스럽게 끊어지면 약간의 가산점(더 보기 좋음)
            if words[i - 1] == "·" or words[i] == "·":
                diff *= 0.65
            if diff < best_diff:
                best_diff = diff
                best_pair = [left, right]

    if best_pair:
        return best_pair

    return _wrap_lines_exact(draw, clean, fnt, max_width)


def _fit_title_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_key: str,
    max_width: float,
    single_start_size: int = 58,
    single_min_size: int = 44,
    multi_start_size: int = 46,
    multi_min_size: int = 24,
    max_lines: int = 2,
) -> Tuple[ImageFont.FreeTypeFont, int, List[str]]:
    """제목을 말줄임표(...) 없이 1줄 또는 균형 잡힌 2줄로 피팅한다."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return _load_font(font_key, single_start_size), single_start_size, [""]

    # 1줄로 시원하게 들어가는지 먼저 확인
    for sz in range(single_start_size, single_min_size - 1, -2):
        fnt = _load_font(font_key, sz)
        if draw.textlength(clean, font=fnt) <= max_width:
            return fnt, sz, [clean]

    # 2줄 균형 분할 시도
    for sz in range(multi_start_size, multi_min_size - 1, -2):
        fnt = _load_font(font_key, sz)
        lines = _split_balanced_two_lines(draw, clean, fnt, max_width)
        if len(lines) <= max_lines and all(draw.textlength(ln, font=fnt) <= max_width for ln in lines):
            return fnt, sz, lines

    # 극단적으로 긴 경우 폰트를 더 낮춰서라도 말줄임표 없이 전부 표시
    for sz in range(multi_min_size - 2, 15, -2):
        fnt = _load_font(font_key, sz)
        lines = _wrap_lines_exact(draw, clean, fnt, max_width)
        if len(lines) <= max_lines + 1 and all(draw.textlength(ln, font=fnt) <= max_width for ln in lines):
            return fnt, sz, lines

    fnt = _load_font(font_key, 16)
    return fnt, 16, _wrap_lines_exact(draw, clean, fnt, max_width)


def _fit_wrapped_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_key: str,
    max_width: float,
    start_size: int = 23,
    min_size: int = 17,
    max_lines: int = 2,
) -> Tuple[ImageFont.FreeTypeFont, int, List[str]]:
    """체크리스트·하단 안내문 등을 말줄임표(...) 없이 max_lines 이내로 피팅한다."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return _load_font(font_key, start_size), start_size, [""]

    for sz in range(start_size, min_size - 1, -1):
        fnt = _load_font(font_key, sz)
        lines = _wrap_lines_exact(draw, clean, fnt, max_width)
        if len(lines) <= max_lines and all(draw.textlength(ln, font=fnt) <= max_width for ln in lines):
            return fnt, sz, lines

    # 그래도 넘치면 14pt까지 낮춰서 말줄임표 없이 표시
    for sz in range(min_size - 1, 13, -1):
        fnt = _load_font(font_key, sz)
        lines = _wrap_lines_exact(draw, clean, fnt, max_width)
        if len(lines) <= max_lines + 1:
            return fnt, sz, lines

    fnt = _load_font(font_key, 14)
    return fnt, 14, _wrap_lines_exact(draw, clean, fnt, max_width)


def _wrap_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    fnt: ImageFont.FreeTypeFont,
    max_width: float,
    max_lines: int = 4,
) -> List[str]:
    """어절 경계를 우선해 줄바꿈한다(가능한 한 말줄임표 없이 전체 표시)."""
    lines = _wrap_lines_exact(draw, text, fnt, max_width)
    if len(lines) <= max_lines:
        return lines
    return lines[:max_lines]


def _draw_vertical_gradient(
    width: int, height: int, top_rgb: Tuple[int, int, int], bottom_rgb: Tuple[int, int, int]
) -> Image.Image:
    base = Image.new("RGB", (width, height), top_rgb)
    draw = ImageDraw.Draw(base)
    for y in range(height):
        ratio = y / max(height - 1, 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * ratio)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * ratio)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    return base


def _draw_checkmark(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: int = 16, bg=(37, 99, 235)) -> None:
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=bg)
    p1 = (cx - 7, cy + 1)
    p2 = (cx - 2, cy + 6)
    p3 = (cx + 8, cy - 5)
    draw.line([p1, p2, p3], fill=(255, 255, 255), width=4, joint="curve")


def generate_benefit_thumbnail(
    out_path: Path,
    badge_text: str,
    title_line1: str,
    highlight_line2: str,
    sub_title: str,
    check_items: List[str],
    footer_text: str,
    theme_id: str = "navy_editorial",
) -> Path:
    """네이버 블로그 대표 사진용 900x900 고해상도 정사각형 썸네일 생성 (말줄임표(...) 0% · 동적 레이아웃)"""
    theme = THEMES.get(theme_id, THEMES["navy_editorial"])
    W, H = 900, 900
    img = _draw_vertical_gradient(W, H, theme["bg_top"], theme["bg_bot"])
    draw = ImageDraw.Draw(img)

    # 배경 장식 원형 패턴
    draw.ellipse([630, -120, 1020, 270], fill=theme["deco1"])
    draw.ellipse([-140, 650, 250, 1040], fill=theme["deco2"])

    # 메인 카드 프레임
    card_box = [44, 44, W - 44, H - 44]
    draw.rounded_rectangle(card_box, radius=36, fill=theme["card_bg"], outline=theme["card_border"], width=3)

    inner_max_w = W - 156  # 744px

    # --- 1) 각 섹션의 텍스트와 높이를 먼저 측정 ---
    f_badge, safe_badge = _fit_single_line(draw, badge_text, FONT_BOLD, inner_max_w - 60, 25, min_size=18)
    badge_h = 54

    f_title, title_sz, title_lines = _fit_title_lines(
        draw,
        title_line1,
        FONT_BOLD,
        inner_max_w,
        single_start_size=56,
        single_min_size=42,
        multi_start_size=44,
        multi_min_size=26,
        max_lines=2,
    )
    title_line_step = int(title_sz * 1.28)
    title_block_h = title_line_step * len(title_lines)

    f_high, safe_high = _fit_single_line(draw, highlight_line2, FONT_BOLD, inner_max_w - 72, 54, min_size=28)
    pill_h = 84 if len(title_lines) >= 2 else 92

    f_sub, safe_sub = _fit_single_line(draw, sub_title, FONT_BOLD, inner_max_w, 28, min_size=19)
    sub_h = 34

    # 체크리스트 항목별 줄바꿈 측정 (절대 '...' 없이 1~2줄 자연 표시)
    check_max_w = (W - 78) - 164 - 26  # 632px
    prepared_checks: List[Tuple[ImageFont.FreeTypeFont, int, List[str], int]] = []
    for item in check_items[:3]:
        f_chk, chk_sz, chk_lines = _fit_wrapped_lines(
            draw, item, FONT_BOLD, check_max_w, start_size=23, min_size=18, max_lines=2
        )
        line_step = int(chk_sz * 1.32)
        item_h = max(36, len(chk_lines) * line_step)
        prepared_checks.append((f_chk, line_step, chk_lines, item_h))

    check_gap = 18 if sum(len(x[2]) for x in prepared_checks) >= 5 else 24
    check_pad_y = 26
    check_box_h = (
        check_pad_y * 2
        + sum(x[3] for x in prepared_checks)
        + check_gap * max(0, len(prepared_checks) - 1)
    )

    f_foot, foot_sz, foot_lines = _fit_wrapped_lines(
        draw, footer_text, FONT_BOLD, inner_max_w, start_size=23, min_size=17, max_lines=2
    )
    foot_line_step = int(foot_sz * 1.28)
    foot_block_h = foot_line_step * len(foot_lines)

    # --- 2) 세로 여백 동적 배분 (카드 내부 y=76 ~ y=824, 총 748px) ---
    content_h = badge_h + title_block_h + pill_h + sub_h + check_box_h + foot_block_h
    usable_h = 748
    rem = max(60, usable_h - content_h)
    # 5개 간격에 비율 배분 (badge-title, title-pill, pill-sub, sub-box, box-footer)
    weights = [0.20, 0.16, 0.16, 0.24, 0.24]
    gaps = [max(10, int(rem * w)) for w in weights]
    total_used = content_h + sum(gaps)
    y = 44 + max(28, (812 - total_used) // 2)

    # 1. 상단 뱃지
    badge_w = draw.textlength(safe_badge, font=f_badge) + 52
    bx1 = (W - badge_w) / 2
    draw.rounded_rectangle([bx1, y, bx1 + badge_w, y + badge_h], radius=27, fill=theme["badge_bg"])
    draw.text((W / 2, y + badge_h / 2), safe_badge, font=f_badge, fill=theme["badge_fg"], anchor="mm")
    y += badge_h + gaps[0]

    # 2. 메인 타이틀 (1줄 또는 균형 잡힌 2줄 — 말줄임표 없음)
    for idx, t_ln in enumerate(title_lines):
        cy = y + idx * title_line_step + title_line_step / 2
        draw.text((W / 2, cy), t_ln, font=f_title, fill=theme["title_fg"], anchor="mm")
    y += title_block_h + gaps[1]

    # 3. 강조 필 배지
    hw = draw.textlength(safe_high, font=f_high) + 64
    hx1 = (W - hw) / 2
    draw.rounded_rectangle([hx1, y, hx1 + hw, y + pill_h], radius=22, fill=theme["pill_bg"])
    draw.text((W / 2, y + pill_h / 2), safe_high, font=f_high, fill=theme["pill_fg"], anchor="mm")
    y += pill_h + gaps[2]

    # 4. 부제목
    draw.text((W / 2, y + sub_h / 2), safe_sub, font=f_sub, fill=theme["sub_fg"], anchor="mm")
    y += sub_h + gaps[3]

    # 5. 체크리스트 박스 (1~2줄 자동 줄바꿈, 말줄임표 없음)
    box_y1 = y
    box_y2 = y + check_box_h
    draw.rounded_rectangle([78, box_y1, W - 78, box_y2], radius=24, fill=theme["box_bg"])

    cy_cursor = box_y1 + check_pad_y
    for f_chk, line_step, chk_lines, item_h in prepared_checks:
        mid_y = cy_cursor + item_h / 2
        _draw_checkmark(draw, 126, mid_y, r=15, bg=theme["check_bg"])
        first_y = cy_cursor + (item_h - len(chk_lines) * line_step) / 2 + line_step / 2
        for l_idx, c_ln in enumerate(chk_lines):
            draw.text((158, first_y + l_idx * line_step), c_ln, font=f_chk, fill=theme["box_fg"], anchor="lm")
        cy_cursor += item_h + check_gap
    y = box_y2 + gaps[4]

    # 6. 하단 안내 바
    for idx, f_ln in enumerate(foot_lines):
        fy = y + idx * foot_line_step + foot_line_step / 2
        draw.text((W / 2, fy), f_ln, font=f_foot, fill=theme["foot_fg"], anchor="mm")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG", optimize=True)
    return out_path


def generate_benefit_infographic(
    out_path: Path,
    header_tag: str,
    header_title: str,
    rows: List[Tuple[str, str, str]],
    tip_title: str,
    tip_lines: List[str],
    theme_id: str = "navy_editorial",
) -> Path:
    """본문 삽입용 핵심 요약 & 신청 체크리스트 인포그래픽 생성 (어절 단위 자동 줄바꿈, 말줄임표(...) 0%)"""
    theme = THEMES.get(theme_id, THEMES["navy_editorial"])
    W = 900
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    f_val_main = _load_font(FONT_BOLD, 23)
    f_val_sub = _load_font(FONT_REG, 19)
    f_tip_b = _load_font(FONT_BOLD, 20)

    # 헤더 제목 1~2줄 자동 피팅 (말줄임표 없음)
    f_head, head_sz, head_lines = _fit_title_lines(
        probe,
        header_title,
        FONT_BOLD,
        W - 140,
        single_start_size=36,
        single_min_size=28,
        multi_start_size=32,
        multi_min_size=22,
        max_lines=2,
    )
    head_line_step = int(head_sz * 1.28)
    head_box_h = 170 if len(head_lines) == 1 else (130 + head_line_step * len(head_lines))

    val_max_w = (W - 36) - 266 - 26
    prepared_rows = []
    for label, main_txt, sub_txt in rows[:5]:
        m_lines = _wrap_lines(probe, main_txt, f_val_main, val_max_w, max_lines=4)
        s_lines = _wrap_lines(probe, sub_txt, f_val_sub, val_max_w, max_lines=3) if sub_txt else []
        ch = max(116, 28 + len(m_lines) * 31 + (len(s_lines) * 25 + 8 if s_lines else 0) + 20)
        prepared_rows.append((label, m_lines, s_lines, ch))

    tip_max_w = (W - 36) - 68 - 28
    wrapped_tips: List[str] = []
    for t_line in tip_lines[:3]:
        t_wrapped = _wrap_lines(probe, f"• {t_line}", f_tip_b, tip_max_w, max_lines=3)
        wrapped_tips.extend(t_wrapped)

    rows_total_h = sum(r[3] for r in prepared_rows) + max(0, len(prepared_rows) - 1) * 14
    tip_box_h = 84 + len(wrapped_tips) * 34 + 24
    head_y2 = 34 + head_box_h
    H = head_y2 + 22 + rows_total_h + 20 + tip_box_h + 38

    img = Image.new("RGB", (W, H), (242, 245, 250))
    draw = ImageDraw.Draw(img)

    # 상단 헤더 영역
    draw.rounded_rectangle([36, 34, W - 36, head_y2], radius=28, fill=theme["info_head"])
    f_tag, safe_tag = _fit_single_line(draw, header_tag, FONT_BOLD, W - 180, 22, min_size=18)
    tag_w = draw.textlength(safe_tag, font=f_tag) + 40
    draw.rounded_rectangle([68, 56, 68 + tag_w, 98], radius=20, fill=theme["info_tag"])
    draw.text((68 + tag_w / 2, 77), safe_tag, font=f_tag, fill=(255, 255, 255), anchor="mm")

    hy_start = 122 if len(head_lines) >= 2 else 148
    for idx, h_ln in enumerate(head_lines):
        draw.text((68, hy_start + idx * head_line_step), h_ln, font=f_head, fill=(255, 255, 255), anchor="lm")

    # 5개 핵심 항목 카드
    y_top = head_y2 + 22
    accent_colors = [
        (37, 99, 235),
        (16, 185, 129),
        (124, 58, 237),
        (217, 119, 36),
        (220, 58, 58),
    ]

    for idx, (label, m_lines, s_lines, card_h) in enumerate(prepared_rows):
        color = accent_colors[idx % len(accent_colors)]
        draw.rounded_rectangle(
            [36, y_top, W - 36, y_top + card_h],
            radius=20,
            fill=(255, 255, 255),
            outline=(206, 216, 228),
            width=2,
        )
        draw.rounded_rectangle([36, y_top, 240, y_top + card_h], radius=20, fill=color)
        draw.rectangle([220, y_top, 240, y_top + card_h], fill=color)
        f_l, safe_lbl = _fit_single_line(draw, label, FONT_BOLD, 182, 23, min_size=18)
        draw.text((138, y_top + card_h / 2), safe_lbl, font=f_l, fill=(255, 255, 255), anchor="mm")

        total_text_h = len(m_lines) * 31 + (len(s_lines) * 25 + 8 if s_lines else 0)
        vy = y_top + (card_h - total_text_h) // 2 + 12
        for ml in m_lines:
            draw.text((266, vy), ml, font=f_val_main, fill=(15, 23, 42), anchor="lm")
            vy += 31
        if s_lines:
            vy += 8
            for sl in s_lines:
                draw.text((266, vy), sl, font=f_val_sub, fill=(71, 85, 105), anchor="lm")
                vy += 25

        y_top += card_h + 14

    # 하단 필수 서류 / 주의사항 박스
    tip_y1 = y_top + 6
    tip_y2 = tip_y1 + tip_box_h
    draw.rounded_rectangle(
        [36, tip_y1, W - 36, tip_y2],
        radius=22,
        fill=(254, 250, 224),
        outline=(234, 179, 8),
        width=2,
    )
    draw.rounded_rectangle([64, tip_y1 + 22, 158, tip_y1 + 58], radius=10, fill=(202, 138, 4))
    draw.text((111, tip_y1 + 40), "필수체크", font=_load_font(FONT_BOLD, 19), fill=(255, 255, 255), anchor="mm")
    f_tip_t, safe_tip_t = _fit_single_line(draw, tip_title, FONT_BOLD, W - 230, 24, min_size=18)
    draw.text((172, tip_y1 + 40), safe_tip_t, font=f_tip_t, fill=(120, 68, 12), anchor="lm")

    ty = tip_y1 + 84
    for tl in wrapped_tips:
        draw.text((68, ty), tl, font=f_tip_b, fill=(66, 32, 6), anchor="lm")
        ty += 34

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG", optimize=True)
    return out_path
