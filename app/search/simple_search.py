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


class BM25Search:
    """
    BM25 search combining all content sources into a single corpus.

    Each section's corpus document is: "{title} {keywords} {page_text}"
    This ensures title, keywords, and page content all contribute to BM25 IDF.

    Additional boosts:
    - Title exact phrase match: 2x multiplier
    - Title word overlap: proportional bonus
    """

    def __init__(self, sections: List[Dict[str, Any]]):
        self.sections = sections

        # Build combined corpus: title + keywords + page_text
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

        tokenized = [self._tokenize(text) for text in self.corpus]
        self.bm25 = BM25Okapi(tokenized)
        print(f"BM25 index built on combined corpus ({len(self.sections)} docs)")

    def _tokenize(self, text: str) -> List[str]:
        return re.findall(r'\b\w+\b', text.lower())

    def _find_best_page(self, section: Dict[str, Any], query_tokens: List[str]) -> int:
        """
        Find the page within a section where query terms appear most prominently.

        Falls back to section['page'] if no per-page text is available.
        """
        page_texts = section.get('page_texts', [])
        if not page_texts:
            return section['page']

        # Count query token matches per page
        best_score = -1
        best_page = section['page']

        for pt in page_texts:
            text_lower = pt['text'].lower()
            score = sum(1 for qt in query_tokens if qt in text_lower)
            if score > best_score:
                best_score = score
                best_page = pt['page']

        return best_page

    def search(self, query: str, top_k: int = 5) -> List[SearchResult]:
        query_tokens = self._tokenize(query)

        if not query_tokens:
            return []

        # Primary BM25 scores from combined corpus
        bm25_scores = self.bm25.get_scores(query_tokens)

        # Title exact phrase match bonus
        query_lower = query.lower().strip()
        bonuses = np.zeros(len(self.sections))
        for i, s in enumerate(self.sections):
            t = s.get('title', '').lower()
            if query_lower in t:
                # Full phrase match in title: strong signal
                bonuses[i] = max(bm25_scores.max() * 2.0, 2.0)
            else:
                # Partial word match in title
                title_words = set(self._tokenize(t))
                query_word_overlap = sum(1 for qt in query_tokens if qt in title_words)
                if query_word_overlap > 0:
                    bonuses[i] = query_word_overlap / len(query_tokens) * max(bm25_scores.max() * 0.5, 0.5)

        # Section specificity: prefer deeper (more specific) sections
        # 9.6.4 > 9.6 for the same query, since child sections have actual content
        # while parent sections are often overview pages
        for i, s in enumerate(self.sections):
            depth = s['section_num'].count('.')  # 9.6=1, 9.6.4=2
            if depth >= 2:  # Subsection (has at least 3 parts like 9.6.4)
                bonuses[i] += bm25_scores.max() * 0.15 if bm25_scores.max() > 0 else 0.15

        # Combined score
        combined = bm25_scores + bonuses

        # Sort and return top results
        top_indices = np.argsort(combined)[::-1]

        results = []
        for idx in top_indices:
            if combined[idx] > 0:
                s = self.sections[idx]
                # Find the actual page within the section where query terms appear
                result_page = self._find_best_page(s, query_tokens)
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
