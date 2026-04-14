#!/usr/bin/env python3
"""
Build keywords and questions from PDF.

Extracts sections, keywords from key terms tables and subject index,
and generates template-based questions.

Runs completely offline - no LLM required!

Usage:
    python build_keywords.py --pdf books/DM2024.pdf
    python build_keywords.py --pdf books/DM2024.pdf --output data/sections_index.json
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional

import fitz

from app.processors.pdf_keyword_extractor import SubjectIndexParser, KeywordMerger
from app.processors.key_terms_table_parser import KeyTermsTableParser
from app.processors.question_template_generator import QuestionTemplateGenerator


class SectionExtractor:
    """Extracts sections from PDF using pattern matching."""

    def __init__(self, pdf_path: str):
        self.pdf_path = pdf_path

    def extract_sections(self) -> List[Dict[str, Any]]:
        """Extract all sections from PDF."""
        print("Extracting sections from PDF...")
        doc = fitz.open(self.pdf_path)
        print(f"PDF has {len(doc)} pages")

        # Section headers appear at the START of a line in the PDF
        section_pattern = re.compile(
            r'^(\d+\.\d+(?:\.\d+)?)\.?\s+([А-Яа-яёЁA-Z][^\n\r]{2,200})',
            re.MULTILINE
        )

        # First pass: identify TOC/overview pages
        toc_overview_pages = set()

        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text")
            if not text:
                continue
            matches = list(section_pattern.finditer(text))

            # TOC pages: many sections from different units
            if len(matches) > 5:
                toc_overview_pages.add(page_num)
                continue

            # Unit overview pages: 2+ subsections of the same unit
            if len(matches) >= 2:
                unit_prefixes = {}
                for m in matches:
                    parts = m.group(1).split('.')
                    prefix = '.'.join(parts[:2]) if len(parts) >= 2 else m.group(1)
                    unit_prefixes.setdefault(prefix, []).append(m.group(1))

                for prefix, sec_nums in unit_prefixes.items():
                    sub_sections = [s for s in sec_nums if len(s.split('.')) >= 3]
                    if len(sub_sections) >= 2:
                        toc_overview_pages.add(page_num)
                        break

            # Pages with unit-level (X/Y) headers + subsections
            unit_headers = [m for m in matches
                          if re.search(r'\(\d+/\d+\)', m.group(2))
                          and len(m.group(1).split('.')) <= 2]
            if unit_headers and len(matches) >= 2:
                toc_overview_pages.add(page_num)

        print(f"Found {len(toc_overview_pages)} TOC/overview pages")

        sections = []
        for page_num in range(len(doc)):
            if page_num % 100 == 0:
                print(f"Processing page {page_num + 1}/{len(doc)}")

            page = doc[page_num]
            text = page.get_text("text")

            if not text:
                continue

            matches = list(section_pattern.finditer(text))

            # TOC pages: skip entirely
            if page_num in toc_overview_pages and len(matches) > 5:
                continue

            # Unit overview pages: extract ONLY unit-level headers
            if page_num in toc_overview_pages:
                unit_headers = [m for m in matches if len(m.group(1).split('.')) == 2]
                if unit_headers:
                    matches = [unit_headers[0]]
                else:
                    continue

            for match in matches:
                section_num = match.group(1)
                raw_title = match.group(2).strip()

                section_title = self._clean_title(raw_title)
                if not section_title:
                    continue

                sec_parts = section_num.split('.')
                if not all(p.isdigit() and 1 <= int(p) <= 999 for p in sec_parts):
                    continue
                if sec_parts[0] == '0':
                    continue

                sections.append({
                    'section_num': section_num,
                    'title': section_title,
                    'page': page_num + 1,
                    'keywords': [],
                    'quiz_questions': [],
                })

        doc.close()

        # Filter out index-of-names sections
        real_sections = []
        for s in sections:
            title = s['title']
            is_names_index = False
            if s['page'] > 1650:
                if re.match(r'^[А-ЯЁA-Z\s\-]{3,30}$', title) and len(title) < 50:
                    is_names_index = True
                elif re.match(r'^[А-ЯЁA-Z]{3,}\s+[А-Яа-яA-Za-z]', title) and len(title) < 80:
                    is_names_index = True
            if is_names_index:
                continue
            real_sections.append(s)

        # Filter out TOC entries (pages < 10)
        content_sections = [s for s in real_sections if s['page'] >= 10]

        # Deduplicate: keep EARLIEST page for each section number
        seen = {}
        for s in content_sections:
            sec_num = s['section_num']
            if sec_num not in seen or s['page'] < seen[sec_num]['page']:
                seen[sec_num] = s

        sections = list(seen.values())
        sections.sort(key=lambda x: (
            int(x['section_num'].split('.')[0]),
            x['section_num']
        ))

        print(f"Extracted {len(sections)} unique sections")
        return sections

    def _clean_title(self, title: str) -> Optional[str]:
        if not title:
            return None

        title = re.sub(r'\s*\(\d+/\d*\s*$', '', title)
        title = re.sub(r'\s*\(\d+/\d+\)\s*', '', title)
        title = title.rstrip('.!?;:')
        title = re.sub(r'-\s*$', '', title)

        if ':' in title:
            parts = title.split(':')
            if len(parts[0].strip()) > 3 and len(parts[0].strip()) < 100:
                title = parts[0].strip()

        if ',' in title and len(title) > 60:
            parts = title.split(',')
            if len(parts[0].strip()) > 3:
                title = parts[0].strip()

        title = ' '.join(title.split())

        if not (title[0].isupper() or title[0].isdigit()):
            return None

        if len(title) < 3 or len(title) > 100:
            return None

        prose_patterns = [
            r'^и\s+\w', r'^для\s+\w', r'^при\s+\w', r'^в\s+\w', r'^на\s+\w',
            r'^что\s+\w', r'^как\s+\w', r'^а\s+\w', r'^но\s+\w', r'^или\s+\w',
            r'^то\s+\w', r'^если\s+\w', r'^так\s+\w', r'^это\s+\w', r'^уже\s+\w',
            r'^все[мхго]?\s', r'^такой\s', r'^который\s', r'^может\s', r'^нужно\s',
            r'^надо\s', r'^можно\s', r'^следует\s', r'^показ', r'^проще\s',
            r'^всего\s', r'^опираясь\s', r'^основываясь\s',
        ]
        for pattern in prose_patterns:
            if re.search(pattern, title, re.IGNORECASE):
                return None

        return title[:100]


def build_keywords(pdf_path: str, output_path: str):
    """
    Build complete index with keywords and template-based questions.

    Keyword sources (priority order):
    1. Key terms tables (авторские ключевые термины)
    2. Subject index (предметный указатель)
    """
    print("=" * 70)
    print("KEYWORD AND QUESTION EXTRACTION")
    print("=" * 70)

    # Step 1: Extract sections
    print("\n[1/4] Extracting sections...")
    section_extractor = SectionExtractor(pdf_path)
    sections = section_extractor.extract_sections()

    # Step 2: Key terms tables
    print("\n[2/4] Parsing key terms tables...")
    table_parser = KeyTermsTableParser(pdf_path)
    key_terms = table_parser.extract_all_key_terms()

    # Step 3: Subject index
    print("\n[3/4] Parsing subject index...")
    subject_parser = SubjectIndexParser(pdf_path)
    subject_index = subject_parser.extract_subject_index()

    # Step 4: Merge keywords
    print("\n[4/4] Merging keywords...")
    sections = KeywordMerger.merge_keywords(
        key_terms=key_terms,
        subject_index=subject_index,
        sections=sections,
    )

    # Generate questions with reference answers
    print("\nGenerating questions with reference answers...")
    question_gen = QuestionTemplateGenerator()

    doc = fitz.open(pdf_path)
    total_questions = 0

    for idx, section in enumerate(sections):
        page_num = section['page'] - 1  # Convert to 0-based
        page_texts = []
        if 0 <= page_num < len(doc):
            # Capture up to 5 pages to cover the full section content
            for p in range(page_num, min(page_num + 5, len(doc))):
                text = doc[p].get_text("text")
                if text and len(text) > 50:
                    # Strip page header artifacts
                    text = re.sub(r'\s*\(\d+/\d+\)\s*', ' ', text)
                    text = re.sub(r'^\d+\s*/\s*\d+\s*$', '', text, flags=re.MULTILINE)
                    text = ' '.join(text.split())
                    page_texts.append({
                        'page': p + 1,  # 1-based
                        'text': text,
                    })

        # Combined text for RAG and questions
        section_text = '\n\n'.join(p['text'] for p in page_texts)[:5000]

        # Store for RAG retrieval
        section["page_text"] = section_text
        section["page_texts"] = page_texts  # Per-page breakdown for search

        questions = question_gen.generate_questions(section, section_text=section_text, num_questions=3)
        section["quiz_questions"] = questions
        total_questions += len(questions)

        if (idx + 1) % 100 == 0:
            print(f"  Generated questions for {idx + 1}/{len(sections)} sections")

    doc.close()
    print(f"  ✅ Generated {total_questions} questions for {len(sections)} sections")

    # Save
    print(f"\nSaving to {output_path}...")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(sections, f, ensure_ascii=False, indent=2)

    # Stats
    with_key_terms = sum(1 for s in sections if s.get('keywords_by_source', {}).get('key_terms', 0) > 0)
    with_subject = sum(1 for s in sections if s.get('keywords_by_source', {}).get('subject_index', 0) > 0)
    no_keywords = sum(1 for s in sections if not s.get('keywords', []))

    print("\n" + "=" * 70)
    print("✅ KEYWORD AND QUESTION EXTRACTION COMPLETE!")
    print(f"   Sections: {len(sections)}")
    print(f"   Keywords sources:")
    print(f"     - Key terms tables: {with_key_terms}/{len(sections)} sections")
    print(f"     - Subject index: {with_subject}/{len(sections)} sections")
    print(f"     - No keywords: {no_keywords}/{len(sections)} sections")
    print(f"   Quiz questions: {total_questions}")
    print(f"   File: {output_path}")
    print("=" * 70)

    return sections


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build keywords and questions from PDF")
    parser.add_argument("--pdf", default="books/DM2024.pdf")
    parser.add_argument("--output", default="data/sections_index.json")

    args = parser.parse_args()

    if not os.path.exists(args.pdf):
        print(f"❌ PDF not found: {args.pdf}")
        sys.exit(1)

    build_keywords(args.pdf, args.output)
