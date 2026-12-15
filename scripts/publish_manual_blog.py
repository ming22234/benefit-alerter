import argparse
import base64
from datetime import date
import html
import json
from pathlib import Path
import sys

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.blog_image_generator import (
    THEME_ORDER,
    generate_benefit_infographic,
    generate_benefit_thumbnail,
)
from src.blog_picker import load_blog_history, save_blog_history
from src.daily_blog_generator import cleanup_old_blog_files, sanitize_image_name
from src.notifier import send_telegram_blog_package


def _pick_theme(requested_theme: str = "") -> str:
    if requested_theme in THEME_ORDER:
        return requested_theme
    history = load_blog_history()
    last_theme = str(history[-1].get("theme_id") or "") if history else ""
    idx = len(history) % len(THEME_ORDER)
    if THEME_ORDER[idx] == last_theme:
        idx = (idx + 1) % len(THEME_ORDER)
    return THEME_ORDER[idx]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Antigravity가 직접 작성한 혜택·생활 블로그 JSON 스펙으로 이미지 2장 + 네이버 호환 HTML을 생성하고 텔레그램으로 전송합니다."
    )
    parser.add_argument("--spec", required=True, help="블로그 원고 JSON 스펙 파일 경로")
    parser.add_argument("--dry-run", action="store_true", help="텔레그램 전송 및 이력 저장 없이 파일만 생성")
    parser.add_argument("--delete-spec", action="store_true", help="실행 완료 후 임시 스펙 JSON 파일 자동 삭제")
    args = parser.parse_args()

    spec_path = Path(args.spec)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    today_str = spec.get("date") or date.today().strftime("%Y-%m-%d")
    ref_today = date.fromisoformat(today_str)

    # 10일 이상 지난 오래된 블로그 파일 자동 정리
    cleanup_old_blog_files(retention_days=10, today=ref_today)

    blog_dir = BASE_DIR / "blog_posts"
    img_dir = blog_dir / "images"
    blog_dir.mkdir(parents=True, exist_ok=True)
    img_dir.mkdir(parents=True, exist_ok=True)

    benefit_id = str(spec.get("id") or f"manual_{today_str}").strip()
    topic_name = str(spec["topic_name"]).strip()
    blog_cat = str(spec.get("blog_category") or "돈·지원금").strip()
    titles = list(spec["titles"])
    hashtags = str(spec.get("hashtags") or "").strip()
    theme_id = _pick_theme(str(spec.get("theme_id") or "").strip())

    slug = sanitize_image_name(spec.get("slug") or topic_name, fallback="mingtip")
    thumb_path = img_dir / f"{today_str}_{slug}_01.png"
    info_path = img_dir / f"{today_str}_{slug}_02.png"
    html_path = blog_dir / f"{today_str}_{slug}.html"

    # 1. 대표 썸네일 이미지 생성 (말줄임표 0%)
    t_cfg = spec["thumbnail"]
    generate_benefit_thumbnail(
        out_path=thumb_path,
        badge_text=t_cfg["badge_text"],
        title_line1=t_cfg["title_line1"],
        highlight_line2=t_cfg["highlight_line2"],
        sub_title=t_cfg["sub_title"],
        check_items=list(t_cfg["check_items"])[:3],
        footer_text=t_cfg["footer_text"],
        theme_id=theme_id,
    )

    # 2. 핵심 요약 인포그래픽 이미지 생성 (말줄임표 0%)
    i_cfg = spec["infographic"]
    rows = [tuple(r[:3]) for r in i_cfg["rows"][:5]]
    generate_benefit_infographic(
        out_path=info_path,
        header_tag=i_cfg["header_tag"],
        header_title=i_cfg["header_title"],
        rows=rows,
        tip_title=i_cfg["tip_title"],
        tip_lines=list(i_cfg["tip_lines"])[:3],
        theme_id=theme_id,
    )

    thumb_b64 = base64.b64encode(thumb_path.read_bytes()).decode("ascii")
    info_b64 = base64.b64encode(info_path.read_bytes()).decode("ascii")

    # 3. 본문 HTML 내 이미지 플레이스홀더 치환 ({{THUMB_IMG}}, {{INFO_IMG}})
    esc = lambda s: html.escape(str(s or ""), quote=True)
    thumb_tag = (
        f'<p style="text-align:center; margin:0 0 26px 0;">'
        f'<img src="data:image/png;base64,{thumb_b64}" alt="{esc(topic_name)} 핵심 안내" '
        f'style="max-width:100%; width:640px; height:auto; border-radius:14px; border:1px solid #e2e8f0;">'
        f"</p>"
    )
    info_tag = (
        f'<p style="text-align:center; margin:26px 0 28px 0;">'
        f'<img src="data:image/png;base64,{info_b64}" alt="{esc(topic_name)} 핵심 요약표" '
        f'style="max-width:100%; width:680px; height:auto; border-radius:14px; border:1px solid #e2e8f0;">'
        f"</p>"
    )

    body_html = str(spec["body_html"])
    if "{{THUMB_IMG}}" in body_html:
        body_html = body_html.replace("{{THUMB_IMG}}", thumb_tag)
    else:
        body_html = thumb_tag + "\n" + body_html

    if "{{INFO_IMG}}" in body_html:
        body_html = body_html.replace("{{INFO_IMG}}", info_tag)

    if hashtags and hashtags not in body_html:
        body_html = f'{body_html}\n<br>\n<p style="font-size:14px; color:#64748b;">{esc(hashtags)}</p>'

    title_lis = "\n".join(f"      <li><b>{esc(t)}</b></li>" for t in titles[:3])
    html_doc = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>[블로그 원고] {esc(topic_name)}</title>
<style>
  body {{
    font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
    background: #f1f5f9;
    color: #1e293b;
    margin: 0;
    padding: 24px 14px;
    line-height: 1.95;
  }}
  .toolbar {{
    max-width: 820px;
    margin: 0 auto 18px;
    background: #0f172a;
    color: #fff;
    padding: 18px 22px;
    border-radius: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
  }}
  .btn-group {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .btn {{
    border: none;
    padding: 10px 16px;
    font-size: 14px;
    font-weight: 700;
    border-radius: 8px;
    cursor: pointer;
    text-decoration: none;
    display: inline-block;
  }}
  .btn-copy {{ background: #03c75a; color: #fff; }}
  .btn-dl {{ background: #3b82f6; color: #fff; }}
  .paper {{
    max-width: 820px;
    margin: 0 auto;
    background: #fff;
    padding: 38px 34px;
    border-radius: 14px;
    box-shadow: 0 4px 20px rgba(0,0,0,0.06);
  }}
  .meta-box {{
    background: #f8fafc;
    border: 1px dashed #94a3b8;
    padding: 18px 20px;
    border-radius: 10px;
    margin-bottom: 28px;
  }}
  @media (max-width: 640px) {{
    .paper {{ padding: 24px 18px; }}
  }}
</style>
</head>
<body>

<div class="toolbar">
  <div>
    <strong>{esc(topic_name)} 심층 원고 ({esc(today_str)})</strong><br>
    <span style="font-size:13px; color:#cbd5e1;">네이버 스마트에디터 ONE 호환 서식 · 본문 복사 후 바로 붙여넣기 하세요</span>
  </div>
  <div class="btn-group">
    <a class="btn btn-dl" href="data:image/png;base64,{thumb_b64}" download="{esc(today_str)}_{esc(slug)}_01.png">대표 이미지 저장</a>
    <a class="btn btn-dl" href="data:image/png;base64,{info_b64}" download="{esc(today_str)}_{esc(slug)}_02.png">요약표 이미지 저장</a>
    <button class="btn btn-copy" onclick="copyBlogContent()">본문 서식 통째로 복사</button>
  </div>
</div>

<div class="paper">
  <div class="meta-box">
    <div style="margin-bottom:10px; padding-bottom:10px; border-bottom:1px solid #cbd5e1;">
      <strong>발행 카테고리 :</strong>
      <span style="background:#2563eb; color:#fff; padding:4px 10px; border-radius:6px; font-weight:bold; font-size:14px; margin-left:6px;">{esc(blog_cat)}</span>
    </div>
    <strong>추천 제목 3선</strong>
    <ol style="margin:8px 0 0 0; padding-left:20px;">
{title_lis}
    </ol>
  </div>

  <div id="blog-body">
{body_html}
  </div>
</div>

<script>
function copyBlogContent() {{
  const el = document.getElementById('blog-body');
  const range = document.createRange();
  range.selectNodeContents(el);
  const sel = window.getSelection();
  sel.removeAllRanges();
  sel.addRange(range);
  document.execCommand('copy');
  sel.removeAllRanges();
  const btn = document.querySelector('.btn-copy');
  btn.textContent = '복사 완료! 네이버 블로그에 Ctrl+V 하세요';
  setTimeout(() => {{ btn.textContent = '본문 서식 통째로 복사'; }}, 3000);
}}
</script>
</body>
</html>
"""

    html_path.write_text(html_doc, encoding="utf-8")

    if args.dry_run:
        print(f"[DRY-RUN] Built: {html_path} / {thumb_path} / {info_path}")
        if args.delete_spec and spec_path.exists():
            spec_path.unlink()
        return

    save_blog_history(
        benefit_id,
        topic_name,
        f"blog_posts/{html_path.name}",
        format_id="ANTIGRAVITY_DEEP",
        theme_id=theme_id,
        blog_category=blog_cat,
        ref_date=ref_today,
    )

    ok = send_telegram_blog_package(
        {
            "html_path": html_path,
            "thumb_path": thumb_path,
            "info_path": info_path,
            "blog_category": blog_cat,
            "recommended_title": titles[0],
        }
    )
    if args.delete_spec and spec_path.exists():
        spec_path.unlink()
    print(f"[DONE] Published & sent to Telegram={ok} | html={html_path.name}")


if __name__ == "__main__":
    main()
