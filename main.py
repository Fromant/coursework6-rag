import random
import os
import hashlib
import time
import uuid
import json
import asyncio
import threading
from pathlib import Path
from typing import Optional, Dict, Any
from fastapi import FastAPI, Request, HTTPException, BackgroundTasks
from fastapi.responses import HTMLResponse, JSONResponse, FileResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app.search.simple_search import create_search_engine, load_index
from app.models.answer_validator import initialize_validator
from app.chat.rag_engine import RAGChatEngine


app = FastAPI(title="Дискретная математика - RAG")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
STATIC_DIR = BASE_DIR / "static"

search_engine = None
sections_index = []
answer_validator = None
rag_chat_engine = None
total_pages = 0

# Simple in-memory chat cache: key -> (response, timestamp)
CHAT_CACHE_MAX_ENTRIES = 256
CHAT_CACHE_TTL_SECONDS = 3600
_chat_cache = {}

# Streaming chat state
_active_streams: Dict[str, dict] = {}
_stream_lock = threading.Lock()


class SearchRequest(BaseModel):
    query: str
    top_k: int = 3


class ValidateRequest(BaseModel):
    question_id: str
    answer: str
    question_text: Optional[str] = None  # The question that was asked


class SimulatorRequest(BaseModel):
    chapter: Optional[str] = None


@app.on_event("startup")
async def startup_event():
    global search_engine, sections_index, answer_validator, rag_chat_engine, total_pages

    print("Initializing RAG system...")

    index_path = BASE_DIR / "data" / "sections_index.json"

    if not index_path.exists():
        raise RuntimeError(
            f"Index file not found at {index_path}. "
            "Run: docker compose --profile build up rag-builder"
        )

    sections_index = load_index(str(index_path))
    print(f"Loaded {len(sections_index)} sections")

    # Get total pages from page images
    pages_dir = BASE_DIR / "data" / "pages"
    if pages_dir.exists():
        png_files = list(pages_dir.glob("*.png"))
        total_pages = len(png_files)
        print(f"Found {total_pages} page images")
    else:
        print("Warning: No page images found")

    search_engine = create_search_engine(sections_index)
    print("Search engine ready!")

    # Initialize answer validator with semantic similarity (optional)
    print("Loading answer validator model...")
    embedding_model_path = os.environ.get("EMBEDDING_MODEL_PATH", "/models/paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf")
    answer_validator = initialize_validator(embedding_model_path)
    if answer_validator:
        print("Answer validator ready!")
    else:
        print("Answer validator unavailable - will use fallback keyword matching")

    # Initialize RAG chat engine (optional - only if model is available)
    model_path = os.environ.get("LLM_MODEL_PATH", "/models/gemma-4-E2B-it-Q4_0.gguf")
    if os.path.exists(model_path):
        try:
            rag_chat_engine = RAGChatEngine(
                model_path=model_path,
                search_engine=search_engine,
                sections_index=sections_index,
                n_ctx=8192,
                n_threads=int(os.environ.get("LLM_THREADS", "16")),
            )
            rag_chat_engine.load_model()
            print(f"RAG chat engine ready! (model: {os.path.basename(model_path)})")
        except Exception as e:
            print(f"Warning: RAG chat engine failed to load: {e}")
            rag_chat_engine = None
    else:
        print(f"Warning: LLM model not found at {model_path}. Chat will use fallback mode.")
        rag_chat_engine = None


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/simulator", response_class=HTMLResponse)
async def simulator_page(request: Request):
    return templates.TemplateResponse("simulator.html", {"request": request})


@app.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    return templates.TemplateResponse("chat.html", {"request": request})


@app.get("/section/{section_num}")
async def goto_section(section_num: str):
    """
    Navigate to a section by number (e.g., '3', '3.4', '3.4.5').
    Returns redirect to search page centered on the section's page.
    """
    if not sections_index:
        raise HTTPException(status_code=503, detail="Not initialized")

    section_num = section_num.strip()

    # Try exact match first
    exact = next((s for s in sections_index if s['section_num'] == section_num), None)
    if exact:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url=f"/?page={exact['page']}", status_code=303)

    # Try prefix match (e.g., '3.4' matches '3.4.1')
    prefix = section_num + "."
    matches = [s for s in sections_index if s['section_num'].startswith(prefix)]
    if matches:
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url=f"/?page={matches[0]['page']}", status_code=303)

    # No match found
    available = [s['section_num'] for s in sections_index[:20]]
    raise HTTPException(
        status_code=404,
        detail=f"Section '{section_num}' not found. Available: {', '.join(available)}..."
    )


@app.get("/data/pages/{filename}")
async def get_page_image(filename: str):
    img_path = BASE_DIR / "data" / "pages" / filename
    if not img_path.exists():
        raise HTTPException(status_code=404, detail="Image not found")

    return FileResponse(img_path, media_type="image/png")


@app.get("/static/css/{filename}")
async def get_css(filename: str):
    print(f"[GET] /static/css/{filename}")
    static_path = STATIC_DIR / "css" / filename
    print(f"  path={static_path} exists={static_path.exists()}")
    if not static_path.exists():
        raise HTTPException(status_code=404, detail=f"CSS not found: {filename}")
    return FileResponse(static_path, media_type="text/css")

@app.get("/static/js/{filename}")
async def get_js(filename: str):
    print(f"[GET] /static/js/{filename}")
    static_path = STATIC_DIR / "js" / filename
    print(f"  path={static_path} exists={static_path.exists()}")
    if not static_path.exists():
        raise HTTPException(status_code=404, detail=f"JS not found: {filename}")
    return FileResponse(static_path, media_type="application/javascript")


def get_page_range(center_page: int, offset: int = 0) -> list:
    base_start = center_page + offset * 5
    pages = []
    for i in range(5):
        page = base_start + i
        if 1 <= page <= total_pages:
            pages.append(page)
    return pages


@app.post("/api/search")
async def search(request: SearchRequest):
    if not search_engine:
        raise HTTPException(status_code=503, detail="Search engine not initialized")

    results = search_engine.search(request.query, top_k=request.top_k)

    response_results = []
    for r in results:
        pages = get_page_range(r.page, offset=0)

        # Get full section data from index
        section_data = next((s for s in sections_index if s['section_num'] == r.section_num), {})

        response_results.append({
            "section": r.section_num,
            "title": r.title,
            "main_page": r.page,
            "pages": pages,
            "thumbnails": [f"/data/pages/page_{p:04d}.png" for p in pages],
            "keywords": r.keywords,
            "keyword_sources": section_data.get('keywords_by_source', {}),
        })

    return JSONResponse({"results": response_results})


@app.get("/api/pages/{page_num}")
async def get_pages(page_num: int, offset: int = 0):
    pages = get_page_range(page_num, offset=offset)
    return JSONResponse({
        "pages": pages,
        "thumbnails": [f"/data/pages/page_{p:04d}.png" for p in pages]
    })


@app.get("/api/chapters")
async def get_chapters():
    chapters = {}
    for s in sections_index:
        ch = s['section_num'].split('.')[0]
        if ch.isdigit():
            if ch not in chapters:
                chapters[ch] = s['title']
    
    return JSONResponse({
        "chapters": [{"id": k, "title": v} for k, v in sorted(chapters.items(), key=lambda x: int(x[0]))]
    })


@app.post("/api/simulator/next")
async def next_question(req: SimulatorRequest):
    if not sections_index:
        raise HTTPException(status_code=503, detail="Not initialized")

    available = sections_index
    if req.chapter:
        available = [s for s in sections_index if s['section_num'].startswith(req.chapter + '.')]

    if not available:
        return JSONResponse({"error": "No questions available"}, status_code=404)

    section = random.choice(available)
    quiz_questions = section.get('quiz_questions', [])

    # Use pre-generated question from index
    if quiz_questions:
        question_data = random.choice(quiz_questions)
        question_text = question_data.get('question', f"Что вы знаете о \"{section['title']}\"?")
        question_type = question_data.get('type', 'definition')
        question_difficulty = question_data.get('difficulty', 'medium')
    else:
        # Fallback if no questions in index
        title = section['title']
        question_text = f"Что вы знаете о \"{title}\"?"
        question_type = 'definition'
        question_difficulty = 'medium'

    page = section['page']
    context_pages = []
    for offset in [-1, 0]:
        p = page + offset
        if 1 <= p <= total_pages:
            context_pages.append(p)

    return JSONResponse({
        "question_id": section['section_num'],
        "text": question_text,
        "question_type": question_type,
        "difficulty": question_difficulty,
        "chapter": section['section_num'].split('.')[0],
        "section": section['section_num'],
        "section_title": section['title'],
        "keywords": section.get('keywords', []),
        "context_pages": context_pages,
        "context_thumbnails": [f"/data/pages/page_{p:04d}.png" for p in context_pages]
    })


@app.post("/api/simulator/validate")
async def validate_answer(req: ValidateRequest):
    question_id = req.question_id
    section = next((s for s in sections_index if s['section_num'] == question_id), None)

    if not section:
        return JSONResponse({
            "valid": True,
            "correct": False,
            "feedback": "Раздел не найден",
            "reference_answer": ""
        })

    page = section['page']
    answer_pages = get_page_range(page)

    section_title = section['title']
    section_keywords = section.get('keywords', [])

    # Find the question and get reference answer
    question_text = req.question_text or ""
    reference_answer = ""

    if section.get('quiz_questions'):
        for q in section['quiz_questions']:
            if q.get('question') == question_text:
                reference_answer = q.get('answer', '')
                break

    # Fallback if no reference answer
    if not reference_answer:
        reference_answer = f"{section_title}. Ключевые понятия: {', '.join(section_keywords[:5])}"

    # Validate answer
    is_correct = False
    similarity_score = 0.0
    confidence = "unknown"
    matched_keywords = []

    if answer_validator:
        try:
            is_correct, similarity_score, details = answer_validator.validate_answer(
                student_answer=req.answer,
                question=question_text or section_title,
                reference_answer=reference_answer,
                section_title=section_title,
                keywords=section_keywords
            )
            confidence = details.get('confidence', 'unknown')
            matched_keywords = details.get('matched_keywords', [])
        except Exception as e:
            print(f"Validation error: {e}")
            confidence = "error"
    else:
        # Fallback to keyword matching if validator not loaded
        answer_lower = req.answer.lower()
        matched_keywords = [kw for kw in section_keywords if kw.lower() in answer_lower]
        title_words = [w for w in section_title.lower().split() if len(w) > 3]
        matched_keywords.extend([w for w in title_words if w in answer_lower and w not in matched_keywords])

        total_terms = len(section_keywords) + len(title_words)
        match_count = len(matched_keywords)
        is_correct = total_terms > 0 and match_count / total_terms >= 0.3
        similarity_score = match_count / max(total_terms, 1)
        confidence = "fallback"

    # Generate feedback
    if confidence == "high":
        feedback = "Отличный ответ! Вы хорошо усвоили материал."
    elif confidence == "medium":
        feedback = "Хороший ответ! Но можно ответить полнее."
    elif confidence == "low":
        feedback = "Ответ частично верный, но стоит повторить материал."
    else:
        feedback = "Попробуйте еще раз изучить материал."

    return JSONResponse({
        "valid": True,
        "correct": is_correct,
        "feedback": feedback,
        "reference_answer": reference_answer,
        "section_title": section_title,
        "similarity_score": similarity_score,
        "confidence": confidence,
        "matched_keywords": matched_keywords,
        "answer_pages": answer_pages,
        "answer_thumbnails": [f"/data/pages/page_{p:04d}.png" for p in answer_pages]
    })


# ==================== RAG Chat API (Streaming) ====================


def _make_cache_key(message: str, top_k: int) -> str:
    """Create a deterministic cache key from message and top_k."""
    raw = f"{message.strip().lower()}|{top_k}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _cache_cleanup():
    """Remove expired entries from the cache."""
    now = time.time()
    expired = [k for k, (_, ts) in _chat_cache.items() if now - ts > CHAT_CACHE_TTL_SECONDS]
    for k in expired:
        del _chat_cache[k]


def _cache_get(key: str) -> Optional[dict]:
    """Get value from cache if not expired."""
    _cache_cleanup()
    if key in _chat_cache:
        value, ts = _chat_cache[key]
        if time.time() - ts <= CHAT_CACHE_TTL_SECONDS:
            return value
        else:
            del _chat_cache[key]
    return None


def _cache_set(key: str, value: dict):
    """Set value in cache, evicting oldest if at capacity."""
    _cache_cleanup()
    if len(_chat_cache) >= CHAT_CACHE_MAX_ENTRIES:
        oldest_key = min(_chat_cache, key=lambda k: _chat_cache[k][1])
        del _chat_cache[oldest_key]
    _chat_cache[key] = (value, time.time())


def _build_fallback_answer(query: str, top_k: int) -> tuple[str, list]:
    """Build fallback answer from search results."""
    if not search_engine:
        return "Поисковая система не инициализирована.", []

    results = search_engine.search(query, top_k=top_k)
    context_sections = []
    for r in results:
        section_data = next(
            (s for s in sections_index if s.get('section_num') == r.section_num),
            {}
        )
        if section_data:
            context_sections.append({
                'section_num': r.section_num,
                'title': r.title,
                'page': r.page,
                'main_page': r.page,
                'keywords': r.keywords[:8],
            })

    if context_sections:
        answer_parts = [f"По вашему вопросу «{query}» найдены следующие разделы:\n"]
        for sec in context_sections[:5]:
            answer_parts.append(
                f"• **{sec['title']}** (§{sec['section_num']}, стр. {sec['page']})"
            )
            if sec.get('keywords'):
                answer_parts.append(f"  Ключевые термины: {', '.join(sec['keywords'][:5])}")
        answer_parts.append("\nРекомендуем обратиться к этим разделам учебника.")
        return "\n".join(answer_parts), context_sections

    return "К сожалению, не удалось найти информацию по вашему вопросу.", []


def _stream_chat_generator(stream_id: str, query: str, top_k: int):
    """Generate streaming response for chat."""
    global rag_chat_engine, _active_streams

    with _stream_lock:
        _active_streams[stream_id] = {'done': False, 'cancelled': False}

    context_sections = []
    model_name = 'unknown'
    input_token_count = 0
    output_token_count = 0
    generation_time = 0

    try:
        if not rag_chat_engine:
            answer, context_sections = _build_fallback_answer(query, top_k)
            for chunk in [answer]:
                with _stream_lock:
                    if _active_streams.get(stream_id, {}).get('cancelled'):
                        return
                yield f"data: {chunk}\n\n"

            metadata = {
                'context_sections': context_sections,
                'generation_time': 0,
                'model': 'fallback',
                'input_tokens': 0,
                'output_tokens': 0,
            }
            yield f"data: [DONE]{json.dumps(metadata)}\n\n"
            return

        start_time = time.time()
        retrieve_start = time.time()

        if rag_chat_engine and rag_chat_engine.sections_index:
            results = rag_chat_engine.retrieve_context(query, top_k=top_k)
            context_sections = [
                {
                    'section_num': s['section_num'],
                    'title': s['title'],
                    'page': s['page'],
                    'keywords': s.get('keywords', [])[:8],
                }
                for s in results
            ]
            # Estimate input tokens (rough: ~4 chars per token for Russian)
            input_token_count = sum(len(s.get('page_text', '') or '') for s in results) // 4

        retrieve_time = time.time() - retrieve_start

        # Send context sections early so user sees sources immediately
        meta_early = {
            'context_sections': context_sections,
            'model': os.path.basename(rag_chat_engine.model_path) if rag_chat_engine else 'unknown',
        }
        yield f"data: [META]{json.dumps(meta_early)}\n\n"

        try:
            for token in rag_chat_engine.generate_answer_stream(
                query=query,
                top_k=top_k,
            ):
                with _stream_lock:
                    if _active_streams.get(stream_id, {}).get('cancelled'):
                        return
                output_token_count += 1
                yield f"data: {token}\n\n"

        except Exception as e:
            print(f"LLM streaming error: {e}")
            answer, context_sections = _build_fallback_answer(query, top_k)
            for chunk in [answer]:
                yield f"data: {chunk}\n\n"
            metadata = {
                'context_sections': context_sections,
                'generation_time': round(time.time() - start_time, 2),
                'model': 'fallback',
                'error': str(e),
                'input_tokens': input_token_count,
                'output_tokens': 0,
            }
            yield f"data: [DONE]{json.dumps(metadata)}\n\n"
            return

        generation_time = time.time() - start_time
        model_name = os.path.basename(rag_chat_engine.model_path) if rag_chat_engine else 'unknown'

        metadata = {
            'context_sections': context_sections,
            'generation_time': round(generation_time, 2),
            'retrieve_time': round(retrieve_time, 2),
            'model': model_name,
            'input_tokens': input_token_count,
            'output_tokens': output_token_count,
        }
        yield f"data: [DONE]{json.dumps(metadata)}\n\n"

    finally:
        with _stream_lock:
            if stream_id in _active_streams:
                _active_streams[stream_id]['done'] = True


class ChatRequest(BaseModel):
    message: str
    top_k: int = 3


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest):
    """
    Streaming RAG chat endpoint.

    Uses SSE (Server-Sent Events) to stream tokens as they're generated.
    Clients can stop the stream by calling DELETE /api/chat/stream/{stream_id}.
    """
    global rag_chat_engine

    if not request.message.strip():
        raise HTTPException(status_code=400, detail="Empty message")

    cache_key = _make_cache_key(request.message, request.top_k)
    cached = _cache_get(cache_key)
    if cached is not None:
        return JSONResponse(cached)

    stream_id = str(uuid.uuid4())[:8]

    return StreamingResponse(
        _stream_chat_generator(stream_id, request.message, request.top_k),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Stream-ID": stream_id,
        }
    )


@app.delete("/api/chat/stream/{stream_id}")
async def stop_stream(stream_id: str):
    """Stop a streaming chat request."""
    with _stream_lock:
        if stream_id in _active_streams:
            _active_streams[stream_id]['cancelled'] = True
            return JSONResponse({"status": "cancelled"})
    return JSONResponse({"status": "not_found"})


@app.post("/api/chat")
async def chat(request: ChatRequest):
    """
    Non-streaming RAG chat endpoint (for backwards compatibility).
    Returns full response after generation completes.
    """
    global rag_chat_engine

    if not request.message.strip():
        raise HTTPException(status_code=400, detail="Empty message")

    cache_key = _make_cache_key(request.message, request.top_k)
    cached = _cache_get(cache_key)
    if cached is not None:
        return JSONResponse(cached)

    if not rag_chat_engine:
        answer, context_sections = _build_fallback_answer(request.message, request.top_k)
        response_data = {
            'answer': answer,
            'context_sections': context_sections,
            'generation_time': 0,
            'model': 'fallback',
        }
        _cache_set(cache_key, response_data)
        return JSONResponse(response_data)

    try:
        result = rag_chat_engine.generate_answer(
            query=request.message,
            top_k=request.top_k,
        )
        _cache_set(cache_key, result)
        return JSONResponse(result)
    except Exception as e:
        print(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=f"Chat error: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
