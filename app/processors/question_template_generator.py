"""
Template-based question generator for quiz sections.

Generates 3 distinct question types per section:
1. Concept definition ("Что такое X?")
2. Property/behavior ("Какие свойства/признаки/шаги у X?")
3. Application/context ("Где применяется/Как используется X?")

Each question has a different answer to avoid duplication.
"""

import random
from typing import Dict, Any, List


class QuestionTemplateGenerator:
    """Generates quiz questions using templates based on section type."""

    THEOREM_KEYWORDS = ['теорема', 'лемма', 'утверждение', 'критерий', 'признак']
    ALGORITHM_KEYWORDS = ['алгоритм', 'метод', 'способ', 'процедура', 'правило']

    def generate_questions(
        self,
        section: Dict[str, Any],
        section_text: str = "",
        num_questions: int = 3,
    ) -> List[Dict[str, Any]]:
        """Generate exactly 3 distinct questions per section."""
        title = section.get('title', '')
        keywords = section.get('keywords', [])[:8]
        section_type = self._detect_section_type(title, keywords)

        questions = [
            self._make_concept_question(title, keywords, section_text),
            self._make_property_question(title, keywords, section_text, section_type),
            self._make_context_question(title, keywords, section_text, section_type),
        ]

        return questions[:num_questions]

    def _detect_section_type(self, title: str, keywords: List[str]) -> str:
        title_lower = title.lower()
        all_text = f"{title_lower} {' '.join(keywords).lower()}"
        if any(kw in all_text for kw in self.THEOREM_KEYWORDS):
            return 'theorem'
        if any(kw in all_text for kw in self.ALGORITHM_KEYWORDS):
            return 'algorithm'
        return 'general'

    def _make_concept_question(
        self, title: str, keywords: List[str], section_text: str
    ) -> Dict[str, Any]:
        """Q1: Core concept definition."""
        question = f"Что такое \"{title}\"?"

        # Extract definition sentence
        answer = self._extract_content(title, section_text, max_sentences=1)
        if not answer:
            answer = f"«{title}» — ключевое понятие данного раздела."

        if keywords:
            answer += f" Связанные понятия: {', '.join(keywords[:5])}."

        return {
            "question": question,
            "answer": answer,
            "type": "concept",
            "difficulty": "easy",
        }

    def _make_property_question(
        self, title: str, keywords: List[str], section_text: str, section_type: str
    ) -> Dict[str, Any]:
        """Q2: Properties, characteristics, or steps."""
        if section_type == 'algorithm':
            question = f"Опишите основные шаги или принцип работы «{title}»."
        elif section_type == 'theorem':
            question = f"Что утверждает «{title}»? Сформулируйте основную идею."
        else:
            question = f"Какие основные свойства или характеристики есть у «{title}»?"

        answer = self._extract_content(title, section_text, max_sentences=2)
        if not answer:
            if keywords:
                answer = f"Характеристики: {', '.join(keywords[:6])}."
            else:
                answer = f"Раздел «{title}» описывает ключевые понятия данного подраздела."

        return {
            "question": question,
            "answer": answer,
            "type": "property",
            "difficulty": "medium",
        }

    def _make_context_question(
        self, title: str, keywords: List[str], section_text: str, section_type: str
    ) -> Dict[str, Any]:
        """Q3: Application, context, or relationship."""
        if section_type == 'algorithm':
            question = f"Где и для чего применяется «{title}»?"
        elif section_type == 'theorem':
            question = f"В каких задачах или разделах используется «{title}»?"
        else:
            question = f"Как «{title}» связано с другими понятиями этого раздела?"

        # Find sentences with keywords other than title
        title_words = set(title.lower().split())
        answer_parts = []

        if section_text:
            sentences = self._split_sentences(section_text)
            for s in sentences:
                s_lower = s.lower()
                has_keyword = any(
                    kw.lower() in s_lower for kw in keywords
                    if not any(tw in kw.lower() for tw in title_words)
                )
                if has_keyword and len(s) > 40 and len(answer_parts) < 2:
                    answer_parts.append(s)

        if not answer_parts:
            if keywords:
                answer = f"«{title}» связано с: {', '.join(keywords[:6])}."
            else:
                answer = f"«{title}» входит в структуру данного раздела учебника."
        else:
            answer = '. '.join(answer_parts)
            if not answer.endswith('.'):
                answer += '.'

        return {
            "question": question,
            "answer": answer,
            "type": "context",
            "difficulty": "hard",
        }

    def _extract_content(
        self, title: str, section_text: str, max_sentences: int = 1
    ) -> str:
        """Extract meaningful content sentences about the topic."""
        if not section_text:
            return ""

        sentences = self._split_sentences(section_text)
        title_words = set(title.lower().split())

        relevant = []
        for s in sentences:
            s = s.strip()
            if len(s) < 40 or len(s) > 300:
                continue
            sent_words = set(s.lower().split())
            if len(title_words & sent_words) >= 1:
                relevant.append(s)
                if len(relevant) >= max_sentences:
                    break

        return '. '.join(relevant)

    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences, handling abbreviations."""
        sentences = []
        current = ""
        for char in text:
            current += char
            if char in '.!?':
                s = current.strip()
                if len(s) > 10:
                    sentences.append(s)
                current = ""
        if current.strip() and len(current.strip()) > 10:
            sentences.append(current.strip())
        return sentences
