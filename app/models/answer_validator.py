"""
Answer validator using semantic similarity and keyword matching.

Validates student answers against reference answers using:
1. Semantic similarity (GGUF embedding model via llama-cpp-python)
2. Keyword overlap
3. Question relevance
"""

import os
from typing import List, Tuple, Dict, Optional
import re

from llama_cpp import Llama


class AnswerValidator:
    """Validates student answers using semantic similarity + keyword matching."""

    MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf"

    def __init__(self, model_path: Optional[str] = None, device: Optional[str] = None):
        self.model = None
        self.model_name = self.MODEL_NAME
        self.model_path = model_path

    def load_model(self):
        """Load the GGUF embedding model."""
        if self.model is not None:
            return

        if not os.path.exists(self.model_path):
            raise FileNotFoundError(f"Embedding model not found at {self.model_path}")

        print(f"Loading embedding model: {os.path.basename(self.model_path)}...")
        self.model = Llama(
            model_path=self.model_path,
            n_ctx=512,
            embedding=True,
            n_gpu_layers=0,
            verbose=False,
            use_mlock=True,
        )
        print("Embedding model loaded successfully!")

    def validate_answer(
        self,
        student_answer: str,
        question: str,
        reference_answer: str,
        section_title: str,
        keywords: List[str] = None,
    ) -> Tuple[bool, float, Dict]:
        """
        Validate a student's answer.

        Returns:
            Tuple of (is_correct, similarity_score, details_dict)
        """
        if self.model is None:
            self.load_model()

        # Strategy 1: Semantic similarity (student vs reference)
        semantic_score = self._semantic_similarity(student_answer, reference_answer)

        # Strategy 2: Keyword matching
        keyword_score = self._keyword_overlap(student_answer, keywords or [])

        # Strategy 3: Question relevance
        relevance_score = self._question_relevance(student_answer, question)

        # Combined score (weighted)
        combined_score = semantic_score * 0.5 + keyword_score * 0.3 + relevance_score * 0.2

        # Determine correctness
        is_correct = combined_score >= 0.35

        # If answer is too short, require higher score
        answer_length = len(student_answer.strip())
        if answer_length < 10:
            is_correct = combined_score >= 0.5

        # Find matched keywords for feedback
        matched_keywords = self._get_matched_keywords(student_answer, keywords or [])

        details = {
            "combined_score": round(combined_score, 4),
            "semantic_score": round(semantic_score, 4),
            "keyword_score": round(keyword_score, 4),
            "relevance_score": round(relevance_score, 4),
            "confidence": self._get_confidence_level(combined_score),
            "matched_keywords": matched_keywords,
            "answer_length": answer_length,
        }

        return is_correct, combined_score, details

    def _get_embedding(self, text: str) -> List[float]:
        """Get embedding vector for a text using the GGUF model."""
        result = self.model.create_embedding(input=text)
        # llama-cpp-python returns {"data": [{"embedding": [...], "index": 0}]}
        if "data" in result:
            return result["data"][0]["embedding"]
        return []

    def _cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """Calculate cosine similarity between two vectors."""
        if not vec1 or not vec2:
            return 0.0

        dot_product = sum(a * b for a, b in zip(vec1, vec2))
        norm1 = sum(a * a for a in vec1) ** 0.5
        norm2 = sum(b * b for b in vec2) ** 0.5

        if norm1 == 0 or norm2 == 0:
            return 0.0

        return dot_product / (norm1 * norm2)

    def _semantic_similarity(self, text1: str, text2: str) -> float:
        """Calculate semantic similarity between two texts."""
        if not text1 or not text2:
            return 0.0

        embedding1 = self._get_embedding(text1)
        embedding2 = self._get_embedding(text2)

        return self._cosine_similarity(embedding1, embedding2)

    def _keyword_overlap(self, student_answer: str, keywords: List[str]) -> float:
        """Calculate keyword overlap score."""
        if not keywords:
            return 0.5  # Neutral if no keywords

        answer_lower = student_answer.lower()
        matched = sum(
            1 for kw in keywords
            if kw.lower() in answer_lower or self._word_stem(kw).lower() in answer_lower
        )

        coverage = matched / len(keywords)
        return min(1.0, coverage * 1.5)

    def _question_relevance(self, student_answer: str, question: str) -> float:
        """Check if student answer is relevant to the question."""
        if not question or not student_answer:
            return 0.0

        question_terms = re.findall(r'[А-Яа-яёЁA-Za-z]{4,}', question)
        answer_lower = student_answer.lower()
        matched_terms = sum(1 for term in question_terms if term.lower() in answer_lower)

        return matched_terms / len(question_terms) if question_terms else 0.5

    def _word_stem(self, word: str) -> str:
        """Simple word stemming for Russian."""
        endings = ['ия', 'ие', 'ый', 'ой', 'ая', 'ое', 'ые',
                   'ого', 'ему', 'ыми', 'ими', 'ться', 'ется']

        word_lower = word.lower()
        for ending in endings:
            if word_lower.endswith(ending) and len(word_lower) > len(ending) + 2:
                return word_lower[:-len(ending)]

        return word_lower

    def _get_matched_keywords(self, student_answer: str, keywords: List[str]) -> List[str]:
        """Get list of keywords found in student answer."""
        answer_lower = student_answer.lower()
        return [
            kw for kw in keywords
            if kw.lower() in answer_lower or self._word_stem(kw).lower() in answer_lower
        ]

    def _get_confidence_level(self, score: float) -> str:
        """Get confidence level based on combined score."""
        if score >= 0.6:
            return "high"
        elif score >= 0.45:
            return "medium"
        elif score >= 0.35:
            return "low"
        else:
            return "very_low"


def initialize_validator(model_path: Optional[str] = None):
    """Initialize the validator (call during app startup)."""
    validator = AnswerValidator(model_path=model_path)
    try:
        validator.load_model()
    except FileNotFoundError as e:
        print(f"Warning: {e}. Answer validation will use fallback mode.")
        return None
    except Exception as e:
        print(f"Warning: Failed to load embedding model: {e}. Answer validation will use fallback mode.")
        return None
    return validator
