from collections import Counter

from helmet_scraper.models import suggest_lines


def test_names_are_grouped_by_first_word_with_page_counts():
    names = Counter({"AX9 MONO GLOSSY": 3, "AX9 MONO MATT": 2, "K3 BLACK": 4})
    suggestions = {first_word: (pages, splits) for first_word, pages, _, splits in suggest_lines(names)}
    assert suggestions["K3"] == (4, [])
    assert suggestions["AX9"][0] == 5


def test_a_group_with_several_well_supported_second_words_is_flagged_for_review():
    names = Counter({"AVIATOR 3 BURNOUT": 3, "AVIATOR 3 HIMA": 2, "AVIATOR ACE AMAZE": 4, "AVIATOR ACE BLACK": 2})
    [(first_word, pages, _, splits)] = suggest_lines(names)
    assert (first_word, pages) == ("AVIATOR", 11)
    assert dict(splits) == {"AVIATOR 3": 5, "AVIATOR ACE": 6}


def test_a_group_with_one_second_word_is_not_flagged():
    names = Counter({"RYZER EDGE": 2, "RYZER": 1})
    [(_, _, _, splits)] = suggest_lines(names)
    assert splits == []
