import re
from functools import lru_cache

from helmet_scraper.names import collapse_whitespace

HAN_RUN = re.compile(r"[㐀-䶿一-鿿豈-﫿]+")
THAI_RUN = re.compile(r"[฀-๿]+")
JAPANESE_KANA = re.compile(r"[぀-ヿ]")
NATIVE_SCRIPT = re.compile(r"[฀-๿぀-ヿ㐀-䶿一-鿿豈-﫿가-힯]")


def has_native_script(text: str) -> bool:
    return bool(NATIVE_SCRIPT.search(text))


@lru_cache(maxsize=4096)
def romanize(text: str) -> str:
    if not has_native_script(text):
        return text
    if not JAPANESE_KANA.search(text):
        text = HAN_RUN.sub(lambda run: f" {_pinyin(run.group(0))} ", text)
    text = THAI_RUN.sub(lambda run: f" {_royal_thai(run.group(0))} ", text)
    return collapse_whitespace(text).strip()


def _pinyin(han: str) -> str:
    from pypinyin import lazy_pinyin

    return "".join(lazy_pinyin(han)).capitalize()


def _royal_thai(thai: str) -> str:
    from pythainlp.tokenize import word_tokenize
    from pythainlp.transliterate import romanize as thai_romanize

    words = []
    for word in word_tokenize(thai, keep_whitespace=False):
        latin = THAI_RUN.sub("", thai_romanize(word, engine="royin"))
        if latin:
            words.append(latin.capitalize())
    return " ".join(words)
