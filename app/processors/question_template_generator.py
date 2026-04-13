"""
Template-based question generator for quiz sections.

Generates focused questions with high-quality reference answers
from section titles and keywords. Avoids duplication and ensures
answerability for reliable validation.

Each section gets exactly 3 questions:
1. Definition (What is X?)
2. Understanding (Explain/describe X)
3. Relationship (How is X related to Y?)
"""

import random
from typing import Dict, Any, List


class QuestionTemplateGenerator:
    """Generates quiz questions using templates based on section type."""

    # Section type detection keywords
    THEOREM_KEYWORDS = ['теорема', 'лемма', 'утверждение', 'критерий', 'признак']
    ALGORITHM_KEYWORDS = ['алгоритм', 'метод', 'способ', 'процедура', 'правило']

    def generate_questions(
        self,
        section: Dict[str, Any],
        section_text: str = "",
        num_questions: int = 3,
    ) -> List[Dict[str, Any]]:
        """
        Generate exactly 3 questions per section.

        1. Definition: "Что такое X?"
        2. Understanding: "Объясните X" or "В чём суть X?"
        3. Relationship: "Как связаны X и Y?" (uses keywords)
        """
        title = section.get('title', '')
        keywords = section.get('keywords', [])[:8]
        section_type = self._detect_section_type(title, keywords)

        questions = []

        # Q1: Definition
        questions.append(self._make_definition_question(
            title, keywords, section_text, section_type
        ))

        # Q2: Understanding
        questions.append(self._make_understanding_question(
            title, keywords, section_text, section_type
        ))

        # Q3: Relationship (using keywords) or type-specific
        if keywords:
            questions.append(self._make_relationship_question(
                title, keywords, section_text
            ))
        else:
            questions.append(self._make_understanding_question(
                title, keywords, section_text, section_type
            ))

        # Ensure exactly num_questions
        return questions[:num_questions]

    def _detect_section_type(self, title: str, keywords: List[str]) -> str:
        """Detect section type from title and keywords."""
        title_lower = title.lower()
        all_text = f"{title_lower} {' '.join(keywords).lower()}"

        if any(kw in all_text for kw in self.THEOREM_KEYWORDS):
            return 'theorem'
        if any(kw in all_text for kw in self.ALGORITHM_KEYWORDS):
            return 'algorithm'
        return 'general'

    def _extract_definition_sentence(self, title: str, section_text: str) -> str:
        """Extract the first meaningful sentence defining the concept."""
        if not section_text:
            return f"{title} — ключевое понятие данного раздела."

        sentences = section_text.replace('. ', '.|||').split('|||')
        title_words = set(title.lower().split())

        for sentence in sentences:
            sentence = sentence.strip()
            if len(sentence) < 30:
                continue
            # Prefer sentences containing the title words
            sent_words = set(sentence.lower().split())
            overlap = len(title_words & sent_words)
            if overlap >= 2 and len(sentence) <= 300:
                return sentence

        # Fallback: first substantial sentence
        for sentence in sentences:
            sentence = sentence.strip()
            if 50 <= len(sentence) <= 300:
                return sentence

        return f"{title} — ключевое понятие данного раздела."

    def _make_definition_question(
        self, title: str, keywords: List[str], section_text: str, section_type: str
    ) -> Dict[str, Any]:
        """Q1: Definition question with high-quality reference answer."""
        question = f"Что такое \"{title}\"?"

        def_sentence = self._extract_definition_sentence(title, section_text)

        # Build reference answer
        answer_parts = [def_sentence]

        # Add keywords context
        if keywords:
            answer_parts.append(
                f"Связанные понятия: {', '.join(keywords[:6])}."
            )

        answer = ' '.join(answer_parts)

        return {
            "question": question,
            "answer": answer,
            "type": "definition",
            "difficulty": "easy",
        }

    def _make_understanding_question(
        self, title: str, keywords: List[str], section_text: str, section_type: str
    ) -> Dict[str, Any]:
        """Q2: Understanding question."""
        question = f"Объясните, что такое \"{title}\"."

        # Build reference answer from section content
        answer_parts = []

        if section_text:
            # Extract 2-3 key sentences
            sentences = section_text.replace('. ', '.|||').split('|||')
            title_words = set(title.lower().split())
            relevant = []

            for s in sentences:
                s = s.strip()
                if len(s) < 40 or len(s) > 300:
                    continue
                sent_words = set(s.lower().split())
                if len(title_words & sent_words) >= 1:
                    relevant.append(s)

            answer_parts = relevant[:3]

        if not answer_parts:
            answer_parts = [
                f"Раздел \"{title}\" описывает ключевые понятия:",
                ', '.join(keywords[:8]) if keywords else title
            ]

        if keywords and len(answer_parts) < 3:
            answer_parts.append(
                f"Ключевые термины: {', '.join(keywords[:6])}."
            )

        answer = '. '.join(answer_parts)
        if not answer.endswith('.'):
            answer += '.'

        return {
            "question": question,
            "answer": answer,
            "type": "understanding",
            "difficulty": "medium",
        }

    def _make_relationship_question(
        self, title: str, keywords: List[str], section_text: str
    ) -> Dict[str, Any]:
        """Q3: Relationship question linking section topic to a keyword."""
        # Pick a meaningful keyword (not the title words)
        title_words = set(w.lower() for w in title.split())
        meaningful_kw = [
            kw for kw in keywords
            if not any(tw in kw.lower() for tw in title_words)
        ]

        if not meaningful_kw:
            meaningful_kw = keywords[:1]

        keyword = meaningful_kw[0] if meaningful_kw else "связанное понятие"

        question = f"Как связаны \"{title}\" и \"{keyword}\"?"

        # Build reference answer by finding context in section text
        answer_parts = []

        if section_text:
            # Find sentences mentioning both title and keyword
            sentences = section_text.replace('. ', '.|||').split('|||')
            for s in sentences:
                s = s.strip()
                if len(s) < 40:
                    continue
                s_lower = s.lower()
                if keyword.lower() in s_lower and len(answer_parts) < 3:
                    answer_parts.append(s)

        if not answer_parts:
            # Fallback: both are from the same section, so they're related
            all_kw = ', '.join(keywords[:8]) if keywords else 'другие понятия'
            answer_parts = [
                f"\"{title}\" и \"{keyword}\" относятся к одному разделу учебника.",
                f"Связанные понятия в этом разделе: {all_kw}."
            ]

        if len(answer_parts) < 2 and keywords:
            answer_parts.append(
                f"Другие понятия раздела: {', '.join(keywords[:6])}."
            )

        answer = '. '.join(answer_parts)
        if not answer.endswith('.'):
            answer += '.'

        return {
            "question": question,
            "answer": answer,
            "type": "relationship",
            "difficulty": "hard",
        }
