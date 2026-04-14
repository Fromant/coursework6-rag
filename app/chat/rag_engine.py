"""
RAG Chat Engine using local LLM (GGUF format via llama-cpp-python).

Retrieves relevant textbook sections using BM25, then generates
answers using a small local LLM (<3GB, CPU-only).

Supports:
- Gemma models (E2B, E4B)
- Qwen models
- Any GGUF model compatible with llama-cpp-python
"""

import time
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional, Generator, AsyncGenerator

from llama_cpp import Llama

from app.search.simple_search import BM25Search


class RAGChatEngine:
    """
    RAG chat engine that combines BM25 retrieval with LLM generation.

    Uses a local GGUF model for generating answers to user questions
    about the textbook content.
    """

    # System prompt for textbook QA
    SYSTEM_PROMPT = """Ты — помощник-преподаватель по дискретной математике.
Отвечай на русском языке. Используй контекст из учебника как основу ответа.
Структурируй ответ: сначала прямой ответ на вопрос, затем пояснение с примерами.
Если контекст неполный — дополни своими знаниями, но укажи, что в учебнике может быть подробнее.

ВАЖНО: все математические формулы, переменные и обозначения ОБЯЗАТЕЛЬНО оформляй в LaTeX:
- Для inline-формул используй $...$: например, $a \equiv b \pmod{m}$, $x \in S$, $\gcd(a, b)$
- Для формул на отдельной строке используй $$...$$: например, $$\sum_{i=1}^{n} a_i$$
- НЕ используй символы $ для чего-либо кроме математических формул
- Используй \pmod{m} для сравнений по модулю, \equiv для эквивалентности, \mid для делимости"""

    def __init__(
        self,
        model_path: str,
        search_engine: Optional[BM25Search] = None,
        sections_index: Optional[List[Dict[str, Any]]] = None,
        n_ctx: int = 4096,
        n_threads: int = 4,
    ):
        self.model_path = model_path
        self.search_engine = search_engine
        self.sections_index = sections_index or []
        self.n_ctx = n_ctx
        self.n_threads = n_threads
        self.model: Optional[Llama] = None

    def load_model(self):
        """Load the GGUF model."""
        if self.model is not None:
            return

        model_file = Path(self.model_path)
        if not model_file.exists():
            raise FileNotFoundError(f"Model not found: {self.model_path}")

        print(f"Loading LLM: {model_file.name}...")
        print(f"  Context: {self.n_ctx}, Threads: {self.n_threads}")

        self.model = Llama(
            model_path=str(model_file),
            n_ctx=self.n_ctx,
            n_threads=self.n_threads,
            n_gpu_layers=0,  # CPU only
            verbose=False,
            use_mlock=True,  # Lock memory to avoid swapping
        )
        print(f"  Model loaded: {model_file.name}")

    def set_search_engine(self, search_engine: BM25Search):
        """Set the search engine for retrieval."""
        self.search_engine = search_engine

    def set_sections_index(self, sections_index: List[Dict[str, Any]]):
        """Set the sections index for retrieval."""
        self.sections_index = sections_index

    def retrieve_context(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Retrieve relevant textbook sections using BM25.

        Returns list of sections with their text content.
        """
        if not self.search_engine:
            return []

        results = self.search_engine.search(query, top_k=top_k)

        context_sections = []
        for r in results:
            # Find full section data
            section_data = next(
                (s for s in self.sections_index if s.get('section_num') == r.section_num),
                {}
            )
            if section_data:
                context_sections.append({
                    'section_num': r.section_num,
                    'title': r.title,
                    'page': r.page,
                    'main_page': r.page,  # The page where query terms were found
                    'keywords': r.keywords,
                    'page_text': section_data.get('page_text', ''),
                    'section_data': section_data,
                })

        return context_sections

    def build_prompt(self, query: str, context_sections: List[Dict[str, Any]]) -> str:
        """
        Build the RAG prompt with system instruction, context, and question.

        Formats the retrieved textbook sections into a prompt for the LLM.
        Keeps page text but truncates to stay within context limits.
        """
        # Build context from retrieved sections
        context_parts = []
        for i, sec in enumerate(context_sections, 1):
            section_header = f"=== Раздел {sec['section_num']}: {sec['title']} (стр. {sec['page']}) ==="

            # Add page text (actual textbook content) - truncate to 800 chars per section
            page_text = sec.get('page_text', '').strip()
            if page_text:
                if len(page_text) > 800:
                    page_text = page_text[:800] + "..."
                section_content = f"{section_header}\n{page_text}"
            else:
                # Fallback to keywords if no text
                kw = ', '.join(sec.get('keywords', [])[:10])
                section_content = f"{section_header}\nКлючевые термины: {kw}"

            context_parts.append(section_content)

        context_block = "\n\n".join(context_parts) if context_parts else "Контекст не найден."

        prompt = f"""Вот контекст из учебника по дискретной математике:

<context>
{context_block}
</context>

Вопрос пользователя: {query}

Ответь на русском языке. Дай прямой и понятный ответ на вопрос, используя контекст из учебника.
Если в контексте есть нужная информация — объясни её подробно.
Если контекст не содержит полного ответа — дай то, что есть, и укажи, что подробнее можно узнать в указанных разделах учебника.
Не говори "в предоставленном контексте нет информации" — просто ответь на вопрос по мере возможности."""

        return prompt

    def generate_answer(
        self,
        query: str,
        top_k: int = 5,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> Dict[str, Any]:
        """
        Generate an answer to the user's question using RAG.

        Args:
            query: User's question
            top_k: Number of sections to retrieve
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature (lower = more deterministic)

        Returns:
            Dict with 'answer', 'context_sections', 'generation_time', 'model'
        """
        if not self.model:
            self.load_model()

        start_time = time.time()

        # Step 1: Retrieve relevant sections
        context_sections = self.retrieve_context(query, top_k=top_k)

        # Step 2: Build prompt
        prompt = self.build_prompt(query, context_sections)

        # Step 3: Generate answer
        try:
            response = self.model.create_chat_completion(
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=max_tokens,
                temperature=temperature,
                stop=["</s>", "<|end|>", "<|eot_id|>"],
            )

            answer = response['choices'][0]['message']['content'].strip()
        except Exception as e:
            print(f"LLM generation error: {e}")
            # Fallback to context-based answer
            answer = self._fallback_answer(query, context_sections)

        generation_time = time.time() - start_time

        return {
            'answer': answer,
            'context_sections': [
                {
                    'section_num': s['section_num'],
                    'title': s['title'],
                    'page': s['page'],
                    'keywords': s.get('keywords', [])[:8],
                }
                for s in context_sections
            ],
            'generation_time': round(generation_time, 2),
            'model': Path(self.model_path).stem,
        }

    def _fallback_answer(self, query: str, context_sections: List[Dict[str, Any]]) -> str:
        """Generate a fallback answer from context if LLM fails."""
        if not context_sections:
            return "К сожалению, не удалось найти информацию по вашему вопросу. Попробуйте переформулировать вопрос."

        parts = ["На основе учебника:\n"]
        for sec in context_sections[:3]:
            parts.append(
                f"• {sec['title']} (§{sec['section_num']}, стр. {sec['page']})"
            )
            if sec.get('keywords'):
                parts.append(f"  Ключевые термины: {', '.join(sec['keywords'][:5])}")

        parts.append("\nРекомендуем обратиться к указанным разделам учебника для получения подробной информации.")
        return "\n".join(parts)

    def generate_answer_stream(
        self,
        query: str,
        top_k: int = 5,
        max_tokens: int = 2048,
        temperature: float = 0.4,
    ) -> Generator[str, None, Dict[str, Any]]:
        """
        Generate an answer with streaming token yield.

        Yields tokens as they are generated, then returns metadata dict.

        Args:
            query: User's question
            top_k: Number of sections to retrieve
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature

        Yields:
            str: Tokens as they are generated

        Returns:
            Dict with 'context_sections', 'generation_time', 'model'
        """
        if not self.model:
            self.load_model()

        start_time = time.time()

        context_sections = self.retrieve_context(query, top_k=top_k)
        prompt = self.build_prompt(query, context_sections)

        try:
            stream = self.model.create_chat_completion(
                messages=[
                    {"role": "system", "content": self.SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=max_tokens,
                temperature=temperature,
                stop=["</s>", "<|end|>", "<|eot_id|>"],
                stream=True,
            )

            full_response = ""
            for chunk in stream:
                token = chunk['choices'][0]['delta'].get('content', '')
                if token:
                    full_response += token
                    yield token

        except Exception as e:
            print(f"LLM streaming error: {e}")
            yield self._fallback_answer(query, context_sections)
            return

        generation_time = time.time() - start_time

        return {
            'context_sections': [
                {
                    'section_num': s['section_num'],
                    'title': s['title'],
                    'page': s['page'],
                    'keywords': s.get('keywords', [])[:8],
                }
                for s in context_sections
            ],
            'generation_time': round(generation_time, 2),
            'model': Path(self.model_path).stem,
        }

    def __del__(self):
        """Clean up model on deletion."""
        if self.model:
            del self.model