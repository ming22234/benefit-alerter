import base64
from datetime import date
import hashlib
import html
import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import requests

from src.blog_image_generator import (
    THEME_ORDER,
    generate_benefit_infographic,
    generate_benefit_thumbnail,
)
from src.blog_picker import (
    BLOG_HISTORY_PATH,
    load_blog_history,
    pick_candidates,
    save_blog_history,
)

BASE_DIR = Path(__file__).resolve().parent.parent
BLOG_DIR = BASE_DIR / "blog_posts"
IMG_DIR = BLOG_DIR / "images"

FORMAT_ORDER = (
    "F1_QA",
    "F2_STEP_GUIDE",
    "F3_CHECKLIST",
    "F4_BRIEFING",
    "F5_TIMING_TIP",
)

FORMAT_LABELS = {
    "F1_QA": "Q&A 심층 문답형 (친근한 해요체)",
    "F2_STEP_GUIDE": "단계별 실전 매뉴얼형 (깔끔한 안내체)",
    "F3_CHECKLIST": "자가진단 체크리스트형 (부드러운 에세이체)",
    "F4_BRIEFING": "핵심 해부 브리핑형 (단정한 노트체)",
    "F5_TIMING_TIP": "일정·실전 꿀팁 집중형 (경쾌한 정보체)",
}

FORBIDDEN_MODEL_BRAND_RE = re.compile(
    r"(?:gemini(?:[-_\s]*\d+(?:\.\d+)*(?:[-_\s]*flash|[-_\s]*pro)?)?(?:[-_\s]*generated)?(?:[-_\s]*image)?|"
    r"chatgpt|gpt[-_\s]*\d+|claude|openai|generated[-_\s]*image|imagen|midjourney|dalle)",
    re.IGNORECASE,
)

FORBIDDEN_IMG_TOKENS_RE = re.compile(
    r"(?:gemini(?:[-_\s]*\d+(?:\.\d+)*(?:[-_\s]*flash|[-_\s]*pro)?)?(?:[-_\s]*generated)?(?:[-_\s]*image)?|"
    r"chatgpt|gpt[-_\s]*\d*|claude|openai|generated(?:[-_\s]*image)?|"
    r"imagen|midjourney|dalle|"
    r"(?<![a-zA-Z])ai(?:[-_\s]*(?:image|cover|generated|thumb|photo|pic|생성))?(?![a-zA-Z])|"
    r"(?<![a-zA-Z])bot(?![a-zA-Z]))",
    re.IGNORECASE,
)


def sanitize_image_name(raw_name: str, fallback: str = "card") -> str:
    """이미지 파일명·다운로드명·alt 텍스트에 gemini/ai/generated 등 AI 흔적 단어가 절대 들어가지 않도록 정제"""
    cleaned = FORBIDDEN_IMG_TOKENS_RE.sub("", str(raw_name or ""))
    cleaned = re.sub(r"[^a-zA-Z0-9가-힣]+", "-", cleaned).strip("-")
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return (cleaned[:22].strip("-") or fallback)


def map_blog_category(item_category: str, title: str) -> str:
    """mingtip 블로그 실제 4대 카테고리(돈·지원금 / 건강·접종 / 살림·생활 / 폰·행정) 정확 매핑"""
    combined = f"{item_category} {title}"
    if any(k in combined for k in ["건강", "접종", "검진", "백신", "의료", "병원", "치료", "치매", "심리", "마음", "임신", "피부양자", "실손", "실비"]):
        return "건강·접종"
    if any(k in combined for k in ["모바일", "신분증", "주민등록증", "운전면허", "민원", "등본", "통신", "선택약정", "스마트초이스", "어카운트인포", "채권", "알뜰폰"]):
        return "폰·행정"
    if any(k in combined for k in ["패스", "교통", "전기", "가스", "수도", "난방", "에너지", "탄소중립", "온누리", "가전", "폐가전", "이사", "전입신고", "자동차세", "전월세"]):
        return "살림·생활"
    return "돈·지원금"


def _encode_png_base64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def _extract_short_amount(summary: str) -> str:
    txt = summary or ""
    m = re.search(
        r"((?:연\s*|월\s*)?(?:최대\s*)?\d[\d,]*\s*(?:만\s*원|원)|\d{1,2}\s*~\s*\d{1,2}%|\d{1,3}%)",
        txt,
    )
    if m:
        val = re.sub(r"\s+", " ", m.group(1)).strip()
        if "%" in val and "할인" in txt:
            return f"{val} 요금 할인"
        if "%" in val and "환급" in txt:
            return f"{val} 환급 혜택"
        return f"{val} 지원 혜택"
    if "현금 입금" in txt or "포인트" in txt:
        return "수수료 무료 현금 입금"
    if "환급" in txt:
        return "숨은 환급금 즉시 조회"
    if "신분증" in txt or "법적 효력" in txt:
        return "스마트폰 간편 발급"
    if "무료" in txt:
        return "전액 무료 지원"
    return "핵심 지원 혜택"


def _clean_short_title(title: str) -> str:
    s = re.sub(r"^\[[^\]]+\]\s*", "", title or "")
    s = re.sub(r"\s*\([^)]*\)", "", s).strip()
    return FORBIDDEN_MODEL_BRAND_RE.sub("", s).strip() or "주요 지원 혜택"


def _pick_next_rotation(
    history: List[Dict[str, Any]],
    today: date,
    benefit_id: str,
) -> Tuple[str, str]:
    """직전 글과 같은 포맷·테마가 연속으로 나오지 않도록 순환 선택한다."""
    last_fmt = str(history[-1].get("format_id") or "") if history else ""
    last_thm = str(history[-1].get("theme_id") or "") if history else ""

    seed_num = int(hashlib.md5(f"{today.isoformat()}:{benefit_id}".encode("utf-8")).hexdigest()[:8], 16)
    fmt_idx = (len(history) + seed_num) % len(FORMAT_ORDER)
    if FORMAT_ORDER[fmt_idx] == last_fmt:
        fmt_idx = (fmt_idx + 1) % len(FORMAT_ORDER)

    thm_idx = (len(history) + (seed_num // 7)) % len(THEME_ORDER)
    if THEME_ORDER[thm_idx] == last_thm:
        thm_idx = (thm_idx + 1) % len(THEME_ORDER)

    return FORMAT_ORDER[fmt_idx], THEME_ORDER[thm_idx]


def _has_overlapping_number(base: str, highlight: str) -> bool:
    """제목과 혜택 문구에 같은 숫자(예: 10%, 50만 원)가 중복되는지 확인한다."""
    nums_base = set(re.findall(r"\d[\d,]*(?:\s*만\s*원|원|%)", base or ""))
    nums_high = set(re.findall(r"\d[\d,]*(?:\s*만\s*원|원|%)", highlight or ""))
    norm_base = {re.sub(r"\s+", "", n) for n in nums_base}
    norm_high = {re.sub(r"\s+", "", n) for n in nums_high}
    return bool(norm_base & norm_high)


def _build_titles(
    short_name: str,
    amount_highlight: str,
    blog_cat: str,
    period_text: str,
    format_id: str,
    *,
    short_alias: str = "",
    search_aliases: Optional[List[str]] = None,
) -> List[str]:
    """실제 유입 검색어(생활 별칭) + 핵심 숫자를 앞쪽에 배치하고 단어 중복을 없앤 검색형 제목 생성"""
    base_name = (short_alias or short_name).strip()
    if len(base_name) > 26:
        # 너무 긴 공식 명칭은 앞쪽 핵심 구절 위주로 간결화
        base_name = re.split(r"\s*·\s*", base_name)[0].strip()

    aliases = [a.strip() for a in (search_aliases or []) if a and a.strip()]
    lead_alias = ""
    for a in aliases:
        if re.sub(r"\s+", "", a).lower() not in re.sub(r"\s+", "", base_name).lower():
            lead_alias = a
            break

    dup_num = _has_overlapping_number(base_name, amount_highlight)
    has_deadline = any(k in period_text for k in ["까지", "~", "마감", "분기", "절기"])

    if dup_num:
        t_qa = f"{base_name}, 자격 조건과 온라인 신청 방법 한눈에 정리"
        t_step = f"{base_name} 신청 순서와 사용처 · 주의사항 총정리"
        t_brief = (
            f"{lead_alias} 찾는다면? {base_name} 조건·신청 방법 정리"
            if lead_alias
            else f"{base_name} 자격 기준부터 접수 절차까지 핵심 정리"
        )
    else:
        t_qa = f"{amount_highlight}, {base_name} 자격 조건과 신청 방법"
        t_step = f"{base_name} 온라인 신청 방법과 자격 기준 ({amount_highlight})"
        t_brief = (
            f"{lead_alias} ({base_name}) {amount_highlight} · 신청 순서 정리"
            if lead_alias
            else f"{base_name} 자격 요건부터 {amount_highlight} 지급 기준 정리"
        )

    t_check = (
        f"{base_name} 신청 기간 놓치지 마세요, 대상 조회부터 접수까지"
        if has_deadline
        else f"놓치기 쉬운 {base_name}, 대상 조회와 온라인 신청 순서"
    )

    ordered_map = {
        "F1_QA": [t_qa, t_brief, t_step],
        "F2_STEP_GUIDE": [t_step, t_brief, t_qa],
        "F3_CHECKLIST": [t_check, t_qa, t_brief],
        "F4_BRIEFING": [t_brief, t_qa, t_step],
        "F5_TIMING_TIP": [t_qa, t_check, t_brief],
    }
    return ordered_map.get(format_id, [t_qa, t_brief, t_step])


def _build_hashtags(
    short_name: str,
    org: str,
    blog_cat: str,
    region_label: str,
    search_aliases: Optional[List[str]] = None,
) -> List[str]:
    """실제 유입 검색어(별칭)를 최우선으로 배치하고 주제·카테고리와 일치하는 태그만 생성"""
    tags: List[str] = []

    def add(raw: str) -> None:
        cleaned = re.sub(r"[^가-힣a-zA-Z0-9]", "", FORBIDDEN_IMG_TOKENS_RE.sub("", raw or ""))
        if len(cleaned) >= 2 and f"#{cleaned}" not in tags:
            tags.append(f"#{cleaned}")

    # 1순위: 실제 검색 유입이 검증된 생활 별칭·롱테일 키워드
    for alias in (search_aliases or []):
        add(alias)

    add(short_name)
    for token in re.split(r"[·/\s]+", short_name):
        if len(token) >= 3:
            add(token)

    for org_part in re.split(r"[·()\s]+", org):
        if len(org_part) >= 3 and org_part not in ("경기도", "전국", "시군"):
            add(org_part)

    if "경기" in region_label:
        add("경기도지원사업")
    elif "서울" in region_label:
        add("서울시지원사업")

    cat_tags = {
        "건강·접종": ["건강정보", "무료검진", "의료비지원", "국민건강보험", "생활건강꿀팁"],
        "폰·행정": ["숨은돈찾기", "환급금조회", "통신비절약", "생활행정꿀팁", "모바일신청"],
        "살림·생활": ["생활비절약", "고정지출줄이기", "교통비환급", "공과금할인", "살림꿀팁"],
        "돈·지원금": ["정부지원금", "지원금신청방법", "복지로", "보조금24", "생활금융정보"],
    }
    for ct in cat_tags.get(blog_cat, cat_tags["돈·지원금"]):
        add(ct)

    return tags[:10]


def _pick_variant(variants: List[str], key: str) -> str:
    idx = int(hashlib.md5(key.encode("utf-8")).hexdigest()[:6], 16) % len(variants)
    return variants[idx]


def _format_para_html(raw_text: str) -> str:
    """평문(또는 **강조**, <b>강조</b> 포함 문자열)을 이중 이스케이프 버그 없이 안전한 HTML(<br> + <strong>)로 변환한다."""
    s = html.unescape(str(raw_text or ""))
    s = re.sub(r"<\s*(?:b|strong)\s*>(.*?)<\s*/\s*(?:b|strong)\s*>", r"**\1**", s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(r"</?[a-zA-Z][^>]*>", "", s)

    out_lines: List[str] = []
    for line in s.splitlines():
        ln = line.strip()
        if not ln:
            continue
        escaped = html.escape(ln, quote=True)
        formatted = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
        formatted = formatted.replace("**", "")
        out_lines.append(formatted)
    return "<br>".join(out_lines)


def _build_domain_guides(
    *,
    short_name: str,
    org: str,
    region_label: str,
    target_text: str,
    benefit_text: str,
    period_text: str,
    blog_cat: str,
    polite_tone: bool,
) -> Dict[str, str]:
    """공고 특성(바우처·환급·적금·검진·통신 등)을 분석해 분량과 실용성을 채워 주는 맞춤형 심층 해설 블록 생성"""
    combined = f"{short_name} {target_text} {benefit_text} {period_text}"
    is_voucher = any(k in combined for k in ["바우처", "이용권", "포인트", "카드", "상품권"])
    is_saving_loan = any(k in combined for k in ["적금", "계좌", "청약", "대출", "이자", "금리", "통장"])
    is_health = blog_cat == "건강·접종"
    is_admin = blog_cat == "폰·행정"
    has_income_rule = any(k in target_text for k in ["소득", "중위", "수급", "차상위", "구간"])
    has_age_rule = any(k in target_text for k in ["세", "청년", "어르신", "아동", "대학"])

    if polite_tone:
        # 1) 자격 디테일 해설
        qual_lines = []
        if has_age_rule:
            qual_lines.append(
                "연령 기준이 적혀 있는 사업은 기본적으로 **공고일(또는 신청일) 기준 만 나이**나 출생연도 구간으로 판정하는 경우가 많아요.\n"
                "생일이 지났는지에 따라 커트라인에서 갈릴 수 있으니 온라인 조회 화면에서 본인 인증으로 정확히 확인해 보는 게 가장 확실하죠."
            )
        else:
            qual_lines.append(
                "별도의 까다로운 나이 제한이 크지 않더라도, 본인 명의 인증이 가능한지나 기본 가입·거주 요건을 충족하는지는 먼저 살펴봐야 해요."
            )
        if has_income_rule:
            qual_lines.append(
                "특히 소득이나 가구 기준(기준 중위소득, 수급·차상위 자격, 건강보험료 산정액 등)이 포함된 제도는 **주민등록등본상 세대원 구성**에 따라 산정 결과가 달라질 수 있거든요.\n"
                "내가 생각한 소득과 공단·국세청에 잡히는 행정상 소득인정액이 다를 때가 많으니 지레 포기하지 말고 모의계산이나 대상자 조회를 꼭 돌려보시는 걸 권해요."
            )
        else:
            qual_lines.append(
                f"이번 **{short_name}**은 거주지({region_label})와 기본 자격 요건 위주로 운영되는 만큼, 조건에 부합한다면 번거로운 소득 증빙 부담 없이 훨씬 수월하게 신청할 수 있다는 게 장점이에요."
            )

        # 2) 혜택·수령 방식 해설
        if is_voucher:
            benefit_detail = (
                "바우처나 포인트·이용권 형태로 지급되는 혜택은 현금 인출 대신 **지정된 온·오프라인 가맹점이나 결제 창구**에서 차감 방식으로 쓰게 돼요.\n"
                "가장 많이 놓치는 부분이 바로 **사용 마감일(유효기간)**인데, 기한 안에 쓰지 않은 잔액은 다음 해로 이월되지 않고 자동 소멸되는 경우가 대부분이라 발급 직후 사용처부터 미리 봐두면 훨씬 알차게 쓸 수 있더라고요."
            )
        elif is_saving_loan:
            benefit_detail = (
                "금융·우대계좌 및 이자 지원 성격의 제도는 신청 접수 후 **자격 심사(보통 2~4주 내외)**를 거쳐 최종 대상자로 확정된 뒤 계좌 개설이나 지원금 지급이 이어지는 구조예요.\n"
                "단순 우대금리뿐 아니라 비과세 혜택이나 정부 매칭금, 이자 환급 조건이 함께 붙어 있는 경우가 많으니 중도 해지 시 불이익이나 유지 조건도 한 번쯤 체크해 두면 든든해요."
            )
        elif is_health:
            benefit_detail = (
                "검진이나 예방접종·의료비 지원은 **사전에 지정 위탁의료기관(병·의원, 보건소, 센터)인지 확인하고 예약 후 방문**하는 게 핵심이에요.\n"
                "같은 동네 병원이라도 해당 국가·지자체 사업 참여 기관으로 등록된 곳에서만 무료 또는 바우처 적용이 가능하니, 방문 전에 공식 사이트에서 내 주변 지정기관 목록을 먼저 검색해 보면 두 번 걸음할 일이 없어요."
            )
        elif is_admin:
            benefit_detail = (
                "통신 요금 감면이나 미환급금·숨은 돈 조회 서비스는 신청 완료 후 **다음 달 요금 고지서에서 자동 차감**되거나, 입력한 **본인 명의 계좌로 영업일 기준 수일 내에 입금**되는 방식으로 처리돼요.\n"
                "조회 자체에는 별도 수수료가 전혀 들지 않으니, 가족분들 몫까지 한 번씩 조회해 보면 생각지 못한 금액을 되찾는 경우가 꽤 많답니다."
            )
        else:
            benefit_detail = (
                "현금 계좌 입금이나 실비 환급, 지역화폐 등으로 지원되는 사업은 접수 마감 후 서류 적격 심사를 거쳐 순차적으로 지급이 이루어져요.\n"
                "신청자 본인과 예금주 명의가 일치하는 정상 입출금 계좌(압류방지통장·청약통장 제외)를 정확히 입력해 두어야 지급 지연을 막을 수 있거든요."
            )

        # 3) 준비물 & 신청 노하우
        prep_detail = (
            "온라인으로 접수할 때는 스마트폰이나 PC에 **간편인증(카카오·네이버·토스·패스·금융인증서 등)** 하나만 준비되어 있으면 로그인부터 본인 확인까지 1~2분이면 충분해요.\n"
            "또한 신청서 작성 단계에서 **'행정정보 공동이용(공공 마이데이터) 사전 동의'** 항목에 체크하면 주민등록등·초본이나 건강보험 관련 기본 서류를 직접 발급받아 사진 찍어 올릴 필요가 없어 훨씬 간편하답니다.\n"
            "다만 가구원 정보나 별도 증빙(영수증, 확인서, 통장 사본 등)을 추가로 요구하는 세부 유형이라면 글자가 흔들리지 않게 선명한 PDF나 원본 이미지로 첨부해야 보완 요청 없이 한 번에 통과돼요."
        )

        # 4) 반려·누락 방지 실전 주의사항 (중복 수혜 · 마감 시간 · 사칭 주의)
        caution_detail = (
            f"마지막으로 **{short_name}** 신청 전에 꼭 짚어볼 부분은 **유사 사업과의 중복 수혜 가능 여부**와 **마감 시간 기준**이에요.\n"
            "중앙정부 사업과 지자체 자체 사업은 성격이 달라도 동일 항목(예: 동일 월 지원금, 동일 목적 바우처)일 때 중복 지급이 제한되는 경우가 종종 있거든요.\n"
            "또한 마감일 날짜만 보고 밤늦게 접속했다가 **오후 6시(18:00) 업무시간 마감**이라 접수가 닫혀 당황하는 사례도 적지 않으니, 가급적 마감 하루이틀 전 낮 시간대에 신청을 마쳐 두시는 게 가장 마음 편해요.\n"
            f"혹시 문자로 출처가 불분명한 단축 URL이 오더라도 절대 누르지 마시고, 반드시 **{org}** 공식 홈페이지나 정부24·복지로 정식 창구를 통해 접속하셔야 개인정보도 안전하게 지킬 수 있답니다."
        )

        # 5) 자주 묻는 질문 3가지
        faq_items = [
            (
                "온라인 신청이 익숙하지 않거나 대리 신청이 필요한 경우는요?",
                f"대부분의 공공·복지 제도는 온라인 창구 외에도 주소지 관할 행정복지센터(주민센터)나 주관 기관({org}) 고객센터를 통해 안내 및 방문 접수를 병행하고 있어요. 어르신이나 미성년 자녀 대상 사업이라면 위임장·신분증·가족관계증명서 지참 시 가족 대리 신청 가능 여부를 고객센터에서 바로 확인해 보실 수 있어요.",
            ),
            (
                "신청 버튼을 누르면 바로 확정되나요, 아니면 별도 심사가 있나요?",
                "온라인 접수 완료는 '신청서 제출' 단계이며, 이후 주관 기관에서 연령·거주지·소득 및 중복 수혜 여부 등 기본 요건을 대조한 뒤 문자(알림톡)나 마이페이지를 통해 최종 선정·발급 안내가 나가요. 서류 보완 요청 문자를 놓치면 반려될 수 있으니 신청 후 일주일 정도는 안내 연락을 꼭 확인해 주세요.",
            ),
            (
                "신청 도중 이사를 하거나 휴대폰 번호·계좌가 바뀌면 어떻게 하나요?",
                "심사 중이거나 정기 지급을 받는 도중에 주민등록 주소지(전입신고)나 연락처, 수령 계좌가 변경되면 지급이 일시 보류될 수 있어요. 변동 사항이 생기면 신청했던 포털의 '신청정보 변경' 메뉴나 전담 콜센터를 통해 즉시 변경 등록을 해두어야 불이익 없이 혜택을 이어갈 수 있습니다.",
            ),
        ]
    else:
        # 단정한 안내체 버전 (F2_STEP_GUIDE, F4_BRIEFING 용)
        qual_lines = []
        if has_age_rule:
            qual_lines.append(
                "연령 요건이 명시된 사업은 공고 기준일(또는 신청일)의 만 나이 및 출생연도 구간을 기준으로 적격 여부를 엄격히 판단합니다.\n"
                "생년월일 경계선에 해당하는 경우 개인별 해석과 전산 판정이 다를 수 있으므로, 본인 명의 인증을 통해 조회 화면에서 대상 포함 여부를 먼저 점검해 보시는 것이 가장 정확합니다."
            )
        else:
            qual_lines.append(
                "별도의 좁은 연령 제한 없이 폭넓게 열려 있는 제도이나, 기본 가입 자격과 본인 명의 확인 요건이 충족되는지 사전 점검이 필요합니다.\n"
                "가구 단위로 적용되는 사업인지 개인 단위로 신청하는 사업인지에 따라서도 신청 주체가 달라질 수 있으므로 공고 세부 기준을 함께 살펴보시기 바랍니다."
            )
        if has_income_rule:
            qual_lines.append(
                "소득·재산이나 가구원 기준이 반영되는 제도는 주민등록등본상 세대 구성과 건강보험료 부과 기준, 공적 자료상 소득인정액에 따라 판정 결과가 달라질 수 있습니다.\n"
                "체감 소득만으로 미리 단정하기보다 공식 포털의 모의계산 또는 대상자 자격 조회 기능을 활용해 실제 해당 여부를 직접 확인해 보시는 것을 권장합니다."
            )
        else:
            qual_lines.append(
                f"본 제도는 {region_label} 범위 내에서 기본 대상 요건 중심으로 운영되므로, 해당 조건에 부합한다면 복잡한 소득 증빙 서류 부담 없이 비교적 수월하게 신청 절차를 진행할 수 있습니다."
            )

        if is_voucher:
            benefit_detail = (
                "바우처·포인트 및 이용권 형태의 지원금은 현금 인출이 아닌 지정 가맹점 및 등록 사용처에서 결제 시 차감되는 방식으로 운영됩니다.\n"
                "특히 사업 연도 내 사용 기한이 지나면 미사용 잔액이 다음 해로 이월되지 않고 자동 소멸되는 경우가 대부분이므로, 발급 완료 직후 온·오프라인 사용 가능 매장을 미리 파악해 두는 것이 유리합니다."
            )
        elif is_saving_loan:
            benefit_detail = (
                "정책 금융·우대 계좌 및 이자 지원 사업은 온라인 신청 후 자격 검증 절차(통상 2~4주 소요)를 거쳐 계좌 개설 안내 또는 지원금 정산이 순차적으로 진행됩니다.\n"
                "약정 유지 기간이나 우대금리 달성 조건, 타 정책금융 상품과의 중복 가입 가능 여부를 공고문에서 함께 확인해 두면 중도 불이익 없이 안정적으로 혜택을 유지할 수 있습니다."
            )
        elif is_health:
            benefit_detail = (
                "건강검진·예방접종 및 의료 바우처는 반드시 사업 참여 지정 의료기관(위탁 병·의원, 보건소 등)을 사전 확인한 뒤 방문해야 무료 또는 감면 혜택이 정상 적용됩니다.\n"
                "연말이나 절기 마감 무렵에는 수검자·접종자가 몰려 예약 대기가 길어질 수 있으므로 공식 홈페이지에서 거주지 인근 지정 기관을 검색해 사전 예약 후 방문하시기 바랍니다."
            )
        elif is_admin:
            benefit_detail = (
                "통신비 감면 및 미환급금·휴면 자산 조회 제도는 신청 완료 후 다음 달 청구 요금에서 자동 차감되거나, 지정한 본인 명의 계좌로 별도 수수료 없이 환급 처리됩니다.\n"
                "대행 수수료를 요구하지 않는 공식 공공·협회 운영 서비스이므로 유사 유료 안내 광고에 주의하시고 반드시 정식 온라인 창구를 이용하시기 바랍니다."
            )
        else:
            benefit_detail = (
                "실비 환급·현금 지급 및 지역화폐 형태의 지원금은 접수 마감 후 구비 요건 심사를 거쳐 본인 명의 계좌 또는 카드로 순차 지급됩니다.\n"
                "입금 계좌 오기입이나 해지·압류방지·거래중지 계좌 등록 시 지급이 보류될 수 있으므로 현재 정상 입출금이 가능한 신청자 본인 명의 계좌를 정확히 입력해야 합니다."
            )

        prep_detail = (
            "온라인 신청 시에는 스마트폰 또는 PC에서 간편인증(카카오·네이버·토스·패스 등 민간인증서)이나 공동·금융인증서를 미리 준비하면 본인 확인 시간을 크게 줄일 수 있습니다.\n"
            "신청서 작성 과정에서 '행정정보 공동이용(공공 마이데이터) 사전 동의'를 선택하면 주민등록등·초본이나 건강보험 자격 확인 등 행정기관 간 연계 가능한 서류는 별도 제출이 생략되어 절차가 한결 간소화됩니다.\n"
            "별도 첨부 서류가 필요한 유형에 해당할 경우 최근 1~3개월 이내 발급분 여부와 식별번호 표기 기준을 확인해 글자가 선명하게 보이는 PDF 또는 원본 이미지로 업로드하시기 바랍니다."
        )

        caution_detail = (
            f"**'{short_name}'** 접수 시 유의해야 할 대표적인 항목은 **타 유사 사업과의 중복 수혜 제한 여부**와 **마감일 접수 종료 시각**입니다.\n"
            "정부 부처 및 지자체 사업 중 동일 목적의 현금·바우처 지원을 이미 받고 있는 경우 중복 지원이 제한되거나 차액만 지원될 수 있으므로 신청 화면의 유의사항 안내를 함께 점검해야 합니다.\n"
            "아울러 상당수 공공 포털은 마감일 자정(24:00)이 아닌 **마감일 오후 6시(18:00)**에 접수를 마감하며 마감 직전에는 접속 지연이 빈번하므로 최소 1~2일 여유를 두고 제출을 완료하는 것이 안전합니다.\n"
            f"출처가 불분명한 문자 링크를 통한 스미싱 피해를 예방하기 위해 반드시 **{org}** 공식 안내 페이지나 정부 공식 포털을 통해 접속하시기 바랍니다."
        )

        faq_items = [
            (
                "온라인 접수가 어려운 경우 오프라인 방문 신청도 가능한가요?",
                f"주관 기관({org}) 운영 지침에 따라 온라인 접수 외에 주소지 관할 읍·면·동 행정복지센터 방문 접수 또는 전담 콜센터 안내를 병행하는 경우가 많습니다. 대리인 방문 시에는 신분증과 위임 서류 지참 여부를 사전 확인 후 방문하시기 바랍니다.",
            ),
            (
                "신청서 제출 후 심사 결과와 지급 일정은 어디서 확인하나요?",
                "접수가 정상 완료되면 신청 포털 내 '마이페이지(신청내역 조회)' 또는 알림톡·문자를 통해 심사 진행 단계, 서류 보완 요청 여부, 최종 지급 일정을 실시간으로 확인하실 수 있습니다.",
            ),
            (
                "신청 이후 주소지 이전이나 계좌·연락처 변경이 생기면 어떻게 해야 하나요?",
                "심사 기간 또는 분할 지급 기간 중 타 시·군·구 전출입이나 수령 계좌·연락처 변경이 발생하면 지급 지연 사유가 될 수 있으므로, 온라인 신청내역 수정 메뉴나 주관 기관 담당 부서에 변경 사항을 즉시 반영해 두는 것이 안전합니다.",
            ),
        ]

    return {
        "qual_deep": "\n\n".join(qual_lines),
        "benefit_deep": benefit_detail,
        "prep_deep": prep_detail,
        "caution_deep": caution_detail,
        "faq1_q": faq_items[0][0],
        "faq1_a": faq_items[0][1],
        "faq2_q": faq_items[1][0],
        "faq2_a": faq_items[1][1],
        "faq3_q": faq_items[2][0],
        "faq3_a": faq_items[2][1],
    }


def _try_gemini_custom_sections(
    *,
    format_id: str,
    short_name: str,
    org: str,
    region_label: str,
    target_text: str,
    benefit_text: str,
    period_text: str,
    blog_cat: str,
) -> Optional[Dict[str, str]]:
    """GEMINI_API_KEY 설정 시 매번 새로운 한국어 블로거 문장으로 심층 문단을 생성(실패·미설정 시 None 폴백)"""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    tone_desc = (
        "친근하고 자연스러운 한국어 해요체(~해요, ~거든요, ~더라고요, ~죠를 골고루 섞음)"
        if format_id in ("F1_QA", "F3_CHECKLIST", "F5_TIMING_TIP")
        else "단정하고 읽기 편한 한국어 정보 블로거 문체(~합니다, ~해보세요, ~유리합니다)"
    )
    prompt = (
        f"한국 네이버 생활정보 블로그 '밍팁 노트'({blog_cat}) 원고의 심층 해설 문단을 작성해 주세요.\n"
        f"- 문체: {tone_desc}. '안녕하세요', '이 글에서는', '저라면 ~할 것 같아요', 이모지 남발, 지어낸 1인칭 경험담 절대 금지.\n"
        f"- HTML 태그(<b> 등)는 쓰지 말고 순수 한국어 문장으로만 작성하세요.\n"
        f"- 제공된 사실 밖의 숫자·금액·마감일은 절대 추측하거나 날조하지 마세요.\n"
        f"- 제도명: {short_name}\n"
        f"- 주관기관/지역: {org} / {region_label}\n"
        f"- 지원대상: {target_text}\n"
        f"- 지원내용: {benefit_text}\n"
        f"- 신청기간: {period_text}\n\n"
        "독자가 읽었을 때 내용이 알차고 충분하다고 느끼도록 각 항목을 3~4문장(항목당 160~240자 내외, 의미 단위 줄바꿈 \\n 포함)으로 풍성하게 작성해 아래 JSON 키 5개로만 반환하세요:\n"
        '{"intro": "도입 공감 및 제도 핵심 소개", '
        '"target_comment": "지원대상·연령·거주지·소득 요건 확인 시 실전 체크 포인트", '
        '"benefit_comment": "혜택 내용·지급방식·사용기한 관련 실용 조언", '
        '"prep_comment": "온라인 본인인증·마이데이터 서류 간소화 및 반려 방지 팁", '
        '"closing": "마무리 요약 및 신청 독려 인사"}'
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    try:
        resp = requests.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.7},
            },
            timeout=25,
        )
        resp.raise_for_status()
        cand_txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(cand_txt)
        req_keys = ("intro", "target_comment", "benefit_comment", "prep_comment", "closing")
        if all(isinstance(parsed.get(k), str) and len(parsed[k].strip()) >= 40 for k in req_keys):
            return {k: parsed[k].strip() for k in req_keys}
    except Exception as exc:
        print(f"[INFO] Gemini 심층 문장 생성 생략/폴백 ({exc})")
    return None


def _render_body_by_format(
    *,
    format_id: str,
    short_name: str,
    raw_title: str,
    org: str,
    region_label: str,
    target_text: str,
    benefit_text: str,
    period_text: str,
    detail_url: str,
    apply_url: str,
    blog_cat: str,
    thumb_b64: str,
    info_b64: str,
    hashtag_str: str,
    today_str: str,
    ai_sections: Optional[Dict[str, str]] = None,
    search_aliases: Optional[List[str]] = None,
) -> str:
    """5가지 서로 다른 글 뼈대·문체·표 배치로 충실한 분량(공백 제외 1,600~2,300자 수준)의 본문을 생성한다."""
    esc = lambda s: html.escape(str(s or ""), quote=True)
    nl2br = _format_para_html
    vkey = f"{today_str}:{short_name}:{blog_cat}"
    is_polite = format_id in ("F1_QA", "F3_CHECKLIST", "F5_TIMING_TIP")

    guides = _build_domain_guides(
        short_name=short_name,
        org=org,
        region_label=region_label,
        target_text=target_text,
        benefit_text=benefit_text,
        period_text=period_text,
        blog_cat=blog_cat,
        polite_tone=is_polite,
    )

    cat_intros_polite = {
        "건강·접종": [
            f"일상이 바쁘다 보면 국가나 지자체에서 무료로 지원해 주는 건강검진·의료 혜택을 깜빡 넘기기 쉬워요.\n막상 시기가 지나고 나면 자비로 비용을 내야 하거나 다음 순서까지 한참 기다려야 해서 아쉽더라고요.\n이번에 자세히 살펴볼 **{short_name}** 역시 대상자임에도 안내를 못 보고 지나치는 분들이 꽤 많은 알짜 제도예요.",
            f"병원비나 예방접종·건강관리 비용은 미리 지원 제도를 알아두는 것만으로도 가계 부담이 확 줄어들죠.\n특히 **{org}**에서 운영하는 **{short_name}**은 조건만 맞으면 절차가 생각보다 간단해서 미리 챙겨두기 좋거든요.\n누가 받을 수 있고 어떻게 신청하면 되는지 핵심부터 실전 팁까지 차근차근 정리해 볼게요.",
        ],
        "폰·행정": [
            f"스마트폰이나 PC로 몇 분만 시간을 내서 조회해 봐도 매달 나가는 통신비를 아끼거나 잠자고 있던 환급금을 되찾을 수 있어요.\n별도 서류를 떼러 관공서나 창구에 갈 필요 없이 비대면 인증 한 번이면 끝나는 제도가 생각보다 많거든요.\n그중에서도 활용도가 높은 **{short_name}** 대상 기준과 조회·신청 순서를 자세히 풀어볼게요.",
            f"한 번 알아두면 본인뿐 아니라 부모님이나 가족분들 몫까지 알뜰하게 챙겨드릴 수 있는 생활 행정·통신 제도가 있죠.\n바로 **{org}** 기준의 **{short_name}**인데, 몰라서 그냥 지나치기엔 혜택이 꽤 쏠쏠하더라고요.\n신청 조건부터 실수 없이 처리하는 방법까지 하나씩 짚어보겠습니다.",
        ],
        "살림·생활": [
            f"매달 고정으로 빠져나가는 교통비나 전기·가스 공과금, 장바구니 지출은 한 번만 환급·할인 제도를 연결해 두면 일 년 내내 체감이 크더라고요.\n한 달 단위로 보면 소소해 보여도 몇 달만 쌓이면 꽤 묵직한 생활비 방어 수단이 되어주죠.\n실생활에서 바로 체감하기 좋은 **{short_name}** 자격 조건과 신청 노하우를 알기 쉽게 모았습니다.",
            f"생활비 절약은 무작정 아껴 쓰는 것보다 내가 받을 수 있는 공공 환급·바우처 제도를 제때 등록하는 데서 시작되죠.\n특히 **{short_name}**은 신청 절차를 한 번만 익혀두면 어렵지 않게 혜택을 챙길 수 있거든요.\n지원 범위부터 놓치기 쉬운 사용 주의사항까지 꼼꼼히 살펴볼게요.",
        ],
        "돈·지원금": [
            f"충분히 신청 자격을 갖추고 있는데도 공고문이 복잡해 보이거나 접수 시기를 놓쳐서 혜택을 못 받는 경우가 매년 적지 않아요.\n막상 핵심 요건인 연령·거주지·소득 기준 세 가지만 내 상황과 맞춰 보면 해당 여부가 금방 가려지거든요.\n오늘은 **{short_name}** 지원 조건부터 실제 수령 혜택, 온라인 신청 절차까지 빈틈없이 정리해 볼게요.",
            f"정부나 지자체 지원사업은 아는 만큼 내 통장과 생활비에 직접적인 보탬이 되는 든든한 제도예요.\n그중에서도 **{org}**에서 운영하는 **{short_name}**은 대상 요건에 해당한다면 꼭 챙겨두어야 할 대표적인 지원책이죠.\n처음 찾아보시는 분들도 헷갈리지 않도록 자격 체크부터 접수 요령까지 자세히 풀어드릴게요.",
        ],
    }

    cat_intros_formal = {
        "건강·접종": [
            f"시기만 정확히 맞춰 챙겨도 본인 부담 의료비와 건강관리 비용을 크게 덜 수 있는 대표적인 보건 지원 제도가 바로 **'{short_name}'**입니다.\n대상자에 해당하더라도 지정 위탁기관 여부나 접종·검진 권장 시기를 미리 확인하지 않으면 혜택을 놓치기 쉽습니다.\n주관 기관인 {org} 안내 기준에 맞춰 지원 대상 요건과 지정기관 이용 방법, 사전 확인 사항을 체계적으로 정리합니다.",
        ],
        "폰·행정": [
            f"복잡한 종이 서류 발급이나 창구 방문 없이 온라인 본인 인증만으로 간편하게 조회하고 신청할 수 있는 **'{short_name}'** 상세 가이드입니다.\n한 번만 대상 여부를 조회해 두면 고정 통신비를 줄이거나 미수령 환급금을 수수료 없이 되찾을 수 있어 실생활 활용도가 높습니다.\n{org} 운영 기준에 따른 적용 대상과 단계별 신청 절차, 이용 시 유의사항을 순서대로 살펴보겠습니다.",
        ],
        "살림·생활": [
            f"매월 반복되는 가계 고정 지출과 생활비 부담을 실질적으로 완화해 주는 **'{short_name}'** 핵심 안내입니다.\n공공 환급·바우처 제도는 사전 등록 시점부터 혜택이 산정되는 경우가 많아 자격을 충족할 때 빠르게 신청해 두는 것이 유리합니다.\n지원 대상 기준부터 혜택 적용 방식, 온라인 등록 절차와 실전 체크 포인트까지 빠짐없이 정리해 드립니다.",
        ],
        "돈·지원금": [
            f"자격 요건에 부합한다면 신청 기한 내에 반드시 확인해 두어야 할 **'{short_name}'** 집중 정리입니다.\n공고문 분량이 길어 보여도 핵심 판정 기준인 연령·거주지·가구 요건만 순서대로 점검하면 수혜 가능 여부를 어렵지 않게 가늠할 수 있습니다.\n{org}({region_label}) 기준 수혜 자격, 세부 지원 혜택, 온라인 접수 절차와 반려 방지 체크리스트를 단계별로 안내합니다.",
        ],
    }

    clean_alt_1 = f"{esc(short_name)} 핵심 안내 카드"
    clean_alt_2 = f"{esc(short_name)} 신청 자격 및 혜택 요약표"

    thumb_block = (
        f'<p style="text-align:center; margin:0 0 24px 0;">'
        f'<img src="data:image/png;base64,{thumb_b64}" alt="{clean_alt_1}" '
        f'style="max-width:100%; width:640px; height:auto; border-radius:14px; border:1px solid #e2e8f0;">'
        f"</p>"
    )
    info_block = (
        f'<p style="text-align:center; margin:24px 0 28px 0;">'
        f'<img src="data:image/png;base64,{info_b64}" alt="{clean_alt_2}" '
        f'style="max-width:100%; width:680px; height:auto; border-radius:14px; border:1px solid #e2e8f0;">'
        f"</p>"
    )

    primary_link = apply_url or detail_url
    secondary_tr = (
        f'<tr><td style="width:26%; background-color:#f8fafc; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">상세 공고</td>'
        f'<td style="padding:11px 14px; border:1px solid #cbd5e1;"><a href="{esc(detail_url)}" target="_blank" style="color:#475569; text-decoration:underline;">주관 기관 안내 페이지 보기</a></td></tr>'
        if detail_url and detail_url != primary_link
        else ""
    )
    link_card = f"""
    <table style="width:100%; border-collapse:collapse; margin:22px 0; font-size:15px;">
      <tbody>
        <tr><td colspan="2" style="background-color:#1e293b; color:#ffffff; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">공식 안내 및 온라인 신청 창구</td></tr>
        <tr><td style="width:26%; background-color:#f8fafc; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">주관 기관</td><td style="padding:11px 14px; border:1px solid #cbd5e1;">{esc(org)} ({esc(region_label)})</td></tr>
        {secondary_tr}
        <tr><td style="width:26%; background-color:#f8fafc; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">신청 창구</td><td style="padding:11px 14px; border:1px solid #cbd5e1;"><a href="{esc(primary_link)}" target="_blank" style="color:#2563eb; font-weight:bold;">공식 홈페이지 바로가기</a></td></tr>
      </tbody>
    </table>
    """

    intro_html = nl2br(ai_sections["intro"]) if ai_sections else nl2br(
        _pick_variant(
            (cat_intros_polite if is_polite else cat_intros_formal).get(
                blog_cat, (cat_intros_polite if is_polite else cat_intros_formal)["돈·지원금"]
            ),
            vkey + ":" + format_id,
        )
    )
    # 실제 검색 유입 별칭이 도입부에 없으면 자연스럽게 1문장 녹여내어 검색 매칭률 강화
    alias_mentions = [
        a.strip()
        for a in (search_aliases or [])
        if a and a.strip() and a.strip() not in intro_html and a.strip() not in short_name
    ][:2]
    if alias_mentions:
        quoted = " · ".join(f"<strong>'{esc(a)}'</strong>" for a in alias_mentions)
        alias_line = (
            f"실제 검색할 때는 흔히 {quoted} 등으로 많이 찾아보시는 내용이에요."
            if is_polite
            else f"실제 검색 시에는 흔히 {quoted} 등으로 많이 조회되는 핵심 정보입니다."
        )
        intro_html = f"{intro_html}<br>{alias_line}"
    t_comm_html = nl2br(ai_sections["target_comment"]) if ai_sections else nl2br(guides["qual_deep"])
    b_comm_html = nl2br(ai_sections["benefit_comment"]) if ai_sections else nl2br(guides["benefit_deep"])
    p_comm_html = nl2br(ai_sections["prep_comment"]) if ai_sections else nl2br(guides["prep_deep"])
    c_comm_html = nl2br(guides["caution_deep"])
    faq1_q, faq1_a = esc(guides["faq1_q"]), nl2br(guides["faq1_a"])
    faq2_q, faq2_a = esc(guides["faq2_q"]), nl2br(guides["faq2_a"])
    faq3_q, faq3_a = esc(guides["faq3_q"]), nl2br(guides["faq3_a"])

    # -------------------- F1: Q&A 심층 문답형 (해요체)
    if format_id == "F1_QA":
        closing_html = (
            nl2br(ai_sections["closing"])
            if ai_sections
            else nl2br(
                f"신청 일정이 **{period_text}** 기준으로 운영되고 있으니 나중에 해야지 하고 미루기보다 오늘 바로 대상 여부부터 가볍게 조회해 보세요.\n"
                f"조건이 맞는데도 기간을 넘겨서 놓치는 일이 가장 아까운 만큼, 해당되시는 분들은 꼭 알뜰하게 챙기시길 바랄게요!"
            )
        )
        return f"""
    {thumb_block}
    <p style="font-size:16px; line-height:1.9;">{intro_html}</p>
    <br>
    <h3 style="font-size:19px; color:#1e293b; border-bottom:2px solid #3b82f6; padding-bottom:8px;">Q1. 누가 신청할 수 있나요? (지원 자격과 세부 기준)</h3>
    <table style="width:100%; border-collapse:collapse; margin:14px 0; font-size:15px;">
      <tbody>
        <tr><td style="width:26%; background-color:#eff6ff; padding:11px 14px; border:1px solid #bfdbfe; font-weight:bold;">핵심 지원 대상</td><td style="padding:11px 14px; border:1px solid #bfdbfe;"><strong>{esc(target_text)}</strong></td></tr>
        <tr><td style="background-color:#eff6ff; padding:11px 14px; border:1px solid #bfdbfe; font-weight:bold;">적용 지역</td><td style="padding:11px 14px; border:1px solid #bfdbfe;">{esc(region_label)}</td></tr>
        <tr><td style="background-color:#eff6ff; padding:11px 14px; border:1px solid #bfdbfe; font-weight:bold;">주관 기관</td><td style="padding:11px 14px; border:1px solid #bfdbfe;">{esc(org)}</td></tr>
      </tbody>
    </table>
    <p style="font-size:16px; line-height:1.9;">{t_comm_html}</p>
    {info_block}
    <h3 style="font-size:19px; color:#1e293b; border-bottom:2px solid #3b82f6; padding-bottom:8px;">Q2. 어떤 혜택을 얼마나 받게 되나요?</h3>
    <p style="font-size:16px; line-height:1.9;">자격 요건을 충족해 대상자로 확인되면 받을 수 있는 핵심 지원 내용은 아래와 같아요.</p>
    <table style="width:100%; border-collapse:collapse; margin:14px 0; font-size:15px;">
      <tbody>
        <tr><td style="width:26%; background-color:#ecfdf5; padding:12px 14px; border:1px solid #a7f3d0; font-weight:bold;">핵심 지원 혜택</td><td style="padding:12px 14px; border:1px solid #a7f3d0;"><strong>{esc(benefit_text)}</strong></td></tr>
      </tbody>
    </table>
    <p style="font-size:16px; line-height:1.9;">{b_comm_html}</p>
    <br>
    <h3 style="font-size:19px; color:#1e293b; border-bottom:2px solid #3b82f6; padding-bottom:8px;">Q3. 온라인 신청 방법과 미리 챙길 준비물은요?</h3>
    <p style="font-size:16px; line-height:1.9;">
      공식 안내된 신청 기간은 <strong>{esc(period_text)}</strong>이에요.<br>
      방문 대기 없이 스마트폰이나 PC로 공식 접수 페이지에 접속해 비대면으로 신청할 수 있습니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{p_comm_html}</p>
    {link_card}
    <h3 style="font-size:19px; color:#1e293b; border-bottom:2px solid #3b82f6; padding-bottom:8px;">Q4. 중복 수혜와 마감 시간 등 주의할 점은 없나요?</h3>
    <p style="font-size:16px; line-height:1.9;">{c_comm_html}</p>
    <br>
    <h3 style="font-size:19px; color:#1e293b; border-bottom:2px solid #3b82f6; padding-bottom:8px;">Q5. 신청 전에 자주 헷갈리는 질문 모음</h3>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq1_q}</strong><br>{faq1_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq2_q}</strong><br>{faq2_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq3_q}</strong><br>{faq3_a}
    </p>
    <br>
    <p style="font-size:16px; line-height:1.9;">{closing_html}</p>
    <br>
    <p style="font-size:14px; color:#64748b;">{esc(hashtag_str)}</p>
"""

    # -------------------- F2: 단계별 실전 매뉴얼형 (안내체)
    if format_id == "F2_STEP_GUIDE":
        closing_html = (
            nl2br(ai_sections["closing"])
            if ai_sections
            else nl2br(
                f"이상으로 **{short_name}**의 자격 요건과 혜택 범위, 온라인 접수 절차를 단계별로 살펴보았습니다.\n"
                "예산 한도가 정해진 사업은 마감일 이전이라도 조기 종료될 수 있으므로, 조건에 해당한다면 일정에 여유를 두고 신청을 완료하시기 바랍니다."
            )
        )
        return f"""
    {thumb_block}
    <p style="font-size:16px; line-height:1.9;">{intro_html}</p>
    <table style="width:100%; border-collapse:collapse; margin:22px 0; font-size:15px;">
      <tbody>
        <tr><td style="width:26%; background:#1e293b; color:#fff; padding:12px 14px; border:1px solid #cbd5e1; font-weight:bold;">제도 명칭</td><td style="padding:12px 14px; border:1px solid #cbd5e1;"><strong>{esc(raw_title)}</strong></td></tr>
        <tr><td style="background:#f8fafc; padding:12px 14px; border:1px solid #cbd5e1; font-weight:bold;">주관 / 지역</td><td style="padding:12px 14px; border:1px solid #cbd5e1;">{esc(org)} ({esc(region_label)})</td></tr>
        <tr><td style="background:#f8fafc; padding:12px 14px; border:1px solid #cbd5e1; font-weight:bold;">지원 대상</td><td style="padding:12px 14px; border:1px solid #cbd5e1;">{esc(target_text)}</td></tr>
        <tr><td style="background:#f8fafc; padding:12px 14px; border:1px solid #cbd5e1; font-weight:bold;">신청 일정</td><td style="padding:12px 14px; border:1px solid #cbd5e1;"><strong>{esc(period_text)}</strong></td></tr>
      </tbody>
    </table>
    <br>
    <h3 style="font-size:20px; color:#0f172a; border-left:5px solid #2563eb; padding-left:12px;">STEP 1. 지원 대상 및 세부 자격 점검</h3>
    <p style="font-size:16px; line-height:1.9;">
      가장 먼저 본인이 수혜 요건에 부합하는지 확인합니다.<br>
      공식 공고상 지원 대상은 <strong>{esc(target_text)}</strong>입니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{t_comm_html}</p>
    <br>
    <h3 style="font-size:20px; color:#0f172a; border-left:5px solid #2563eb; padding-left:12px;">STEP 2. 지원 혜택 및 지급·사용 기준 확인</h3>
    <p style="font-size:16px; line-height:1.9;">
      요건 충족 시 제공되는 핵심 혜택은 <strong>{esc(benefit_text)}</strong>입니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{b_comm_html}</p>
    {info_block}
    <h3 style="font-size:20px; color:#0f172a; border-left:5px solid #2563eb; padding-left:12px;">STEP 3. 온라인 접수 절차 및 서류 간소화 요령</h3>
    <p style="font-size:16px; line-height:1.9;">
      <strong>1단계 :</strong> 공식 접수 홈페이지 접속 후 간편인증 또는 공동·금융인증서 로그인<br>
      <strong>2단계 :</strong> 대상자 자격 조회 및 신청 정보(연락처·수령 방식 등) 입력<br>
      <strong>3단계 :</strong> 행정정보 공동이용 사전 동의 체크 및 추가 증빙 해당 여부 확인 후 제출 완료
    </p>
    <p style="font-size:16px; line-height:1.9;">{p_comm_html}</p>
    {link_card}
    <h3 style="font-size:20px; color:#0f172a; border-left:5px solid #2563eb; padding-left:12px;">STEP 4. 중복 수혜 및 마감 시각 유의사항</h3>
    <p style="font-size:16px; line-height:1.9;">{c_comm_html}</p>
    <br>
    <h3 style="font-size:20px; color:#0f172a; border-left:5px solid #2563eb; padding-left:12px;">STEP 5. 자주 묻는 질문(FAQ) 점검</h3>
    <p style="font-size:16px; line-height:1.9;">
      <strong>1) {faq1_q}</strong><br>{faq1_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>2) {faq2_q}</strong><br>{faq2_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>3) {faq3_q}</strong><br>{faq3_a}
    </p>
    <br>
    <p style="font-size:16px; line-height:1.9;">{closing_html}</p>
    <br>
    <p style="font-size:14px; color:#64748b;">{esc(hashtag_str)}</p>
"""

    # -------------------- F3: 자가진단 체크리스트형 (부드러운 에세이체)
    if format_id == "F3_CHECKLIST":
        closing_html = (
            nl2br(ai_sections["closing"])
            if ai_sections
            else nl2br(
                f"지금까지 **{short_name}** 자가진단 체크포인트부터 신청 순서까지 꼼꼼하게 짚어봤어요.\n"
                "본인은 물론이고 주변 가족이나 지인 중에서도 해당될 만한 분이 있다면 늦기 전에 함께 공유해 보셔도 좋겠습니다!"
            )
        )
        return f"""
    {thumb_block}
    <p style="font-size:16px; line-height:1.9;">{intro_html}</p>
    <table style="width:100%; border-collapse:collapse; margin:22px 0; font-size:15px;">
      <tbody>
        <tr><td colspan="2" style="background-color:#fef3c7; color:#78350f; padding:11px 14px; border:1px solid #fcd34d; font-weight:bold;">신청 전 3초 자가진단 체크리스트</td></tr>
        <tr><td style="width:26%; background-color:#fffbeb; padding:11px 14px; border:1px solid #fcd34d; font-weight:bold;">✔ 대상 조건</td><td style="padding:11px 14px; border:1px solid #fcd34d;">{esc(target_text)}</td></tr>
        <tr><td style="background-color:#fffbeb; padding:11px 14px; border:1px solid #fcd34d; font-weight:bold;">✔ 적용 지역</td><td style="padding:11px 14px; border:1px solid #fcd34d;">{esc(region_label)} ({esc(org)})</td></tr>
        <tr><td style="background-color:#fffbeb; padding:11px 14px; border:1px solid #fcd34d; font-weight:bold;">✔ 접수 일정</td><td style="padding:11px 14px; border:1px solid #fcd34d;"><strong>{esc(period_text)}</strong></td></tr>
      </tbody>
    </table>
    <h3 style="font-size:19px; color:#7c2d12; border-left:5px solid #ea580c; padding-left:12px;">내 조건이 맞는지 어떻게 따져보면 좋을까요?</h3>
    <p style="font-size:16px; line-height:1.9;">{t_comm_html}</p>
    <br>
    <h3 style="font-size:19px; color:#7c2d12; border-left:5px solid #ea580c; padding-left:12px;">실제로 받게 되는 혜택과 알차게 쓰는 법</h3>
    <p style="font-size:16px; line-height:1.9;">
      <strong>{esc(short_name)}</strong>의 핵심 지원 내용은 <strong>{esc(benefit_text)}</strong>이에요.
    </p>
    <p style="font-size:16px; line-height:1.9;">{b_comm_html}</p>
    {info_block}
    <h3 style="font-size:19px; color:#7c2d12; border-left:5px solid #ea580c; padding-left:12px;">서류 실수 없이 한 번에 신청하는 노하우</h3>
    <p style="font-size:16px; line-height:1.9;">
      주관 기관인 <strong>{esc(org)}</strong> 온라인 접수 창구를 이용하면 집에서도 편하게 신청을 마칠 수 있어요.<br>
      신청 기간은 <strong>{esc(period_text)}</strong>이니 마감 직전 혼잡한 시간대는 피하시는 걸 추천합니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{p_comm_html}</p>
    {link_card}
    <h3 style="font-size:19px; color:#7c2d12; border-left:5px solid #ea580c; padding-left:12px;">신청 전 놓치기 쉬운 주의사항 &amp; FAQ</h3>
    <p style="font-size:16px; line-height:1.9;">{c_comm_html}</p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>Q. {faq1_q}</strong><br>{faq1_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>Q. {faq2_q}</strong><br>{faq2_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>Q. {faq3_q}</strong><br>{faq3_a}
    </p>
    <br>
    <p style="font-size:16px; line-height:1.9;">{closing_html}</p>
    <br>
    <p style="font-size:14px; color:#64748b;">{esc(hashtag_str)}</p>
"""

    # -------------------- F4: 핵심 해부 브리핑형 (단정한 노트체)
    if format_id == "F4_BRIEFING":
        closing_html = (
            nl2br(ai_sections["closing"])
            if ai_sections
            else nl2br(
                f"지금까지 **'{short_name}'**의 지원 대상, 혜택 구조, 온라인 신청 방법과 주의사항을 종합해 정리해 드렸습니다.\n"
                "자격 요건에 부합하는 분들은 안내된 신청 일정을 확인하셔서 빠짐없이 혜택을 챙겨보시기 바랍니다."
            )
        )
        return f"""
    {thumb_block}
    <table style="width:100%; border-collapse:collapse; margin:0 0 22px 0; font-size:15px;">
      <tbody>
        <tr><td colspan="2" style="background-color:#1e293b; color:#ffffff; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">핵심 3줄 요약 노트</td></tr>
        <tr><td style="width:26%; background-color:#f8fafc; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">1. 지원 대상</td><td style="padding:11px 14px; border:1px solid #cbd5e1;">{esc(target_text)} ({esc(region_label)})</td></tr>
        <tr><td style="background-color:#f8fafc; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">2. 핵심 혜택</td><td style="padding:11px 14px; border:1px solid #cbd5e1;"><strong>{esc(benefit_text)}</strong></td></tr>
        <tr><td style="background-color:#f8fafc; padding:11px 14px; border:1px solid #cbd5e1; font-weight:bold;">3. 신청 일정</td><td style="padding:11px 14px; border:1px solid #cbd5e1;">{esc(period_text)}</td></tr>
      </tbody>
    </table>
    <p style="font-size:16px; line-height:1.9;">{intro_html}</p>
    <br>
    <h3 style="font-size:19px; color:#0f172a;">1) 수혜 자격 및 세부 판정 기준</h3>
    <p style="font-size:16px; line-height:1.9;">
      본 제도는 <strong>{esc(org)}</strong> 주관({esc(region_label)} 범위)으로 운영되며, 기본 신청 대상은 <strong>{esc(target_text)}</strong>입니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{t_comm_html}</p>
    <hr style="border:0; border-top:1px solid #e2e8f0; margin:24px 0;">
    <h3 style="font-size:19px; color:#0f172a;">2) 지원 규모 및 지급·활용 방식</h3>
    <p style="font-size:16px; line-height:1.9;">
      대상자로 선정될 경우 <strong>{esc(benefit_text)}</strong> 혜택이 제공됩니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{b_comm_html}</p>
    {info_block}
    <h3 style="font-size:19px; color:#0f172a;">3) 접수 일정 및 비대면 신청 준비사항</h3>
    <p style="font-size:16px; line-height:1.9;">
      공식 신청 기간은 <strong>{esc(period_text)}</strong>이며, 온라인 포털 본인 인증을 통해 간편하게 접수할 수 있습니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{p_comm_html}</p>
    {link_card}
    <hr style="border:0; border-top:1px solid #e2e8f0; margin:24px 0;">
    <h3 style="font-size:19px; color:#0f172a;">4) 중복 수혜 및 접수 마감 시 유의사항</h3>
    <p style="font-size:16px; line-height:1.9;">{c_comm_html}</p>
    <br>
    <h3 style="font-size:19px; color:#0f172a;">5) 자주 묻는 실무 확인사항</h3>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq1_q}</strong><br>{faq1_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq2_q}</strong><br>{faq2_a}
    </p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq3_q}</strong><br>{faq3_a}
    </p>
    <br>
    <p style="font-size:16px; line-height:1.9;">{closing_html}</p>
    <br>
    <p style="font-size:14px; color:#64748b;">{esc(hashtag_str)}</p>
"""

    # -------------------- F5: 일정·실전 꿀팁 집중형 (경쾌한 정보체)
    closing_html = (
        nl2br(ai_sections["closing"])
        if ai_sections
        else nl2br(
            f"오늘 정리해 드린 **{short_name}** 핵심 가이드가 생활비와 필수 혜택을 챙기는 데 든든한 도움이 되었길 바랄게요.\n"
            "내 조건에 해당된다면 미루지 말고 기간 안에 꼭 조회·신청까지 마쳐 보세요!"
        )
    )
    return f"""
    {thumb_block}
    <p style="font-size:16px; line-height:1.9;">{intro_html}</p>
    <br>
    <h3 style="font-size:19px; color:#065f46; border-left:5px solid #059669; padding-left:12px;">언제, 어디서 신청해야 할까요? (일정 &amp; 공식 창구)</h3>
    <p style="font-size:16px; line-height:1.9;">
      가장 먼저 메모해 두어야 할 접수 일정은 <strong>{esc(period_text)}</strong>이에요.<br>
      <strong>{esc(org)}</strong>({esc(region_label)})에서 운영하고 있으며, 스마트폰이나 PC로 공식 홈페이지에서 바로 대상 조회와 접수를 진행할 수 있습니다.
    </p>
    {link_card}
    <h3 style="font-size:19px; color:#065f46; border-left:5px solid #059669; padding-left:12px;">내가 대상자인지 헷갈릴 때 확인하는 법</h3>
    <p style="font-size:16px; line-height:1.9;">
      공고에 안내된 기본 대상은 <strong>{esc(target_text)}</strong>으로 정해져 있어요.
    </p>
    <p style="font-size:16px; line-height:1.9;">{t_comm_html}</p>
    {info_block}
    <h3 style="font-size:19px; color:#065f46; border-left:5px solid #059669; padding-left:12px;">실제로 챙길 수 있는 혜택과 활용 팁</h3>
    <p style="font-size:16px; line-height:1.9;">
      신청 후 받을 수 있는 핵심 혜택은 <strong>{esc(benefit_text)}</strong>입니다.
    </p>
    <p style="font-size:16px; line-height:1.9;">{b_comm_html}</p>
    <br>
    <h3 style="font-size:19px; color:#065f46; border-left:5px solid #059669; padding-left:12px;">반려 없이 빠르게 접수하는 준비물 &amp; 주의점</h3>
    <p style="font-size:16px; line-height:1.9;">{p_comm_html}</p>
    <p style="font-size:16px; line-height:1.9;">{c_comm_html}</p>
    <p style="font-size:16px; line-height:1.9;">
      <strong>• {faq1_q}</strong><br>{faq1_a}<br><br>
      <strong>• {faq2_q}</strong><br>{faq2_a}<br><br>
      <strong>• {faq3_q}</strong><br>{faq3_a}
    </p>
    <br>
    <p style="font-size:16px; line-height:1.9;">{closing_html}</p>
    <br>
    <p style="font-size:14px; color:#64748b;">{esc(hashtag_str)}</p>
"""


def cleanup_old_blog_files(
    retention_days: int = 10,
    today: Optional[date] = None,
    blog_dir: Optional[Path] = None,
) -> List[Path]:
    """생성된 지 retention_days(기본 10일) 이상 지난 블로그 원고(.html/.md) 및 이미지(.png) 파일을 자동 삭제"""
    ref_today = today or date.today()
    target_dir = blog_dir if blog_dir is not None else BLOG_DIR
    removed: List[Path] = []
    if not target_dir.exists():
        return removed

    for p in list(target_dir.rglob("*")):
        if not p.is_file():
            continue
        m = re.match(r"^(\d{4}-\d{2}-\d{2})_", p.name)
        if not m:
            continue
        try:
            file_date = date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if (ref_today - file_date).days >= retention_days:
            try:
                p.unlink()
                removed.append(p)
            except OSError:
                pass
    return removed


def build_blog_package_for_today(
    today: Optional[date] = None,
    history_path: Path = BLOG_HISTORY_PATH,
    items_override: Optional[List[Any]] = None,
) -> Optional[Dict[str, Any]]:
    ref_today = today or date.today()
    today_str = ref_today.strftime("%Y-%m-%d")

    cleanup_old_blog_files(retention_days=10, today=ref_today)

    history = load_blog_history(history_path)
    candidates = pick_candidates(
        top_n=10,
        today=ref_today,
        history_path=history_path,
        items_override=items_override,
    )
    if not candidates:
        print("[INFO] 쿨다운 내 미작성 신규 혜택 후보가 없어 중복 원고 생성을 건너뜁니다.")
        return None

    chosen = candidates[0]
    bid = chosen["id"]
    raw_title = chosen["title"]
    short_name = _clean_short_title(raw_title)
    org = chosen["organization"]
    region_label = chosen["blog_region"]
    target_text = chosen["target_summary"]
    benefit_text = chosen["summary"]
    period_text = chosen["apply_period_text"]
    detail_url = chosen["url"]
    apply_url = chosen.get("apply_url") or detail_url
    search_aliases = list(chosen.get("search_aliases") or [])
    short_alias = str(chosen.get("short_alias") or "").strip()

    blog_cat = map_blog_category(chosen["category"], raw_title)
    amount_highlight = _extract_short_amount(benefit_text)
    format_id, theme_id = _pick_next_rotation(history, ref_today, bid)

    titles = _build_titles(
        short_name,
        amount_highlight,
        blog_cat,
        period_text,
        format_id,
        short_alias=short_alias,
        search_aliases=search_aliases,
    )

    BLOG_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    # 파일명에서 gemini/ai/generated 등 AI 흔적 키워드 완전 배제 및 깔끔한 순번형 이름 적용
    slug = sanitize_image_name(short_name, fallback="mingtip")
    thumb_path = IMG_DIR / f"{today_str}_{slug}_01.png"
    info_path = IMG_DIR / f"{today_str}_{slug}_02.png"

    generate_benefit_thumbnail(
        out_path=thumb_path,
        badge_text=f"{blog_cat} · {region_label}",
        title_line1=short_name,
        highlight_line2=amount_highlight,
        sub_title="지원 대상 · 혜택 범위 · 온라인 신청 핵심 정리",
        check_items=[
            f"대상: {target_text}",
            f"혜택: {benefit_text}",
            f"주관: {org}",
        ],
        footer_text=f"신청일정: {period_text}",
        theme_id=theme_id,
    )

    generate_benefit_infographic(
        out_path=info_path,
        header_tag=f"{blog_cat} 핵심 요약표",
        header_title=f"{short_name} 신청 가이드",
        rows=[
            ("01. 지원 대상", target_text, f"적용 지역: {region_label}"),
            ("02. 지원 혜택", benefit_text, "세부 지급 기준은 공식 공고문 참조"),
            ("03. 주관 기관", org, f"카테고리: {blog_cat}"),
            ("04. 신청 일정", period_text, "예산 소진 전 여유 있게 접수 권장"),
            ("05. 신청 방법", "공식 온라인 접수창구 본인인증 신청", apply_url),
        ],
        tip_title="신청 전 챙겨두면 좋은 체크포인트 3가지",
        tip_lines=[
            "본인 연령·거주지·소득 구간이 공고 기준과 일치하는지 먼저 조회",
            "온라인 신청 시 행정정보 공동이용(마이데이터) 동의하면 서류 제출 간소화",
            "선착순·예산 한도 사업은 마감 직전보다 초기에 접수하는 것이 유리",
        ],
        theme_id=theme_id,
    )

    thumb_b64 = _encode_png_base64(thumb_path)
    info_b64 = _encode_png_base64(info_path)

    hashtags = _build_hashtags(short_name, org, blog_cat, region_label, search_aliases=search_aliases)
    hashtag_str = " ".join(hashtags)

    ai_sections = _try_gemini_custom_sections(
        format_id=format_id,
        short_name=short_name,
        org=org,
        region_label=region_label,
        target_text=target_text,
        benefit_text=benefit_text,
        period_text=period_text,
        blog_cat=blog_cat,
    )

    body_inner_html = _render_body_by_format(
        format_id=format_id,
        short_name=short_name,
        raw_title=raw_title,
        org=org,
        region_label=region_label,
        target_text=target_text,
        benefit_text=benefit_text,
        period_text=period_text,
        detail_url=detail_url,
        apply_url=apply_url,
        blog_cat=blog_cat,
        thumb_b64=thumb_b64,
        info_b64=info_b64,
        hashtag_str=hashtag_str,
        today_str=today_str,
        ai_sections=ai_sections,
        search_aliases=search_aliases,
    )

    esc = lambda s: html.escape(str(s or ""), quote=True)
    format_label = FORMAT_LABELS.get(format_id, format_id)

    html_content = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(titles[0])}</title>
<style>
  body {{
    margin: 0;
    padding: 0;
    background: #f1f5f9;
    font-family: 'Pretendard', 'Malgun Gothic', -apple-system, sans-serif;
    color: #1e293b;
  }}
  .toolbar {{
    position: sticky;
    top: 0;
    z-index: 100;
    background: #0f172a;
    color: #ffffff;
    padding: 14px 24px;
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.15);
  }}
  .toolbar .btn-group {{
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
  }}
  .btn {{
    border: none;
    border-radius: 8px;
    padding: 10px 16px;
    font-size: 14px;
    font-weight: 700;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }}
  .btn-copy {{ background: #22c55e; color: #052e16; }}
  .btn-dl {{ background: #3b82f6; color: #ffffff; }}
  .paper {{
    max-width: 780px;
    margin: 28px auto 60px;
    background: #ffffff;
    border-radius: 16px;
    padding: 36px 40px;
    box-shadow: 0 4px 20px rgba(15, 23, 42, 0.08);
  }}
  .meta-box {{
    background: #eff6ff;
    border: 1px solid #bfdbfe;
    border-radius: 12px;
    padding: 16px 20px;
    margin-bottom: 28px;
    font-size: 14px;
    line-height: 1.7;
  }}
</style>
</head>
<body>

<div class="toolbar">
  <div>
    <strong>📝 오늘의 밍팁 혜택 원고 ({esc(today_str)})</strong><br>
    <span style="font-size:13px; color:#cbd5e1;">포맷: <b>{esc(format_label)}</b> · 테마: <b>{esc(theme_id)}</b></span>
  </div>
  <div class="btn-group">
    <a class="btn btn-dl" href="data:image/png;base64,{thumb_b64}" download="{esc(slug)}_01.png">💾 대표이미지 저장</a>
    <a class="btn btn-dl" href="data:image/png;base64,{info_b64}" download="{esc(slug)}_02.png">💾 요약표 저장</a>
    <button class="btn btn-copy" onclick="copyBlogContent()">📋 본문 서식 통째로 복사</button>
  </div>
</div>

<div class="paper">
  <div class="meta-box">
    <div style="margin-bottom:12px; padding-bottom:10px; border-bottom:1px solid #cbd5e1;">
      <strong>📂 발행 카테고리 :</strong>
      <span style="background:#2563eb; color:#fff; padding:4px 10px; border-radius:6px; font-weight:bold; font-size:14px; margin-left:6px;">{esc(blog_cat)}</span>
      <span style="font-size:13px; color:#64748b; margin-left:8px;">(mingtip 탭: 돈·지원금 / 건강·접종 / 살림·생활 / 폰·행정)</span>
    </div>
    <strong>💡 추천 제목 3선 (1번 제목이 오늘의 포맷과 가장 잘 맞습니다)</strong>
    <ol style="margin:8px 0 0 0; padding-left:20px;">
      <li><b>{esc(titles[0])}</b></li>
      <li><b>{esc(titles[1])}</b></li>
      <li><b>{esc(titles[2])}</b></li>
    </ol>
  </div>

  <div id="blog-body">
{body_inner_html}
  </div>
</div>

<script>
function copyBlogContent() {{
  const node = document.getElementById('blog-body');
  const range = document.createRange();
  range.selectNodeContents(node);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
  try {{
    document.execCommand('copy');
    alert('✅ 본문 서식이 복사되었습니다! 네이버 스마트에디터 본문에 Ctrl+V로 붙여넣으세요.');
  }} catch (err) {{
    alert('복사 실패: 본문 영역을 마우스로 드래그해 Ctrl+C 해주세요.');
  }}
  sel.removeAllRanges();
}}
</script>

</body>
</html>
"""

    html_path = BLOG_DIR / f"{today_str}_{slug}.html"
    html_path.write_text(html_content, encoding="utf-8")

    save_blog_history(
        bid,
        raw_title,
        f"blog_posts/{html_path.name}",
        format_id=format_id,
        theme_id=theme_id,
        blog_category=blog_cat,
        ref_date=ref_today,
        path=history_path,
    )

    return {
        "id": bid,
        "title": raw_title,
        "recommended_title": titles[0],
        "titles": titles,
        "blog_category": blog_cat,
        "format_id": format_id,
        "format_label": format_label,
        "theme_id": theme_id,
        "thumb_path": thumb_path,
        "info_path": info_path,
        "html_path": html_path,
    }


if __name__ == "__main__":
    pkg = build_blog_package_for_today()
    if pkg:
        print(
            f"[OK] 블로그 패키지 생성 완료:\n"
            f" - 카테고리: {pkg['blog_category']} | 포맷: {pkg['format_id']} | 테마: {pkg['theme_id']}\n"
            f" - 추천제목: {pkg['recommended_title']}\n"
            f" - HTML: {pkg['html_path']}\n"
            f" - 대표이미지: {pkg['thumb_path']}\n"
            f" - 요약표: {pkg['info_path']}"
        )
    else:
        print("[SKIP] 신규 후보 없음 (중복 발송 차단됨)")
