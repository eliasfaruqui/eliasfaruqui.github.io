"""Build the static site from Writing/, Books/, Songs/, Newspaper/, and content/profile.txt.

Writings live at Writing/<folder>/<file>.txt:

    শিরোনাম
    লেখকের নাম
    তারিখ

    অনুচ্ছেদ

Books live at Books/<file>.txt, with an optional
.jpg/.png/.webp of the same name:

    শিরোনাম
    প্রকাশক
    বছর

    পরিচিতি

    https://store-link

Songs live at Songs/<file>.txt:

    শিরোনাম
    তারিখ

    https://soundcloud-link

Newspaper clippings live at Newspaper/<file>.txt, with an optional
.jpg/.png/.webp of the same name:

    শিরোনাম
    পত্রিকার নাম
    তারিখ

    নোট

Illustrated story booklets live at Illustrated_Book/<n>_title/:
one numbered folder per booklet, with a .txt, the HTML reader,
and story_panels/cover.png beside that HTML:

    শিরোনাম
    চিত্রিত ছোটগল্প
    বছর

    পরিচিতি।

    booklet.html

A blank line separates paragraphs. Add a Bangla label for a new writing
folder in CATEGORY_LABELS.

Run from the project root:

    uv run python tools/build.py
"""

from __future__ import annotations

import html
import os
import re
import sys
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
WRITING = ROOT / "Writing"
PROFILE = ROOT / "content" / "profile.txt"
CONTENT = ROOT / "content"
PHOTO_NAMES = ("photo.jpg", "photo.jpeg", "photo.png", "photo.webp")
CSS = ROOT / "css" / "style.css"
HOME = ROOT / "index.html"
LEKHA = ROOT / "lekha"
LEKHA_INDEX = LEKHA / "index.html"
BOOKS_DIR = ROOT / "Books"
BOI_INDEX = ROOT / "boi" / "index.html"
NEWSPAPER_DIR = ROOT / "Newspaper"
POTRIKA_INDEX = ROOT / "potrika" / "index.html"
SONGS_DIR = ROOT / "Songs"
GAN_INDEX = ROOT / "gan" / "index.html"
ILLUSTRATED_DIR = ROOT / "Illustrated_Book"
CHITRA_INDEX = ROOT / "chitra" / "index.html"
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".gif")

SITE_NAME = "ইলিয়াস ফারুকী"
SITE_URL = "https://www.eliasfaruqui.com"
FACEBOOK_URL = "https://www.facebook.com/elias.faruqui"
SOUNDCLOUD_URL = "https://soundcloud.com/elias-faruqui"
PLACEHOLDER = "[এখানে লেখকের পরিচিতি বসবে। এই অনুচ্ছেদটি পরে নিজের কথা দিয়ে বদলে নেবেন।]"

# Bangla names for folders under Writing/. An unknown folder keeps its own name.
CATEGORY_LABELS = {
    "ShortStory": "ছোটগল্প",
    "Other": "অন্যান্য",
}

SKIP_FILES = {"label.txt", "readme.txt"}

# Broken bytes from an old Bangla encoding, repaired only where the word is clear.
REPAIRS = (
    ("\u09b8\u00a4\u09c7^\u09be\u09a7\u09a8\u09c7", "সম্বোধনে"),
    ("\u02c6\u09a8\u09ae\u09bf\u09a4\u09cd\u09a4\u09bf\u0995", "নৈমিত্তিক"),
    ("\u00af^\u09b8\u09cd\u09a4\u09bf\u09b0", "স্বস্তির"),
    ("\u00af^\u09b0\u09c7", "সুরে"),
    ("\u00af^\u09c0\u0995\u09be\u09b0\u09cb\u0995\u09cd\u09a4\u09bf", "স্বীকারোক্তি"),
)

BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
TO_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
ALLOWED_EXTRA = set("“”‘’…—–|।«»·") | {"\u200c", "\u200d", "\u00a0"}
BN_MONTHS = {
    "জানুয়ারি": 1,
    "জানুয়ারি": 1,
    "ফেব্রুয়ারি": 2,
    "ফেব্রুয়ারি": 2,
    "মার্চ": 3,
    "এপ্রিল": 4,
    "মে": 5,
    "জুন": 6,
    "জুলাই": 7,
    "আগস্ট": 8,
    "সেপ্টেম্বর": 9,
    "অক্টোবর": 10,
    "নভেম্বর": 11,
    "ডিসেম্বর": 12,
}


@dataclass
class Work:
    title: str
    author: str
    date_text: str
    ymd: tuple[int, int, int] | None
    number: int
    paragraphs: list[str]
    word_count: int
    read_minutes: int
    category_label: str
    category_slug: str
    output: Path
    source: Path


@dataclass
class Book:
    title: str
    publisher: str
    year_text: str
    paragraphs: list[str]
    source: Path
    buy_url: str = ""
    image: Path | None = None


@dataclass
class Song:
    title: str
    date_text: str
    ymd: tuple[int, int, int] | None
    paragraphs: list[str]
    source: Path
    listen_url: str = ""


@dataclass
class Clipping:
    title: str
    paper: str
    date_text: str
    paragraphs: list[str]
    image: Path | None
    source: Path


@dataclass
class PictureBook:
    title: str
    kind: str
    year_text: str
    paragraphs: list[str]
    source: Path
    booklet: Path | None = None
    cover: Path | None = None


def repair(text: str) -> tuple[str, int]:
    count = 0
    for old, new in REPAIRS:
        count += text.count(old)
        text = text.replace(old, new)
    return text, count


def unusual_characters(text: str) -> str:
    seen: list[str] = []
    for char in text:
        code = ord(char)
        if char.isascii() or char.isspace() or 0x0980 <= code <= 0x09FF or char in ALLOWED_EXTRA:
            continue
        if char not in seen:
            seen.append(char)
    return "".join(seen)


def check_repair_map() -> None:
    broken = "|".join(old for old, _new in REPAIRS)
    fixed, count = repair(broken)
    expected = "সম্বোধনে|নৈমিত্তিক|স্বস্তির|সুরে|স্বীকারোক্তি"
    if count != len(REPAIRS) or fixed != expected:
        raise SystemExit("repair map does not match the expected words")


def bn_number(value: int) -> str:
    return str(value).translate(TO_BN_DIGITS)


def count_words(paragraphs: list[str]) -> int:
    return sum(len(re.findall(r"\S+", paragraph)) for paragraph in paragraphs)


def parse_date(text: str) -> tuple[int, int, int] | None:
    numbers = [int(part) for part in re.findall(r"\d+", text.translate(BN_DIGITS))]
    month = None
    if len(numbers) >= 3:
        day, month, year = numbers[0], numbers[1], numbers[2]
    elif len(numbers) == 2:
        day, year = numbers[0], numbers[1]
        for name, value in BN_MONTHS.items():
            if name in text:
                month = value
                break
        if month is None:
            return None
    else:
        return None
    if year < 100:
        year += 2000 if year < 70 else 1900
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    return year, month, day


def category_slug(name: str) -> str:
    spaced = re.sub(r"(?<!^)(?=[A-Z])", "-", name)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", spaced).strip("-").lower()
    return slug or "other"


def page_name(path: Path, used: set[str]) -> tuple[str, int]:
    match = re.match(r"(\d+)", path.stem)
    number = int(match.group(1)) if match else 0
    base = str(number) if match else "piece"
    name = f"{base}.html"
    suffix = 2
    while name in used:
        name = f"{base}-{suffix}.html"
        suffix += 1
    used.add(name)
    return name, number


def paragraphs_from(lines: list[str]) -> list[str]:
    body = "\n".join(lines).strip()
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", body):
        parts = [line.strip() for line in block.splitlines() if line.strip()]
        if not parts:
            continue
        paragraphs.append(parts[0] if len(parts) == 1 else " ".join(parts))
    return paragraphs


def load_works() -> list[Work]:
    works: list[Work] = []
    used_names: dict[str, set[str]] = {}
    if not WRITING.exists():
        return works

    for path in sorted(WRITING.rglob("*.txt")):
        if path.name.lower() in SKIP_FILES or any(part.startswith(".") for part in path.parts):
            continue
        relative = path.relative_to(WRITING)
        if len(relative.parts) != 2:
            warn(f"skipped {relative.as_posix()}: expected Writing/<folder>/<file>.txt")
            continue

        folder = relative.parts[0]
        slug = category_slug(folder)
        name, number = page_name(path, used_names.setdefault(slug, set()))
        text, repaired = repair(path.read_text(encoding="utf-8"))
        odd = unusual_characters(text)
        if repaired or odd:
            codes = " ".join(f"U+{ord(char):04X}" for char in odd)
            warn(
                f"{relative.as_posix()}: repaired {repaired} word(s)"
                + (f"; still unusual: {codes}" if codes else "")
            )

        lines = text.splitlines()
        while lines and not lines[0].strip():
            lines.pop(0)
        if len(lines) < 3:
            title = path.stem
            author = SITE_NAME
            date_text = ""
            body_lines = lines
        else:
            title = lines[0].strip() or path.stem
            author = lines[1].strip() or SITE_NAME
            date_text = lines[2].strip()
            body_lines = lines[3:]

        paragraphs = paragraphs_from(body_lines)
        words = count_words(paragraphs)
        read_minutes = max(1, round(words / 180)) if words else 1

        works.append(
            Work(
                title=title,
                author=author,
                date_text=date_text,
                ymd=parse_date(date_text),
                number=number,
                paragraphs=paragraphs,
                word_count=words,
                read_minutes=read_minutes,
                category_label=CATEGORY_LABELS.get(folder, folder),
                category_slug=slug,
                output=LEKHA / slug / name,
                source=path,
            )
        )

    works.sort(key=sort_key, reverse=True)
    return works


def listed_txt(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return [
        path
        for path in sorted(folder.glob("*.txt"))
        if path.name.lower() not in SKIP_FILES and not path.name.startswith(".")
    ]


def header_file(path: Path) -> tuple[str, str, str, list[str]]:
    text, repaired = repair(path.read_text(encoding="utf-8"))
    odd = unusual_characters(text)
    if repaired or odd:
        codes = " ".join(f"U+{ord(char):04X}" for char in odd)
        warn(
            f"{path.relative_to(ROOT).as_posix()}: repaired {repaired} word(s)"
            + (f"; still unusual: {codes}" if codes else "")
        )
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    if len(lines) < 3:
        return path.stem, "", "", paragraphs_from(lines)
    return lines[0].strip() or path.stem, lines[1].strip(), lines[2].strip(), paragraphs_from(lines[3:])


def sibling_image(path: Path) -> Path | None:
    for ext in IMAGE_EXTS:
        for candidate in (path.with_suffix(ext), path.with_suffix(ext.upper())):
            if candidate.is_file():
                return candidate
    return None


def split_local_html(paragraphs: list[str], folder: Path) -> tuple[list[str], Path | None]:
    rest: list[str] = []
    booklet: Path | None = None
    for paragraph in paragraphs:
        text = paragraph.strip()
        if text.lower().endswith((".html", ".htm")) and "://" not in text:
            candidate = (folder / text).resolve()
            if candidate.is_file():
                booklet = candidate
                continue
        rest.append(paragraph)
    return rest, booklet


def booklet_cover(html_path: Path | None) -> Path | None:
    if not html_path:
        return None
    panels = html_path.parent / "story_panels"
    for name in ("cover.png", "cover.jpg", "cover.jpeg", "cover.webp"):
        path = panels / name
        if path.is_file():
            return path
    return sibling_image(html_path)


def split_buy_url(paragraphs: list[str]) -> tuple[list[str], str]:
    rest: list[str] = []
    buy_url = ""
    for paragraph in paragraphs:
        if re.fullmatch(r"https?://\S+", paragraph.strip()):
            buy_url = paragraph.strip()
        else:
            rest.append(paragraph)
    return rest, buy_url


def load_books() -> list[Book]:
    books = []
    for path in listed_txt(BOOKS_DIR):
        title, publisher, year_text, paragraphs = header_file(path)
        paragraphs, buy_url = split_buy_url(paragraphs)
        books.append(
            Book(title, publisher, year_text, paragraphs, path, buy_url, sibling_image(path))
        )
    books.sort(key=lambda book: (year_value(book.year_text), book.title), reverse=True)
    return books


def year_value(text: str) -> int:
    numbers = re.findall(r"\d+", text.translate(BN_DIGITS))
    return int(numbers[0]) if numbers else 0


def load_songs() -> list[Song]:
    songs = []
    for path in listed_txt(SONGS_DIR):
        title, date_text, _unused, paragraphs = header_file(path)
        paragraphs, listen_url = split_buy_url(paragraphs)
        songs.append(
            Song(title, date_text, parse_date(date_text), paragraphs, path, listen_url)
        )
    songs.sort(
        key=lambda song: (song.ymd is not None, song.ymd or (0, 0, 0), song.title),
        reverse=True,
    )
    return songs


def load_clippings() -> list[Clipping]:
    clippings = []
    for path in listed_txt(NEWSPAPER_DIR):
        title, paper, date_text, paragraphs = header_file(path)
        clippings.append(Clipping(title, paper, date_text, paragraphs, sibling_image(path), path))
    clippings.sort(
        key=lambda clip: (
            0 if parse_date(clip.date_text) else 1,
            tuple(-part for part in (parse_date(clip.date_text) or (0, 0, 0))),
            clip.source.name,
        )
    )
    return clippings


def listed_picture_txt() -> list[Path]:
    if not ILLUSTRATED_DIR.exists():
        return []
    found: list[Path] = []
    for child in sorted(ILLUSTRATED_DIR.iterdir(), key=lambda path: path.name):
        if child.name.startswith(".") or child.name == "storybook_template":
            continue
        if child.is_dir() and re.match(r"^\d+_", child.name):
            txts = listed_txt(child)
            if not txts:
                warn(f"skipped {child.relative_to(ROOT).as_posix()}/: add a .txt in this booklet folder")
            found.extend(txts)
            continue
        if child.is_file() and child.suffix.lower() == ".txt" and child.name.lower() not in SKIP_FILES:
            warn(
                f"skipped {child.relative_to(ROOT).as_posix()}: "
                "put each booklet in Illustrated_Book/<n>_title/"
            )
    return found


def load_picture_books() -> list[PictureBook]:
    books = []
    for path in listed_picture_txt():
        title, kind, year_text, paragraphs = header_file(path)
        paragraphs, booklet = split_local_html(paragraphs, path.parent)
        books.append(
            PictureBook(
                title,
                kind,
                year_text,
                paragraphs,
                path,
                booklet,
                booklet_cover(booklet),
            )
        )
    books.sort(key=lambda book: (year_value(book.year_text), book.title), reverse=True)
    return books


def sort_key(work: Work) -> tuple:
    year, month, day = work.ymd or (0, 0, 0)
    return (work.ymd is not None, year, month, day, work.number, work.title)


def find_photo() -> Path | None:
    for name in PHOTO_NAMES:
        path = CONTENT / name
        if path.is_file():
            return path
    return None


def read_profile() -> tuple[list[str], bool]:
    text = PROFILE.read_text(encoding="utf-8").strip() if PROFILE.exists() else ""
    if not text:
        text = PLACEHOLDER
    paragraphs = paragraphs_from(text.splitlines())
    return paragraphs, text.lstrip().startswith("[")


def excerpt(paragraphs: list[str], limit: int = 180) -> str:
    if not paragraphs:
        return ""
    text = paragraphs[0].strip()
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for separator in ("|", "।", " "):
        index = cut.rfind(separator)
        if index >= 80:
            cut = cut[:index]
            break
    return cut.rstrip(" |।") + "…"


def time_html(work: Work) -> str:
    if not work.date_text:
        return ""
    if work.ymd is None:
        return html.escape(work.date_text)
    year, month, day = work.ymd
    return f'<time datetime="{year:04d}-{month:02d}-{day:02d}">{html.escape(work.date_text)}</time>'


def href(from_page: Path, to_page: Path) -> str:
    return Path(os.path.relpath(to_page, start=from_page.parent)).as_posix()


def public_url(path: Path) -> str:
    relative = path.resolve().relative_to(ROOT).as_posix()
    if relative == "index.html":
        return f"{SITE_URL}/"
    if relative.endswith("/index.html"):
        return f"{SITE_URL}/{relative[: -len('index.html')]}"
    return f"{SITE_URL}/{relative}"


def nav_html(from_page: Path, current: str) -> str:
    items = (
        ("home", HOME, "প্রচ্ছদ"),
        ("lekha", LEKHA_INDEX, "লেখা"),
        ("boi", BOI_INDEX, "বই"),
        ("chitra", CHITRA_INDEX, "চিত্রিত"),
        ("gan", GAN_INDEX, "গান"),
        ("potrika", POTRIKA_INDEX, "পত্রিকা"),
    )
    parts = []
    for key, target, label in items:
        current_attr = ' aria-current="page"' if key == current else ""
        parts.append(f'<a href="{html.escape(href(from_page, target))}"{current_attr}>{label}</a>')
    return "\n        ".join(parts)


def side_html(
    from_page: Path,
    current: str,
    profile: list[str],
    is_draft: bool,
    photo: Path | None,
) -> str:
    if photo:
        portrait = (
            f'<p class="portrait"><img src="{html.escape(href(from_page, photo))}" '
            f'alt="{html.escape(SITE_NAME)}"></p>'
        )
    else:
        portrait = (
            '<p class="portrait is-draft">ছবি<br>'
            '<span class="draft-label">খসড়া</span></p>'
        )
    if current == "home":
        name = f'<h1 class="brand">{SITE_NAME}</h1>'
    else:
        name = f'<a class="brand" href="{html.escape(href(from_page, HOME))}">{SITE_NAME}</a>'
    draft = '<p class="draft-label">খসড়া</p>\n      ' if is_draft else ""
    prose = "\n      ".join(f"<p>{html.escape(paragraph)}</p>" for paragraph in profile)
    klass = "profile is-draft" if is_draft else "profile"
    return f"""    <aside class="side">
      {portrait}
      {name}
      <p class="role">লেখক</p>
      <p class="links">
        <a href="{html.escape(FACEBOOK_URL)}">ফেসবুক</a>
        <span class="meta-sep" aria-hidden="true">|</span>
        <a href="{html.escape(SOUNDCLOUD_URL)}">সাউন্ডক্লাউড</a>
      </p>
      <div class="{klass}">
      {draft}{prose}
      </div>
    </aside>"""


def meta_parts_html(work: Work, include_author: bool = False) -> str:
    parts: list[str] = []
    if include_author:
        parts.append(html.escape(work.author))
    when = time_html(work)
    if when:
        parts.append(when)
    parts.append(f"{bn_number(work.read_minutes)} মিনিট পাঠ")
    bits: list[str] = []
    for index, part in enumerate(parts):
        if index:
            bits.append('<span class="meta-sep" aria-hidden="true">·</span>')
        bits.append(f"<span>{part}</span>")
    return "".join(bits)


def page(
    title: str,
    description: str,
    css_href: str,
    current: str,
    body: str,
    page_path: Path,
    profile: list[str],
    is_draft: bool,
    photo: Path | None,
    og_type: str = "website",
) -> str:
    description = " ".join(description.split())
    if len(description) > 150:
        description = description[:147].rstrip() + "…"
    canonical = public_url(page_path)
    og_image = (
        f'<meta property="og:image" content="{html.escape(public_url(photo))}">\n'
        if photo
        else ""
    )
    return f"""<!DOCTYPE html>
<html lang="bn">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{html.escape(description)}">
<meta name="theme-color" content="#F4F9FD">
<title>{html.escape(title)}</title>
<link rel="canonical" href="{html.escape(canonical)}">
<meta property="og:site_name" content="{html.escape(SITE_NAME)}">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(description)}">
<meta property="og:url" content="{html.escape(canonical)}">
<meta property="og:type" content="{html.escape(og_type)}">
<meta property="og:locale" content="bn_BD">
{og_image}<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans+Bengali:wght@400;600;700&display=swap">
<link rel="stylesheet" href="{html.escape(css_href)}">
</head>
<body>
<a class="skip" href="#content">মূল অংশে যান</a>
<div class="shell">
{side_html(page_path, current, profile, is_draft, photo)}
  <div class="main-col">
    <nav aria-label="প্রধান">
      {nav_html(page_path, current)}
    </nav>
    <main id="content">
{body}    </main>
    <footer class="site-footer">
      <p>{SITE_NAME}</p>
      <p class="footer-note">ব্যক্তিগত সাহিত্য সংগ্রহ</p>
    </footer>
  </div>
</div>
</body>
</html>
"""


def home_body(
    works: list[Work],
    books: list[Book] | None = None,
    clippings: list[Clipping] | None = None,
    picture_books: list[PictureBook] | None = None,
) -> str:
    all_link = href(HOME, LEKHA_INDEX)
    boi_link = href(HOME, BOI_INDEX)
    chitra_link = href(HOME, CHITRA_INDEX)
    potrika_link = href(HOME, POTRIKA_INDEX)
    covers = []
    for book in books or []:
        if not book.image:
            continue
        src = html.escape(href(HOME, book.image))
        covers.append(
            f"""      <li>
        <a href="{html.escape(boi_link)}">
          <span class="clip-frame"><img src="{src}" alt=""></span>
          <span>{html.escape(book.title)}</span>
        </a>
      </li>"""
        )
    if covers:
        book_block = (
            f'    <h2><a href="{html.escape(boi_link)}">বই</a></h2>\n'
            f'    <ul class="shelf" aria-label="বই">\n{chr(10).join(covers)}\n    </ul>\n'
        )
    else:
        book_block = f"""    <ul class="more-list">
        <li>
          <h2><a href="{html.escape(boi_link)}">বই</a></h2>
          <p>প্রকাশিত গ্রন্থের তালিকা।</p>
        </li>
      </ul>
"""
    pictures = []
    for book in picture_books or []:
        if not book.cover:
            continue
        target = href(HOME, book.booklet) if book.booklet else chitra_link
        src = html.escape(href(HOME, book.cover))
        pictures.append(
            f"""      <li>
        <a href="{html.escape(target)}">
          <span class="clip-frame"><img src="{src}" alt=""></span>
          <span>{html.escape(book.title)}</span>
        </a>
      </li>"""
        )
    if pictures:
        picture_block = (
            f'    <h2><a href="{html.escape(chitra_link)}">চিত্রিত</a></h2>\n'
            f'    <ul class="shelf picture-shelf" aria-label="চিত্রিত">\n{chr(10).join(pictures)}\n    </ul>\n'
        )
    else:
        picture_block = ""
    thumbs = []
    for clip in (clippings or []):
        if not clip.image:
            continue
        src = html.escape(href(HOME, clip.image))
        thumbs.append(
            f"""      <li>
        <a href="{html.escape(potrika_link)}">
          <img src="{src}" alt="{html.escape(clip.title)}">
        </a>
      </li>"""
        )
        if len(thumbs) == 4:
            break
    if thumbs:
        clip_block = (
            f'    <h2><a href="{html.escape(potrika_link)}">পত্রিকা</a></h2>\n'
            f'    <ul class="thumbs" aria-label="পত্রিকা">\n{chr(10).join(thumbs)}\n    </ul>\n'
        )
    else:
        clip_block = f"""    <ul class="more-list">
        <li>
          <h2><a href="{html.escape(potrika_link)}">পত্রিকা</a></h2>
          <p>স্থানীয় পত্রিকায় প্রকাশিত লেখার কাটআউট।</p>
        </li>
      </ul>
"""
    if works:
        work = works[0]
        link = href(HOME, work.output)
        snippet = excerpt(work.paragraphs)
        snippet_html = f'\n        <p class="excerpt">{html.escape(snippet)}</p>' if snippet else ""
        latest = f"""    <section aria-labelledby="latest">
      <h2 id="latest">সাম্প্রতিক লেখা</h2>
      <ul class="entry-list">
        <li>
          <p class="kind">{html.escape(work.category_label)}</p>
          <h3><a href="{html.escape(link)}">{html.escape(work.title)}</a></h3>
          <p class="meta-row">{meta_parts_html(work)}</p>{snippet_html}
          <p><a href="{html.escape(all_link)}">সব লেখা</a></p>
        </li>
      </ul>
    </section>"""
    else:
        latest = """    <section aria-labelledby="latest">
      <h2 id="latest">সাম্প্রতিক লেখা</h2>
      <p>এখনো কোনো লেখা যোগ হয়নি।</p>
    </section>"""

    return f"""{latest}
    <section aria-labelledby="prokashona">
      <h2 id="prokashona">প্রকাশনা</h2>
{book_block}{picture_block}{clip_block}
    </section>
"""


def groups(works: list[Work]) -> list[tuple[str, list[Work]]]:
    grouped: dict[str, list[Work]] = {}
    order: list[str] = []
    for work in works:
        if work.category_slug not in grouped:
            order.append(work.category_slug)
            grouped[work.category_slug] = []
        grouped[work.category_slug].append(work)
    return [(slug, grouped[slug]) for slug in order]


def index_body(works: list[Work]) -> str:
    if not works:
        return """    <div class="page-head">
      <h1>লেখা</h1>
    </div>
    <p>এখনো কোনো লেখা যোগ হয়নি।</p>
"""
    grouped = groups(works)
    jumps = " ".join(
        f'<a href="#{html.escape(slug)}">{html.escape(items[0].category_label)}</a>'
        for slug, items in grouped
    )
    parts = [
        """    <div class="page-head">
      <h1>লেখা</h1>
    </div>""",
        f'    <p class="jump" aria-label="বিভাগ">{jumps}</p>',
    ]
    for slug, items in grouped:
        entries = []
        for work in items:
            link = href(LEKHA_INDEX, work.output)
            snippet = excerpt(work.paragraphs, limit=155)
            snippet_html = f'\n          <p class="excerpt">{html.escape(snippet)}</p>' if snippet else ""
            entries.append(
                f"""        <li>
          <h3><a href="{html.escape(link)}">{html.escape(work.title)}</a></h3>
          <p class="meta-row">{meta_parts_html(work)}</p>{snippet_html}
        </li>"""
            )
        parts.append(
            f"""    <section class="archive-group" id="{html.escape(slug)}" aria-labelledby="{html.escape(slug)}-title">
      <div class="group-head">
        <h2 id="{html.escape(slug)}-title">{html.escape(items[0].category_label)}</h2>
        <span class="count">{bn_number(len(items))}</span>
      </div>
      <ul class="entry-list">
{chr(10).join(entries)}
      </ul>
    </section>"""
        )
    return "\n".join(parts) + "\n"


def placeholder_note(text: str) -> str:
    return f'    <p class="page-lead">{html.escape(text)}</p>\n'


def books_body(books: list[Book]) -> str:
    head = """    <div class="page-head">
      <h1>বই</h1>
    </div>
"""
    if not books:
        cards = """      <li class="profile is-draft">
        <div class="book-copy">
        <p class="draft-label">খসড়া</p>
        <h2>[বইয়ের নাম]</h2>
        <p class="meta-row"><span>[প্রকাশক]</span><span class="meta-sep" aria-hidden="true">·</span><span>[বছর]</span></p>
        <p>[এখানে বইয়ের সংক্ষিপ্ত পরিচিতি বসবে।]</p>
        </div>
      </li>
      <li class="profile is-draft">
        <div class="book-copy">
        <p class="draft-label">খসড়া</p>
        <h2>[দ্বিতীয় বই]</h2>
        <p class="meta-row"><span>[প্রকাশক]</span><span class="meta-sep" aria-hidden="true">·</span><span>[বছর]</span></p>
        <p>[আরও বই যোগ হলে এভাবে দেখা যাবে।]</p>
        </div>
      </li>"""
        return (
            head
            + placeholder_note("প্রকাশিত গ্রন্থের তালিকা এখানে থাকবে। নাম, প্রচ্ছদ ও পরিচিতি পরে যোগ করা হবে।")
            + f'    <ul class="book-grid">\n{cards}\n    </ul>\n'
        )

    items = []
    for book in books:
        bits = [html.escape(part) for part in (book.publisher, book.year_text) if part]
        meta = (
            '<p class="meta-row">'
            + '<span class="meta-sep" aria-hidden="true"> · </span>'.join(f"<span>{bit}</span>" for bit in bits)
            + "</p>"
            if bits
            else ""
        )
        note = "\n".join(f"          <p>{html.escape(paragraph)}</p>" for paragraph in book.paragraphs)
        buy = (
            f'        <p><a href="{html.escape(book.buy_url)}">কিনুন</a></p>'
            if book.buy_url
            else ""
        )
        if book.image:
            src = html.escape(href(BOI_INDEX, book.image))
            frame = f'<div class="clip-frame"><img src="{src}" alt="{html.escape(book.title)}"></div>'
        else:
            frame = ""
        items.append(
            f"""      <li>
        {frame}
        <div class="book-copy">
        <h2>{html.escape(book.title)}</h2>
        {meta}
        {note}
{buy}
        </div>
      </li>"""
        )
    return head + f'    <ul class="book-grid">\n{chr(10).join(items)}\n    </ul>\n'


def picture_books_body(books: list[PictureBook]) -> str:
    head = """    <div class="page-head">
      <h1>চিত্রিত</h1>
    </div>
"""
    if not books:
        return head + placeholder_note("চিত্রিত গল্পপুস্তিকা এখানে থাকবে।")
    items = []
    for book in books:
        bits = [html.escape(part) for part in (book.kind, book.year_text) if part]
        meta = (
            '<p class="meta-row">'
            + '<span class="meta-sep" aria-hidden="true"> · </span>'.join(f"<span>{bit}</span>" for bit in bits)
            + "</p>"
            if bits
            else ""
        )
        note = "\n".join(f"          <p>{html.escape(paragraph)}</p>" for paragraph in book.paragraphs)
        open_link = (
            f'        <p><a href="{html.escape(href(CHITRA_INDEX, book.booklet))}">পড়ুন</a></p>'
            if book.booklet
            else ""
        )
        if book.cover:
            src = html.escape(href(CHITRA_INDEX, book.cover))
            frame = f'<div class="clip-frame"><img src="{src}" alt="{html.escape(book.title)}"></div>'
        else:
            frame = ""
        items.append(
            f"""      <li>
        {frame}
        <div class="book-copy">
        <h2>{html.escape(book.title)}</h2>
        {meta}
        {note}
{open_link}
        </div>
      </li>"""
        )
    return (
        head
        + f'    <ul class="book-grid picture-grid">\n{chr(10).join(items)}\n    </ul>\n'
    )


def soundcloud_embed(url: str, title: str) -> str:
    src = (
        "https://w.soundcloud.com/player/?url="
        + quote(url, safe="")
        + "&color=%230d9488&auto_play=false&hide_related=true"
        "&show_comments=false&show_user=false&show_reposts=false&show_teaser=false"
    )
    return (
        f'<div class="sc-embed"><iframe title="{html.escape(title)}" '
        'width="100%" height="166" scrolling="no" frameborder="no" '
        f'allow="autoplay" loading="lazy" src="{html.escape(src)}"></iframe></div>'
    )


def songs_body(songs: list[Song]) -> str:
    head = """    <div class="page-head">
      <h1>গান</h1>
    </div>
"""
    lead = (
        f'    <p class="page-lead"><a href="{html.escape(SOUNDCLOUD_URL)}">'
        "সাউন্ডক্লাউডে শুনুন</a></p>\n"
    )
    if not songs:
        return head + lead + placeholder_note("গানের তালিকা এখানে থাকবে।")

    items = []
    for song in songs:
        date_html = ""
        if song.date_text:
            if song.ymd:
                year, month, day = song.ymd
                stamp = f"{year:04d}-{month:02d}-{day:02d}"
                date_html = (
                    f'<p class="meta-row"><span><time datetime="{stamp}">'
                    f"{html.escape(song.date_text)}</time></span></p>"
                )
            else:
                date_html = f'<p class="meta-row"><span>{html.escape(song.date_text)}</span></p>'
        note = "\n".join(f"          <p>{html.escape(paragraph)}</p>" for paragraph in song.paragraphs)
        title = html.escape(song.title)
        heading = f"<h2>{title}</h2>"
        player = (
            f"        {soundcloud_embed(song.listen_url, song.title)}"
            if song.listen_url
            else ""
        )
        items.append(
            f"""      <li>
        {heading}
        {date_html}
        {note}
{player}
      </li>"""
        )
    return head + lead + f'    <ul class="entry-list">\n{chr(10).join(items)}\n    </ul>\n'


def clippings_body(clippings: list[Clipping], from_page: Path) -> str:
    head = """    <div class="page-head">
      <h1>পত্রিকা</h1>
    </div>
"""
    if not clippings:
        cards = """      <li class="profile is-draft">
        <p class="draft-label">খসড়া</p>
        <h2>[শিরোনাম]</h2>
        <p class="meta-row"><span>[পত্রিকার নাম]</span><span class="meta-sep" aria-hidden="true">·</span><span>[তারিখ]</span></p>
        <p>[এখানে পত্রিকায় প্রকাশিত লেখার কাটআউট বসবে।]</p>
      </li>
      <li class="profile is-draft">
        <p class="draft-label">খসড়া</p>
        <h2>[দ্বিতীয় কাটআউট]</h2>
        <p class="meta-row"><span>[পত্রিকার নাম]</span><span class="meta-sep" aria-hidden="true">·</span><span>[তারিখ]</span></p>
        <p>[ছবি যোগ করলে সেটি এখানে দেখা যাবে।]</p>
      </li>"""
        return (
            head
            + placeholder_note("স্থানীয় পত্রিকায় প্রকাশিত লেখার কাটআউট এখানে থাকবে। ছবি ও বিবরণ পরে যোগ করা হবে।")
            + f'    <ul class="clip-grid">\n{cards}\n    </ul>\n'
        )

    items = []
    for clip in clippings:
        bits = [html.escape(part) for part in (clip.paper, clip.date_text) if part]
        meta = (
            '<p class="meta-row">'
            + '<span class="meta-sep" aria-hidden="true"> · </span>'.join(f"<span>{bit}</span>" for bit in bits)
            + "</p>"
            if bits
            else ""
        )
        note = "\n".join(f"          <p>{html.escape(paragraph)}</p>" for paragraph in clip.paragraphs)
        if clip.image:
            src = html.escape(href(from_page, clip.image))
            frame = f'<div class="clip-frame"><img src="{src}" alt="{html.escape(clip.title)}"></div>'
        else:
            frame = ""
        items.append(
            f"""      <li>
        {frame}
        <h2>{html.escape(clip.title)}</h2>
        {meta}
        {note}
      </li>"""
        )
    return head + f'    <ul class="clip-grid">\n{chr(10).join(items)}\n    </ul>\n'


def story_body(work: Work) -> str:
    back = href(work.output, LEKHA_INDEX)
    prose = "\n".join(f"      <p>{html.escape(paragraph)}</p>" for paragraph in work.paragraphs)
    return f"""    <p class="back"><a href="{html.escape(back)}">সব লেখা</a></p>
    <header class="story-header">
      <p class="kind">{html.escape(work.category_label)}</p>
      <h1>{html.escape(work.title)}</h1>
      <p class="meta-row">{meta_parts_html(work, include_author=True)}</p>
    </header>
    <article class="story">
{prose}
    </article>
    <p class="story-end"><a href="{html.escape(back)}">সব লেখা</a></p>
"""


def write_html(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def reset_lekha() -> None:
    if not LEKHA.exists():
        return
    for path in LEKHA.rglob("*.html"):
        path.unlink()
    directories = sorted((path for path in LEKHA.rglob("*") if path.is_dir()), reverse=True)
    for path in directories:
        if not any(path.iterdir()):
            path.rmdir()


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in {"a", "link", "img"}:
            return
        values = dict(attrs)
        href = values.get("href") or values.get("src")
        if href:
            self.hrefs.append((tag, href))


def check_links(paths: list[Path]) -> None:
    errors: list[str] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        if 'id="content"' not in text:
            errors.append(f"{path.name}: missing #content")
        parser = LinkParser()
        parser.feed(text)
        for _tag, link in parser.hrefs:
            target, _, fragment = link.partition("#")
            if target.startswith(("http://", "https://", "mailto:")):
                continue
            if target:
                resolved = (path.parent / target).resolve()
                if not resolved.is_file():
                    errors.append(f"{path.relative_to(ROOT).as_posix()} -> {link}")
            elif fragment and f'id="{fragment}"' not in text:
                errors.append(f"{path.relative_to(ROOT).as_posix()} missing #{fragment}")
    if errors:
        raise SystemExit("broken links:\n" + "\n".join(errors))


def check_palette() -> None:
    css = CSS.read_text(encoding="utf-8").lower()
    forbidden = ("#000000", "#800020", "#228b22", ": black", ": gray", ": grey")
    found = [token for token in forbidden if token in css]
    if found or not CSS.is_file():
        raise SystemExit("css/style.css is missing or uses an excluded color")


def warn(message: str) -> None:
    print("warning:", message.encode("ascii", "backslashreplace").decode(), file=sys.stderr)


def main() -> None:
    check_repair_map()
    check_palette()
    works = load_works()
    profile, is_draft = read_profile()
    photo = find_photo()
    reset_lekha()

    books = load_books()
    songs = load_songs()
    clippings = load_clippings()
    picture_books = load_picture_books()
    BOOKS_DIR.mkdir(exist_ok=True)
    SONGS_DIR.mkdir(exist_ok=True)
    NEWSPAPER_DIR.mkdir(exist_ok=True)
    ILLUSTRATED_DIR.mkdir(exist_ok=True)

    write_html(
        HOME,
        page(
            SITE_NAME,
            "ইলিয়াস ফারুকীর লেখা, বই, চিত্রিত গল্প, গান ও পত্রিকায় প্রকাশ।",
            href(HOME, CSS),
            "home",
            home_body(works, books, clippings, picture_books),
            HOME,
            profile,
            is_draft,
            photo,
        ),
    )

    write_html(
        LEKHA_INDEX,
        page(
            f"লেখা — {SITE_NAME}",
            "ইলিয়াস ফারুকীর প্রকাশিত লেখা।",
            href(LEKHA_INDEX, CSS),
            "lekha",
            index_body(works),
            LEKHA_INDEX,
            profile,
            is_draft,
            photo,
        ),
    )

    write_html(
        BOI_INDEX,
        page(
            f"বই — {SITE_NAME}",
            "ইলিয়াস ফারুকীর প্রকাশিত বই।",
            href(BOI_INDEX, CSS),
            "boi",
            books_body(books),
            BOI_INDEX,
            profile,
            is_draft,
            photo,
        ),
    )

    write_html(
        CHITRA_INDEX,
        page(
            f"চিত্রিত — {SITE_NAME}",
            "ইলিয়াস ফারুকীর ছোটগল্পের চিত্রিত পুস্তিকা।",
            href(CHITRA_INDEX, CSS),
            "chitra",
            picture_books_body(picture_books),
            CHITRA_INDEX,
            profile,
            is_draft,
            photo,
        ),
    )

    write_html(
        GAN_INDEX,
        page(
            f"গান — {SITE_NAME}",
            "ইলিয়াস ফারুকীর গানের কথা, সাউন্ডক্লাউডে শুনুন।",
            href(GAN_INDEX, CSS),
            "gan",
            songs_body(songs),
            GAN_INDEX,
            profile,
            is_draft,
            photo,
        ),
    )

    write_html(
        POTRIKA_INDEX,
        page(
            f"পত্রিকা — {SITE_NAME}",
            "স্থানীয় পত্রিকায় প্রকাশিত লেখার কাটআউট।",
            href(POTRIKA_INDEX, CSS),
            "potrika",
            clippings_body(clippings, POTRIKA_INDEX),
            POTRIKA_INDEX,
            profile,
            is_draft,
            photo,
        ),
    )

    written = [HOME, LEKHA_INDEX, BOI_INDEX, CHITRA_INDEX, GAN_INDEX, POTRIKA_INDEX]
    for work in works:
        description = excerpt(work.paragraphs) or work.title
        write_html(
            work.output,
            page(
                f"{work.title} — {SITE_NAME}",
                description,
                href(work.output, CSS),
                "lekha",
                story_body(work),
                work.output,
                profile,
                is_draft,
                photo,
                og_type="article",
            ),
        )
        written.append(work.output)

    check_links(written)
    print(
        f"built {len(works)} piece(s), {len(books)} book(s), "
        f"{len(songs)} song(s), {len(clippings)} clipping(s), "
        f"{len(picture_books)} picture book(s)"
    )


if __name__ == "__main__":
    main()
