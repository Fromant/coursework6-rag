"""
Key terms table parser.

Extracts key terms from the "Ключевые термины и обозначения" tables
found at the beginning of each unit in the textbook.

Table format (3 columns extracted as sequential lines):
    1.1.1.                        ← section number
    Элементы и множе-              ← title (may span 1-2 lines with hyphenation)
    ста
    ∈ — отношение принадлежности; ← key terms (may span 1-3+ lines, semicolon-separated)
    ∅ — пустое множество;
    ...

The key heuristic: title lines have NO semicolons, key term lines DO.
"""

import re
from typing import List, Dict, Any
import fitz

from app.processors.text_cleaner import is_valid_keyword


class KeyTermsTableParser:
    """
    Parses key terms tables from textbook units.

    The tables have 3 columns that PyMuPDF extracts as sequential text lines:
    - Section number (e.g., "1.1.1.")
    - Section title (may span multiple lines, with hyphenation)
    - Key terms (semicolon-separated, may span multiple lines)

    Detection: a line with semicolons = key terms. Lines without semicolons
    after a section number = title.
    """

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path

    def find_key_terms_pages(self) -> List[int]:
        """Find all pages containing key terms tables."""
        doc = fitz.open(self.pdf_path)
        pages_with_tables = []

        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text")
            if "Ключевые термины и обозначения" in text:
                pages_with_tables.append(page_num)

        doc.close()
        return pages_with_tables

    def parse_key_terms_page(self, page_num: int) -> List[Dict[str, Any]]:
        """
        Parse a single key terms table page.

        Returns:
            List of dicts with section_num, section_title, key_terms
        """
        doc = fitz.open(self.pdf_path)
        page = doc[page_num]
        text = page.get_text("text")
        doc.close()

        # Find the table content after "Ключевые термины и обозначения"
        idx = text.find("Ключевые термины и обозначения")
        if idx == -1:
            return []

        table_text = text[idx + len("Ключевые термины и обозначения"):]

        # Fix hyphenated line breaks BEFORE parsing
        table_text = re.sub(r'(\w+)-\s*\n\s*(\w+)', r'\1\2', table_text)

        lines = table_text.split('\n')
        entries = []

        current_section = None
        current_title_parts = []
        current_terms_parts = []
        state = 'looking_for_section'  # looking_for_section | in_title | in_terms

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Check if this is a section number line (standalone)
            section_match = re.match(r'^(\d+\.\d+(?:\.\d+)?)\.?\*?\s*$', line)

            # Also check for section number with inline title (e.g., "9.6.3.* Алгоритм Краскала")
            section_title_match = re.match(r'^(\d+\.\d+(?:\.\d+)?)\.?\*?\s+([А-Яа-яёЁA-Z][^\n]{2,150})$', line)

            if section_title_match:
                # Section number + title on same line
                new_section = section_title_match.group(1).strip()
                new_title = section_title_match.group(2).strip()

                # Save previous entry
                if current_section and current_title_parts:
                    entries.append(self._build_entry(
                        current_section, current_title_parts, current_terms_parts
                    ))

                current_section = new_section
                current_title_parts = [new_title]
                current_terms_parts = []
                state = 'in_title'
                continue

            if section_match:
                # Save previous entry
                if current_section and current_title_parts:
                    entries.append(self._build_entry(
                        current_section, current_title_parts, current_terms_parts
                    ))

                current_section = section_match.group(1).strip()
                current_title_parts = []
                current_terms_parts = []
                state = 'in_title'
                continue

            if current_section is None:
                continue

            if state == 'in_title':
                # Detect if this line is key terms or still part of the title.
                # Key terms lines have list-like punctuation:
                #   - semicolons: "термин1; термин2"
                #   - comma + word: "термин1, термин2, термин3"
                # Title lines are short noun phrases without lists.
                if ';' in line or re.search(r',\s*[А-Яа-яA-Za-z]', line):
                    state = 'in_terms'
                    current_terms_parts.append(line)
                else:
                    current_title_parts.append(line)

            elif state == 'in_terms':
                # Check for section number + inline title
                if section_title_match:
                    entries.append(self._build_entry(
                        current_section, current_title_parts, current_terms_parts
                    ))
                    current_section = section_title_match.group(1).strip()
                    current_title_parts = [section_title_match.group(2).strip()]
                    current_terms_parts = []
                    state = 'in_title'
                # Check for standalone section number
                elif section_match:
                    entries.append(self._build_entry(
                        current_section, current_title_parts, current_terms_parts
                    ))
                    current_section = re.match(
                        r'^(\d+\.\d+(?:\.\d+)?)\.?\*?\s*$', line
                    ).group(1).strip()
                    current_title_parts = []
                    current_terms_parts = []
                    state = 'in_title'
                else:
                    # Continuation of key terms (might not have semicolons on every line)
                    current_terms_parts.append(line)

        # Save last entry
        if current_section and current_title_parts:
            entries.append(self._build_entry(
                current_section, current_title_parts, current_terms_parts
            ))

        return entries

    def _build_entry(
        self,
        section_num: str,
        title_parts: List[str],
        terms_parts: List[str],
    ) -> Dict[str, Any]:
        """Build a parsed entry from collected parts."""
        # Join title parts and clean up
        title = ' '.join(title_parts).strip()
        title = re.sub(r'\s+', ' ', title)

        # Parse key terms from the terms text
        full_terms_text = ' '.join(terms_parts)
        key_terms = self._parse_key_terms_text(full_terms_text)

        return {
            'section_num': section_num.rstrip('.* '),
            'section_title': title,
            'key_terms': key_terms,
        }

    def _parse_key_terms_text(self, text: str) -> List[str]:
        """
        Parse key terms from semicolon-separated text.

        Format: "термин1; термин2, подтермин2; термин3"
        Also handles: "∈ — отношение принадлежности; ∅ — пустое множество"
        """
        terms = []

        # Split by semicolons (primary separator)
        parts = text.split(';')

        for part in parts:
            part = part.strip()
            if not part:
                continue

            # Remove mathematical notation and symbols (∅, ∈, ⊂, etc.)
            # Also remove definitions like "X — определение"
            # We want just the term names

            # Split by commas and em-dashes for multi-term lines
            subparts = re.split(r'[,\u2014\u2013—]+', part)

            for subpart in subparts:
                subpart = subpart.strip()
                if not subpart:
                    continue

                # For "∈ — отношение принадлежности", extract "отношение принадлежности"
                # Remove leading symbols
                subpart = re.sub(r'^[∅∈∀∃⊂⊃⊆⊇∪∩∑∏≈≤≥≠±×÷∞¬∧∨→↔\|{}()]+[\s—-]*', '', subpart)
                subpart = subpart.strip(' —-')

                if not subpart:
                    continue

                # Extract Russian/English words (3+ chars)
                words = re.findall(r'[А-Яа-яёЁA-Za-z]{3,}', subpart)

                if not words:
                    continue

                term = ' '.join(words)

                # Validate
                if 3 <= len(term) <= 100 and is_valid_keyword(words[0]):
                    # Limit to 4 words per term (avoids run-on phrases)
                    if len(words) <= 4:
                        terms.append(term.lower())

        return terms

    def extract_all_key_terms(self) -> Dict[str, List[str]]:
        """
        Extract key terms from all tables in the PDF.

        Returns:
            Dict mapping section_num -> list of key terms
        """
        table_pages = self.find_key_terms_pages()
        print(f"Found {len(table_pages)} pages with key terms tables")

        all_key_terms = {}

        for page_num in table_pages:
            entries = self.parse_key_terms_page(page_num)

            for entry in entries:
                section_num = entry['section_num']
                key_terms = entry['key_terms']

                if section_num and key_terms:
                    if section_num not in all_key_terms:
                        all_key_terms[section_num] = []
                    all_key_terms[section_num].extend(key_terms)

        # Deduplicate terms for each section
        for section_num in all_key_terms:
            all_key_terms[section_num] = sorted(list(set(all_key_terms[section_num])))

        sections_with_terms = sum(1 for v in all_key_terms.values() if v)
        total_terms = sum(len(v) for v in all_key_terms.values())

        print(f"Extracted key terms for {sections_with_terms} sections ({total_terms} total terms)")
        return all_key_terms
