"""Telegram HTML matnini xavfsiz bo'lish (sof funksiyalar, tarmoqsiz).

Telegram cheklovlari: xabar 4096, rasm sarlavhasi 1024 belgi (UTF-16 birligida,
teglar tahlil qilingandan keyin). Matnni oddiy kesish ``<b>`` ni o'rtasidan yoki
ochiq teg bilan qoldirib, "can't parse entities" xatosini keltirib chiqaradi. Bu modul:
  * hech qachon teg yoki ``&amp;`` kabi entity o'rtasidan kesmaydi;
  * ochiq teglarni bo'lak oxirida yopib, keyingi bo'lakda qayta ochadi;
  * uzunlikni UTF-16 birligida o'lchaydi (emoji = 2).
"""

import html
import re
from typing import List, Optional, Tuple

_TAG_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9-]*)((?:\s[^<>]*)?)>")
_ENTITY_TAIL_RE = re.compile(r"&[#A-Za-z0-9]{0,10}$")


def utf16_len(s: str) -> int:
    """Telegram o'lchaydigan uzunlik: UTF-16 kod birliklari (emoji 2 ta)."""
    return len(s.encode("utf-16-le")) // 2


def _open_tags(text: str) -> Optional[List[Tuple[str, str]]]:
    """Ochiq qolgan teglar [(nom, ochuvchi matn)]; teglar buzuq bo'lsa None."""
    stack: List[Tuple[str, str]] = []
    for m in _TAG_RE.finditer(text):
        name = m.group(2).lower()
        if m.group(1):
            if not stack or stack[-1][0] != name:
                return None
            stack.pop()
        else:
            stack.append((name, m.group(0)))
    return stack


def is_balanced(text: str) -> bool:
    """Barcha teglar to'g'ri ochilib-yopilganmi."""
    return _open_tags(text) == []


def to_plain(text: str) -> str:
    """HTML dan oddiy matn (parse_mode siz qayta yuborish uchun)."""
    return html.unescape(re.sub(r"<[^>]*>", "", text))


def _cut_index(rest: str, budget: int) -> int:
    """rest ni qayerdan kesish: byudjetga sig'adigan, imkon qadar qator/bo'shliq
    chegarasida, teg yoki entity o'rtasida emas. Kamida 1 qaytaradi."""
    units = 0
    m = 0
    for i, ch in enumerate(rest):
        u = 2 if ord(ch) > 0xFFFF else 1
        if units + u > budget:
            break
        units += u
        m = i + 1
    m = max(m, 1)

    cut = m
    for sep in ("\n\n", "\n", " "):
        idx = rest.rfind(sep, 0, m + len(sep))
        if idx >= m // 2 and idx > 0:
            cut = idx
            break

    head = rest[:cut]
    lt, gt = head.rfind("<"), head.rfind(">")
    if lt > gt:
        cut = lt
    else:
        ent = _ENTITY_TAIL_RE.search(head)
        if ent:
            cut = ent.start()
    return cut if cut > 0 else m


def split_html(text: str, limit: int = 4000) -> List[str]:
    """Matnni limit (UTF-16) dan oshmaydigan, teglari yopilgan bo'laklarga bo'ladi."""
    text = str(text)
    if utf16_len(text) <= limit:
        return [text] if text else []

    reserve = min(64, limit // 8)  # yopuvchi teglar uchun joy
    chunks: List[str] = []
    carry = ""
    rest = text
    while rest:
        if utf16_len(carry) + utf16_len(rest) <= limit:
            chunks.append(carry + rest)
            break
        budget = max(limit - reserve - utf16_len(carry), 1)
        cut = _cut_index(rest, budget)
        head, tail = rest[:cut], rest[cut:]
        stack = _open_tags(carry + head)
        if stack is None:  # teglar buzuq: yopib-ochishga urinmaymiz
            chunks.append(carry + head)
            carry = ""
        else:
            closers = "".join(f"</{name}>" for name, _ in reversed(stack))
            chunks.append(carry + head + closers)
            carry = "".join(opening for _, opening in stack)
        rest = tail.lstrip()
    return chunks


def split_caption(text: str, limit: int = 1024) -> Tuple[str, str]:
    """(sarlavha, qoldiq). Sarlavha limit ga sig'ib, teglari to'g'ri yopilgan bo'ladi.

    Sig'masa — oxirgi mos qator chegarasida kesiladi, qoldiq alohida xabar bo'ladi.
    Mos chegara bo'lmasa sarlavha bo'sh, butun matn qoldiq (hech narsa yo'qolmaydi).
    """
    text = str(text)
    if utf16_len(text) <= limit:
        return text, ""
    for idx in range(len(text) - 1, 0, -1):
        if text[idx] != "\n":
            continue
        head = text[:idx]
        if utf16_len(head) <= limit and is_balanced(head):
            return head, text[idx:].lstrip()
    return "", text
