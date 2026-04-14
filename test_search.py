#!/usr/bin/env python3
"""
Verify search results against known correct answers.

Each test case has:
- query: the search query
- expected_section: the correct section number
- expected_page_range: acceptable page range (min, max)
"""

import json
import re
import sys
from rank_bm25 import BM25Okapi
import numpy as np


# Copy of the stemmer from simple_search
_RUSSIAN_SUFFIXES = [
    'ия', 'ие', 'ый', 'ой', 'ая', 'ое', 'ые', 'ые',
    'ого', 'его', 'ому', 'ему', 'ыми', 'ими',
    'ами', 'ями', 'ах', 'ях', 'ам', 'ям',
    'ов', 'ев', 'ей', 'ий', 'ой',
    'ть', 'ться', 'ется', 'ются', 'ет', 'ют',
    'ет', 'ит', 'им', 'ите', 'ат', 'ят',
    'ами', 'иями', 'ей', 'ов',
    'ого', 'ему', 'ыми', 'ими',
    'ами', 'ями',
]
_MIN_STEM = 3

def _stem_word(word):
    if len(word) <= _MIN_STEM + 2:
        return word
    word_lower = word.lower()
    for suffix in _RUSSIAN_SUFFIXES:
        if word_lower.endswith(suffix):
            stem = word_lower[:-len(suffix)]
            if len(stem) >= _MIN_STEM:
                return stem
    return word_lower

def _tokenize(text):
    words = re.findall(r'[А-Яа-яёЁA-Za-z]{3,}', text.lower())
    return [_stem_word(w) for w in words]


def load_index():
    with open('data/sections_index.json', 'r', encoding='utf-8') as f:
        return json.load(f)


class TestSearch:
    def __init__(self, sections):
        self.sections = sections
        self._build_index()

    def _build_index(self):
        self.corpus = []
        for s in self.sections:
            parts = [
                s.get('title', ''),
                ' '.join(s.get('keywords', [])),
                s.get('page_text', ''),
            ]
            self.corpus.append(' '.join(parts))

        tokenized = [_tokenize(text) for text in self.corpus]
        self.bm25 = BM25Okapi(tokenized)

    def _find_best_page(self, section, query_stems):
        page_texts = section.get('page_texts', [])
        if not page_texts:
            return section['page']

        best_score = -1
        best_page = section['page']

        for pt in page_texts:
            page_stems = set(_tokenize(pt['text']))
            score = sum(1 for qs in query_stems if qs in page_stems)
            if score > best_score:
                best_score = score
                best_page = pt['page']

        return best_page

    def search(self, query, top_k=5):
        query_stems = _tokenize(query)
        if not query_stems:
            return []

        bm25_scores = self.bm25.get_scores(query_stems)

        query_lower = query.lower().strip()
        bonuses = np.zeros(len(self.sections))
        max_bm25 = bm25_scores.max() if bm25_scores.max() > 0 else 1.0

        for i, s in enumerate(self.sections):
            t = s.get('title', '').lower()
            t_stems = set(_tokenize(t))

            if query_lower in t:
                bonuses[i] = max_bm25 * 3.0
            else:
                query_word_overlap = sum(1 for qs in query_stems if qs in t_stems)
                if query_word_overlap > 0:
                    bonuses[i] += (query_word_overlap / len(query_stems)) * max_bm25 * 0.8

            kw_stems = set(_tokenize(' '.join(s.get('keywords', []))))
            kw_overlap = sum(1 for qs in query_stems if qs in kw_stems)
            if kw_overlap > 0:
                bonuses[i] += (kw_overlap / len(query_stems)) * max_bm25 * 0.8

        for i, s in enumerate(self.sections):
            depth = s['section_num'].count('.')
            if depth >= 2:
                bonuses[i] += max_bm25 * 0.15

        combined = bm25_scores + bonuses
        top_indices = np.argsort(combined)[::-1]

        results = []
        for idx in top_indices:
            if combined[idx] > 0:
                s = self.sections[idx]
                result_page = self._find_best_page(s, query_stems)
                results.append({
                    'section': s['section_num'],
                    'title': s['title'],
                    'page': result_page,
                    'score': float(combined[idx]),
                })
                if len(results) >= top_k:
                    break

        return results


# Test cases: (query, expected_sections, expected_page_min, expected_page_max)
# expected_sections: list of acceptable section numbers (first match in any wins)
TEST_CASES = [
    ("Поля", ["2.3.3", "2.5.4"], 397, 466),
    ("двоичная арифметика", ["2.3.2", "2.3.3"], 394, 400),
    ("Китайская теорема об остатках", ["2.4.7"], 440, 442),
    ("Система остаточных классов", ["2.4.8"], 442, 444),
    ("задача штейнера", ["9.6.4"], 1546, 1550),
    ("Теорема Эйлера", ["2.4.9"], 444, 448),
    ("графы", ["7.1", "7.3.1", "7.3.2", "7.3.7"], 1160, 1230),
    ("бинарное отношение", ["1.4.4", "7.5.1"], 166, 1256),
]


def run_tests():
    sections = load_index()
    tester = TestSearch(sections)

    passed = 0
    failed = 0

    print(f"Running {len(TEST_CASES)} search tests...\n")

    for query, exp_sections, exp_min, exp_max in TEST_CASES:
        results = tester.search(query, top_k=5)

        if not results:
            print(f"FAIL: '{query}' — no results")
            failed += 1
            continue

        first = results[0]
        page_ok = exp_min <= first['page'] <= exp_max
        section_ok = first['section'] in exp_sections

        status = "PASS" if (page_ok and section_ok) else "FAIL"

        if status == "PASS":
            passed += 1
        else:
            failed += 1

        print(f"{status}: '{query}'")
        print(f"  Expected: §{'/'.join(exp_sections)} page {exp_min}-{exp_max}")
        print(f"  Got:      §{first['section']} page={first['page']} (score={first['score']:.1f})")

        # Show top 3 for context
        for i, r in enumerate(results[:3], 1):
            if i > 1:
                print(f"  #{i}: §{r['section']} page={r['page']} ({r['title'][:40]})")
        print()

    print(f"{'='*50}")
    print(f"Results: {passed}/{len(TEST_CASES)} passed, {failed} failed")

    return failed == 0


if __name__ == '__main__':
    success = run_tests()
    sys.exit(0 if success else 1)
