"""Приведение топонимов к именительному падежу (pymorphy3)"""
import logging
from functools import lru_cache

import pymorphy3

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _analyzer() -> pymorphy3.MorphAnalyzer:
    return pymorphy3.MorphAnalyzer()


def normalize_toponym(word: str) -> str:
    """Приводит топоним к именительному падежу; при ошибке возвращает слово как есть"""
    try:
        return _normalize(word)
    except Exception as e:
        logger.debug("Не удалось нормализовать '%s': %s", word, e)
        return word


def _normalize(word: str) -> str:
    morph = _analyzer()
    parses = morph.parse(word)
    if not parses:
        return word

    best_form = None
    best_score = -1

    for parse in parses:
        tags = str(parse.tag)
        if 'VERB' in tags or 'INFN' in tags:
            continue
        if 'NOUN' not in tags and 'Geox' not in tags:
            continue

        inflected = parse.inflect({'nomn'})
        if not inflected:
            continue
        candidate = inflected.word

        score = 0
        if 'Geox' in tags:
            score += 5
        if abs(len(candidate) - len(word)) <= 2:
            score += 2
        if candidate and word and candidate[0] == word[0].lower():
            score += 1

        if score > best_score:
            best_score = score
            best_form = candidate

    if not best_form:
        best_form = word

    if word.lower().endswith('це'):
        variant = word[:-2] + 'ец'
        if _is_known_noun_or_geox(morph, variant):
            best_form = variant

    if all('Geox' not in str(parse.tag) for parse in parses) and word.lower().endswith('е'):
        bad_base = best_form.lower() == word.lower() or best_form.lower().endswith('о')
        if bad_base:
            soft_variant = word[:-1] + 'ь'
            if _is_known_noun_or_geox(morph, soft_variant):
                best_form = soft_variant

    if word and word[0].isupper():
        return best_form.capitalize()
    return best_form


def _is_known_noun_or_geox(morph: pymorphy3.MorphAnalyzer, word: str) -> bool:
    for parse in morph.parse(word):
        tags = str(parse.tag)
        if ('NOUN' in tags or 'Geox' in tags) and parse.normal_form == word.lower():
            return True
    return False
