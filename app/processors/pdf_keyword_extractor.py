"""
Keyword merging and subject index parser.

Combines keywords from authoritative sources:
1. Key terms tables (авторские ключевые термины) — highest priority
2. Subject index (предметный указатель) — medium priority

Red text extraction has been removed — it produces too much noise.
"""

import re
from typing import List, Dict, Any
import fitz

from app.processors.text_cleaner import is_valid_keyword


class SubjectIndexParser:
    """
    Parses the предметный указатель (subject index) from the end of the PDF.

    This is the authoritative source for keywords and their page references.
    Format is typically: "Keyword, page_number" or "Keyword, page_numbers"
    """

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path

    def _find_subject_index_pages(self) -> List[int]:
        """Find pages containing the предметный указатель."""
        doc = fitz.open(self.pdf_path)
        index_pages = []

        # Check last 50 pages
        search_pages = range(max(0, len(doc) - 50), len(doc))

        # Pattern: "Term (translation), number"
        index_pattern = re.compile(r'[А-Яа-яёЁ]{3,}\s*\([^)]+\)\s*,\s*\d+', re.MULTILINE)

        for page_num in search_pages:
            page = doc[page_num]
            text = page.get_text("text")
            text_lower = text.lower()

            # Check for header
            index_headers = [
                "предметный указатель",
                "предметный",
                "указатель",
                "алфавитный указатель",
                "индекс",
            ]
            has_header = any(h in text_lower for h in index_headers)

            # Check for format match
            format_matches = len(index_pattern.findall(text))

            if has_header or format_matches >= 5:
                index_pages.append(page_num)

        doc.close()

        if len(index_pages) > 0:
            min_page = min(index_pages)
            max_page = max(index_pages)
            index_pages = list(range(min_page, max_page + 1))

        return index_pages

    def _parse_index_page(self, page: fitz.Page) -> List[Dict[str, Any]]:
        """Parse a single subject index page."""
        keywords = []
        text = page.get_text("text")

        # Join continuation lines
        lines = text.split('\n')
        joined_lines = []
        current_line = ""

        for line in lines:
            line = line.strip()
            if not line:
                if current_line:
                    joined_lines.append(current_line)
                    current_line = ""
                continue

            if re.search(r',\s*\d+\s*$', line):
                if current_line:
                    current_line += " " + line
                    joined_lines.append(current_line)
                    current_line = ""
                else:
                    joined_lines.append(line)
            else:
                if current_line:
                    current_line += " " + line
                else:
                    current_line = line

        if current_line:
            joined_lines.append(current_line)

        # Parse entries
        pattern = r'([А-Яа-яёЁA-Za-z][А-Яа-яёЁA-Za-z\s\-\']+?)(?:\s*\([^)]*\))?(?:\s*\n\s*[А-Яа-яёЁA-Za-z][А-Яа-яёЁA-Za-z\s\-\']*\s*\([^)]*\))?\s*,\s*(\d+(?:\s*,\s*\d+)*)'

        for full_line in joined_lines:
            if not full_line or len(full_line) < 5:
                continue

            if any(skip in full_line.lower() for skip in ['содержание', 'оглавление', 'введение']):
                continue

            for match in re.finditer(pattern, full_line):
                keyword = match.group(1).strip()
                pages_str = match.group(2)

                try:
                    pages = [int(p.strip()) for p in pages_str.split(',')]
                except ValueError:
                    continue

                keyword = re.sub(r'\s+', ' ', keyword).rstrip('-\n').strip()
                if 2 <= len(keyword) <= 100 and all(1 <= p <= 3000 for p in pages) and is_valid_keyword(keyword):
                    keywords.append({
                        "keyword": keyword.lower(),
                        "pages": pages,
                    })

        return keywords

    def extract_subject_index(self) -> Dict[str, List[int]]:
        """Extract the complete subject index."""
        index_pages = self._find_subject_index_pages()

        if not index_pages:
            print("⚠️  Subject index (предметный указатель) not found")
            return {}

        print(f"Found subject index on {len(index_pages)} pages")

        doc = fitz.open(self.pdf_path)
        all_keywords = {}

        for page_num in index_pages:
            page = doc[page_num]
            keywords = self._parse_index_page(page)

            for kw in keywords:
                keyword = kw["keyword"]
                if keyword not in all_keywords:
                    all_keywords[keyword] = []
                all_keywords[keyword].extend(kw["pages"])

        doc.close()

        for keyword in all_keywords:
            all_keywords[keyword] = sorted(list(set(all_keywords[keyword])))

        print(f"Extracted {len(all_keywords)} keywords from subject index")
        return all_keywords


class KeywordMerger:
    """Merges keywords from key_terms tables and subject index with priority."""

    @staticmethod
    def merge_keywords(
        key_terms: Dict[str, List[str]],
        subject_index: Dict[str, List[int]],
        sections: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Merge keywords into sections.

        Priority: key_terms (from tables) > subject_index (by page proximity).

        Args:
            key_terms: section_num -> [keywords] from tables
            subject_index: keyword -> [page_nums] from предметный указатель
            sections: list of section dicts to update

        Returns:
            Updated sections list
        """
        # Build subject_index page -> keywords mapping
        subject_index_by_page = {}
        for keyword, pages in subject_index.items():
            for page in pages:
                if page not in subject_index_by_page:
                    subject_index_by_page[page] = []
                subject_index_by_page[page].append(keyword)

        for section in sections:
            section_num = section["section_num"]
            page = section["page"]

            # Direct source
            table_kw = key_terms.get(section_num, [])

            # Subject index: exact page match, then ±2 tolerance
            subject_kw = []
            for offset in range(3):  # 0, 1, 2
                for nearby in [page - offset, page + offset] if offset > 0 else [page]:
                    if nearby in subject_index_by_page:
                        subject_kw.extend(subject_index_by_page[nearby])
                        break  # Only take the closest match
            subject_kw = list(dict.fromkeys(subject_kw))  # Preserve order, dedup

            # Merge with priority
            merged = []
            seen = set()

            for keyword in table_kw:
                kw = keyword.lower()
                if kw not in seen and is_valid_keyword(keyword):
                    merged.append(keyword)
                    seen.add(kw)

            for keyword in subject_kw:
                kw = keyword.lower()
                if kw not in seen and is_valid_keyword(keyword):
                    merged.append(keyword)
                    seen.add(kw)

            # Keep top 15 keywords
            section["keywords"] = merged[:15]
            section["keywords_by_source"] = {
                "key_terms": len(table_kw),
                "subject_index": len(subject_kw),
            }

        return sections
