from datetime import date, timedelta
from pathlib import Path
import re
from PIL import Image

from bs4 import BeautifulSoup
from src.blog_image_generator import THEME_ORDER, generate_benefit_infographic, generate_benefit_thumbnail
from src.blog_picker import load_blog_history, normalize_benefit_key, pick_candidates, save_blog_history
from src.daily_blog_generator import (
    FORMAT_ORDER,
    _format_para_html,
    build_blog_package_for_today,
    map_blog_category,
    sanitize_image_name,
)
from src.models import BenefitItem


def test_normalize_benefit_key_blocks_cross_source_duplicates(tmp_path: Path):
    hist = tmp_path / "blog_history.json"
    save_blog_history(
        "seed_lllcard",
        "평생교육이용권 (평생교육바우처)",
        "blog_posts/old.html",
        ref_date=date(2026, 11, 20),
        path=hist,
    )

    items = [
        BenefitItem(
            id="lllcard_gyeonggi_2026_new",
            title="[경기] 2026 평생교육이용권 추가 신청 접수 (우수이용자)",
            category="교육·바우처",
            organization="국가평생교육진흥원",
            target_summary="만 19세 이상 성인",
            summary="수강료 35만 원 포인트 지원",
            apply_period_text="2026.11.01 ~ 2026.12.10",
            region="경기",
        ),
        BenefitItem(
            id="wevity_999",
            title="국회의원 청년명예보좌관 2기 모집",
            category="대외활동",
            organization="국회",
            target_summary="청년 누구나",
            summary="수료증 지급",
            apply_period_text="상시",
            region="전국",
        ),
        BenefitItem(
            id="seed_energy_voucher",
            title="에너지바우처 (난방비 지원)",
            category="살림·생활",
            organization="한국에너지공단",
            target_summary="수급가구 중 노인·영유아 포함 세대",
            summary="동절기 전기·도시가스 요금 바우처 지원",
            apply_period_text="2026.05.29 ~ 2026.12.31",
            region="전국",
        ),
    ]

    cands = pick_candidates(
        top_n=5,
        today=date(2026, 11, 27),
        history_path=hist,
        items_override=items,
    )
    assert [c["id"] for c in cands] == ["seed_energy_voucher"]
    assert normalize_benefit_key("[경기] 2026 평생교육이용권 신청") == "평생교육이용권"


def test_exhausted_candidates_never_delete_history(tmp_path: Path, monkeypatch):
    import src.daily_blog_generator as dbg

    monkeypatch.setattr(dbg, "BLOG_DIR", tmp_path / "blog_posts")
    monkeypatch.setattr(dbg, "IMG_DIR", tmp_path / "blog_posts" / "images")
    hist = tmp_path / "blog_history.json"

    only_item = [
        BenefitItem(
            id="seed_only_one",
            title="선택약정 25% 통신비 요금할인",
            category="폰·행정",
            organization="스마트초이스",
            target_summary="자급제·약정만료 스마트폰 이용자",
            summary="매월 통신요금 25% 할인",
            apply_period_text="연중 상시",
            region="전국",
        )
    ]

    pkg1 = build_blog_package_for_today(today=date(2026, 11, 27), history_path=hist, items_override=only_item)
    assert pkg1 is not None
    assert pkg1["blog_category"] == "폰·행정"
    assert len(load_blog_history(hist)) == 1

    # 다음 날 같은 후보만 남았을 때 히스토리를 삭제하지 않고 None 반환(중복 발송 원천 차단)
    pkg2 = build_blog_package_for_today(today=date(2026, 11, 28), history_path=hist, items_override=only_item)
    assert pkg2 is None
    assert hist.exists()
    assert len(load_blog_history(hist)) == 1


def test_five_formats_and_themes_rotate_without_consecutive_repeats(tmp_path: Path, monkeypatch):
    import src.daily_blog_generator as dbg

    monkeypatch.setattr(dbg, "BLOG_DIR", tmp_path / "blog_posts")
    monkeypatch.setattr(dbg, "IMG_DIR", tmp_path / "blog_posts" / "images")
    hist = tmp_path / "blog_history.json"

    items = [
        BenefitItem(
            id=f"seed_item_{i}",
            title=title,
            category=cat,
            organization="주관기관",
            target_summary="만 19세 이상 해당 요건 충족 국민 누구나 신청 가능",
            summary=f"연 최대 {i * 10}만 원 지원 및 수수료 감면 혜택 제공",
            apply_period_text="2026.01.01 ~ 2026.12.31 (예산 소진 시 마감)",
            region="전국",
        )
        for i, (title, cat) in enumerate(
            [
                ("국가건강검진 무료 대상 조회", "건강·접종"),
                ("통신 미환급금 통합 조회", "폰·행정"),
                ("탄소중립포인트 에너지 인센티브", "살림·생활"),
                ("근로장려금 정기 신청", "돈·지원금"),
                ("국민취업지원제도 구직촉진수당", "돈·지원금"),
            ],
            start=1,
        )
    ]

    formats = []
    themes = []
    bodies = []
    base_day = date(2026, 11, 28)

    for offset in range(5):
        pkg = build_blog_package_for_today(
            today=base_day + timedelta(days=offset),
            history_path=hist,
            items_override=items,
        )
        assert pkg is not None
        assert pkg["format_id"] in FORMAT_ORDER
        assert pkg["theme_id"] in THEME_ORDER
        formats.append(pkg["format_id"])
        themes.append(pkg["theme_id"])

        html_txt = pkg["html_path"].read_text(encoding="utf-8")
        # 옛 고정 상투구 및 <b> 이중 이스케이프(&lt;b&gt;) 버그 미포함 검증
        assert "요즘 물가도 오르고 고정 지출이 늘어나면서" not in html_txt
        assert "&lt;b&gt;" not in html_txt
        assert "&lt;/b&gt;" not in html_txt
        assert "&lt;strong&gt;" not in html_txt
        soup = BeautifulSoup(html_txt, "html.parser")
        visible_text = soup.get_text(" ")
        assert "<b>" not in visible_text
        assert "</b>" not in visible_text
        assert "**" not in visible_text

        # 본문(#blog-body) 분량 검증: 공백 제외 최소 1,400자 이상 풍부한 본문인지 확인
        body_node = soup.find(id="blog-body")
        assert body_node is not None
        # 네이버 스마트에디터 ONE 복붙 시 글자 뒤 배경 얼룩을 유발하는 div/blockquote 박스 미사용 검증
        assert body_node.find("div") is None, f"{pkg['format_id']} 본문에 네이버 비호환 <div> 박스 포함"
        assert body_node.find("blockquote") is None, f"{pkg['format_id']} 본문에 네이버 비호환 <blockquote> 포함"
        body_text = body_node.get_text(" ")
        non_space_len = len(re.sub(r"\s+", "", body_text))
        assert non_space_len >= 1400, f"{pkg['format_id']} 본문 길이 부족: 공백 제외 {non_space_len}자"

        # 이미지 파일명·다운로드명·alt 속성에 gemini/ai/generated 등 AI 키워드 미포함 검증
        forbidden_re = re.compile(r"(gemini|chatgpt|gpt|claude|openai|generated|imagen|midjourney|dalle)", re.I)
        assert not forbidden_re.search(pkg["thumb_path"].name)
        assert not forbidden_re.search(pkg["info_path"].name)
        for dl_a in soup.find_all("a", attrs={"download": True}):
            assert not forbidden_re.search(dl_a["download"])
        for img_tag in soup.find_all("img"):
            assert not forbidden_re.search(img_tag.get("alt", ""))

        bodies.append(re.sub(r"<[^>]+>", " ", html_txt))

        with Image.open(pkg["thumb_path"]) as im_t:
            assert im_t.size == (900, 900)
        with Image.open(pkg["info_path"]) as im_i:
            assert im_i.size[0] == 900

    # 연속된 두 날짜에 동일한 포맷이나 동일한 테마가 나오지 않아야 함
    for idx in range(1, len(formats)):
        assert formats[idx] != formats[idx - 1]
        assert themes[idx] != themes[idx - 1]


def test_map_blog_category_matches_live_mingtip_tabs():
    assert map_blog_category("건강·접종", "인플루엔자 국가예방접종") == "건강·접종"
    assert map_blog_category("폰·행정", "선택약정 25% 통신비 할인") == "폰·행정"
    assert map_blog_category("살림·생활", "에너지바우처 난방비") == "살림·생활"
    assert map_blog_category("청년·적금", "청년도약계좌") == "돈·지원금"


def test_format_para_html_never_exposes_raw_tags_or_markdown():
    out = _format_para_html("첫 줄 <b>에너지바우처</b> 안내\n둘째 줄 **핵심 혜택** & 조건")
    assert out == "첫 줄 <strong>에너지바우처</strong> 안내<br>둘째 줄 <strong>핵심 혜택</strong> &amp; 조건"
    assert "&lt;b&gt;" not in out
    assert "**" not in out


def test_sanitize_image_name_strips_ai_and_gemini_tokens():
    assert sanitize_image_name("Gemini_Generated_Image_청년지원") == "청년지원"
    assert sanitize_image_name("gemini-2.5-flash_에너지바우처_ai_image") == "에너지바우처"
    assert sanitize_image_name("ChatGPT_AI_생성_국가건강검진") == "국가건강검진"
    assert sanitize_image_name("Gemini_Generated_Image") == "card"


def test_thumbnail_and_infographic_never_truncate_with_ellipsis(tmp_path: Path):
    from PIL import ImageDraw
    from src.blog_image_generator import FONT_BOLD, _fit_title_lines, _fit_wrapped_lines

    probe = ImageDraw.Draw(Image.new("RGB", (900, 900)))
    long_titles = [
        "어카운트인포 숨은 휴면예금 · 카드포인트 현금화 통합조회",
        "자동차 미환급 지역개발채권 · 도시철도채권 환급금 조회",
        "건강보험 본인부담상한제 초과 의료비 환급금 조회",
        "선택약정 25% 통신비 요금할인 대상 조회 및 신청",
    ]
    for title in long_titles:
        fnt, _, lines = _fit_title_lines(probe, title, FONT_BOLD, 744)
        joined = " ".join(lines)
        assert "…" not in joined
        assert "..." not in joined
        assert len(lines) <= 2
        for ln in lines:
            assert probe.textlength(ln, font=fnt) <= 744

    long_benefit = (
        "혜택: 1년 이상 미사용 소액 비활동성 계좌 잔액 이전·해지 및 "
        "전 카드사 잔여 포인트 수수료 없이 한 번에 현금 입금"
    )
    f_chk, _, chk_lines = _fit_wrapped_lines(probe, long_benefit, FONT_BOLD, 632, max_lines=2)
    assert "…" not in " ".join(chk_lines)
    assert "..." not in " ".join(chk_lines)
    assert len(chk_lines) <= 2

    out_thumb = tmp_path / "long_thumb.png"
    generate_benefit_thumbnail(
        out_path=out_thumb,
        badge_text="폰·행정 · 전국 공통",
        title_line1=long_titles[0],
        highlight_line2="수수료 무료 현금 입금",
        sub_title="지원 대상 · 혜택 범위 · 온라인 신청 핵심 정리",
        check_items=[
            "대상: 국내 은행·증권·저축은행 계좌 및 신용·체크카드 보유 성인 누구나",
            long_benefit,
            "주관: 금융결제원 (계좌정보통합관리서비스)",
        ],
        footer_text="신청일정: 연중 상시 온라인(payinfo.or.kr)·모바일 앱 조회 및 즉시 입금",
    )
    with Image.open(out_thumb) as im:
        assert im.size == (900, 900)


def test_seo_title_deduplicates_numbers_and_prioritizes_search_aliases():
    from src.daily_blog_generator import _build_hashtags, _build_titles

    # 1) 제목에 이미 10%가 들어있으면 '10% 요금 할인'이 중복 삽입되지 않아야 함
    titles = _build_titles(
        short_name="카드형 · 모바일 디지털 온누리상품권 10% 상시 할인",
        amount_highlight="10% 요금 할인",
        blog_cat="살림·생활",
        period_text="연중 상시",
        format_id="F1_QA",
        short_alias="디지털 온누리상품권 10% 할인",
        search_aliases=["온누리 모바일 결제", "디지털온누리 할인"],
    )
    for t in titles:
        assert t.count("10%") <= 1, f"제목에 10% 중복 발생: {t}"
    assert any("온누리 모바일 결제" in t for t in titles)

    # 2) 생활 별칭이 최우선 해시태그로 맨 앞에 배치되어야 함
    tags = _build_hashtags(
        short_name="경기청년 기회사다리금융 통장",
        org="경기도 · 하나은행",
        blog_cat="돈·지원금",
        region_label="경기도 (31개 시·군)",
        search_aliases=["경기도 마이너스 통장", "경기도청년마이너스통장"],
    )
    assert tags[0] == "#경기도마이너스통장"
    assert "#경기도청년마이너스통장" in tags


def test_expanded_seed_catalog_loads_and_picks_new_longtail_and_evergreen_topics():
    from src.collectors.seed_collector import collect_seed_benefits

    seed_path = Path(__file__).resolve().parent.parent / "data" / "annual_calendar.json"
    items = collect_seed_benefits(seed_path)
    ids = {it.id for it in items}
    for req_id in (
        "seed_gyeonggi_minus_account_guide",
        "seed_onnuri_mobile_pay_guide",
        "seed_kpass_refund_check",
        "seed_haetsal_youth_time",
        "seed_free_large_appliance_pickup",
        "seed_moving_checklist_5",
        "seed_silson24_claim",
    ):
        assert req_id in ids




