import json
import re
from typing import List, Dict, Any
import numpy as np


class SearchResult:
    def __init__(self, section_num: str, title: str, page: int, score: float, keywords: List[str]):
        self.section_num = section_num
        self.title = title
        self.page = page
        self.score = score
        self.keywords = keywords


# Russian suffixes for basic stemming
# Strips common endings to normalize word forms
_RUSSIAN_SUFFIXES = [
    # Noun/adjective endings
    'ия', 'ие', 'ый', 'ой', 'ая', 'ое', 'ые', 'ые',
    'ого', 'его', 'ому', 'ему', 'ыми', 'ими',
    'ами', 'ями', 'ах', 'ях', 'ам', 'ям',
    'ов', 'ев', 'ей', 'ий', 'ой',
    # Verb endings
    'ть', 'ться', 'ется', 'ются', 'ет', 'ют',
    'ет', 'ит', 'им', 'ите', 'ат', 'ят',
    # Plural/general
    'ами', 'иями', 'ей', 'ов',
    # Common case endings (3+ chars to avoid over-stemming)
    'ого', 'ему', 'ыми', 'ими',
    'ами', 'ями',
]

# Minimum stem length to avoid over-stemming
_MIN_STEM = 3


def _stem_word(word: str) -> str:
    """Simple Russian stemmer — strips common suffixes."""
    if len(word) <= _MIN_STEM + 2:
        return word
    word_lower = word.lower()
    for suffix in _RUSSIAN_SUFFIXES:
        if word_lower.endswith(suffix):
            stem = word_lower[:-len(suffix)]
            if len(stem) >= _MIN_STEM:
                return stem
    return word_lower


def _tokenize(text: str) -> List[str]:
    """Tokenize text into stemmed words."""
    words = re.findall(r'[А-Яа-яёЁA-Za-z]{3,}', text.lower())
    return [_stem_word(w) for w in words]


class BM25Search:
    """
    BM25 search with Russian stemming and keyword boosting.

    Corpus: {title} {keywords} {page_text} per section.
    Boosts: title phrase match (3x), keyword overlap (0.8x), subsection (0.15x).
    """

    def __init__(self, sections: List[Dict[str, Any]]):
        self.sections = sections
        self.corpus = []
        for s in sections:
            parts = [
                s.get('title', ''),
                ' '.join(s.get('keywords', [])),
                s.get('page_text', ''),
            ]
            self.corpus.append(' '.join(parts))
        self._build_index()

    def _build_index(self):
        from rank_bm25 import BM25Okapi
        tokenized = [_tokenize(text) for text in self.corpus]
        self.bm25 = BM25Okapi(tokenized)
        print(f"BM25 index built on stemmed corpus ({len(self.sections)} docs)")

    def _find_best_page(self, section: Dict[str, Any], query_stems: List[str]) -> int:
        """Find the page within a section where query terms appear most."""
        page_texts = section.get('page_texts', [])
        if not page_texts:
            return section['page']

        best_score = -1
        best_page = section['page']

        for pt in page_texts:
            text_lower = pt['text'].lower()
            # Tokenize and stem the page text for matching
            page_stems = set(_tokenize(text_lower))
            score = sum(1 for qs in query_stems if qs in page_stems)
            if score > best_score:
                best_score = score
                best_page = pt['page']

        return best_page

    def search(self, query: str, top_k: int = 5) -> List[SearchResult]:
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

            # Full phrase match in title (case-insensitive)
            if query_lower in t:
                bonuses[i] = max_bm25 * 3.0
            else:
                # Stemmed query words in title
                query_word_overlap = sum(1 for qs in query_stems if qs in t_stems)
                if query_word_overlap > 0:
                    bonuses[i] += (query_word_overlap / len(query_stems)) * max_bm25 * 0.8

            # Query stems in curated keywords
            kw_stems = set(_tokenize(' '.join(s.get('keywords', []))))
            kw_overlap = sum(1 for qs in query_stems if qs in kw_stems)
            if kw_overlap > 0:
                bonuses[i] += (kw_overlap / len(query_stems)) * max_bm25 * 0.8

        # Subsection boost: deeper sections are more specific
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
                results.append(SearchResult(
                    section_num=s['section_num'],
                    title=s['title'],
                    page=result_page,
                    score=float(combined[idx]),
                    keywords=s.get('keywords', [])
                ))
                if len(results) >= top_k:
                    break

        return results


def load_index(path: str = 'data/sections_index.json') -> List[Dict[str, Any]]:
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def create_search_engine(sections: List[Dict[str, Any]] = None) -> BM25Search:
    if sections is None:
        sections = load_index()
    return BM25Search(sections)
