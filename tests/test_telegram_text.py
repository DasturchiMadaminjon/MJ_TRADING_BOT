"""utils/telegram_text.py: Telegram HTML matnini xavfsiz bo'lish (teg buzilmaydi)."""

import os
import re
import sys
from html.parser import HTMLParser

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils.telegram_text import (  # noqa: E402
    is_balanced,
    split_caption,
    split_html,
    to_plain,
    utf16_len,
)


class _Checker(HTMLParser):
    """Mustaqil tekshiruvchi: teglar to'g'ri ochilib-yopilganmi."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.errors = [], []

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        else:
            self.errors.append(tag)


def html_ok(s: str) -> bool:
    c = _Checker()
    c.feed(s)
    c.close()
    stray_lt = "<" in re.sub(r"<[^<>]*>", "", s)  # tegning o'rtasidan kesilgan
    cut_entity = re.search(r"&[#\w]{0,10}$", s) is not None  # &am | &#12 kabi
    return not (c.errors or c.stack or stray_lt or cut_entity)


def visible(s: str) -> str:
    return re.sub(r"\s+", "", re.sub(r"<[^>]*>", "", s))


def test_utf16_len_counts_emoji_as_two_units():
    assert utf16_len("abc") == 3
    assert utf16_len("📊") == 2
    assert utf16_len("a💰b") == 4


def test_is_balanced():
    assert is_balanced("<b>x</b> <code>y</code>")
    assert not is_balanced("<b>x")
    assert not is_balanced("x</b>")
    assert not is_balanced("<b><i>x</b></i>")
    assert is_balanced('<a href="https://t.me/x">go</a>')
    assert is_balanced("plain text, no tags")


def test_short_text_is_a_single_untouched_chunk():
    t = "<b>BTC</b> signal"
    assert split_html(t, 4000) == [t]


def test_long_text_splits_with_tags_closed_and_reopened():
    t = (
        "<b>"
        + "\n".join(f"qator {i} <code>{i * 7}</code>" for i in range(700))
        + "</b>"
    )
    chunks = split_html(t, 4000)
    assert len(chunks) > 1
    for ch in chunks:
        assert utf16_len(ch) <= 4000
        assert html_ok(ch), ch[-80:]
    assert visible("".join(chunks)) == visible(t)


def test_a_cut_never_lands_inside_a_tag_or_an_entity():
    # bo'shliq ham, yangi qator ham yo'q: kesish faqat qattiq bo'lishi mumkin
    t = "".join(f"<b>{i:03d}</b>&amp;" for i in range(400))
    chunks = split_html(t, 500)
    assert len(chunks) > 1
    for ch in chunks:
        assert utf16_len(ch) <= 500
        assert html_ok(ch), ch[-60:]
    assert visible("".join(chunks)) == visible(t)


def test_emoji_heavy_text_respects_the_utf16_limit():
    t = "\n".join("📊💰" * 20 for _ in range(300))
    chunks = split_html(t, 1000)
    assert all(utf16_len(c) <= 1000 for c in chunks)
    assert visible("".join(chunks)) == visible(t)


def test_prefers_a_paragraph_boundary():
    t = ("a" * 30 + "\n") * 3 + "\n" + ("b" * 30 + "\n") * 3  # 187 belgi
    assert split_html(t, 400) == [t]
    chunks = split_html(t, 150)
    assert chunks[0] == ("a" * 30 + "\n") * 2 + "a" * 30
    assert chunks[1].startswith("b" * 30)


def test_caption_that_fits_is_returned_whole():
    t = "<b>BTC/USDT</b>\nSELL"
    assert split_caption(t) == (t, "")


def test_long_caption_is_cut_at_a_line_and_the_rest_is_kept():
    t = "\n".join(f"<b>{i}</b> qator <code>{i}</code>" for i in range(120))
    cap, rest = split_caption(t, 1024)
    assert rest
    assert utf16_len(cap) <= 1024 and html_ok(cap)
    assert html_ok(rest)
    assert visible(cap + rest) == visible(t)


def test_caption_with_one_giant_open_tag_moves_entirely_to_the_text_message():
    t = "<pre>" + "x" * 3000 + "</pre>"
    cap, rest = split_caption(t, 1024)
    assert is_balanced(cap) and utf16_len(cap) <= 1024
    assert visible(cap + rest) == visible(t)


def test_to_plain_removes_tags_and_decodes_entities():
    assert to_plain("<b>Narx</b> 1 &lt; 2 &amp; <code>x</code>") == "Narx 1 < 2 & x"
    assert to_plain("keyin <i>buzuq") == "keyin buzuq"
