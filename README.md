# RAG-система для учебника по дискретной математике

Локальная система поиска, RAG-чат и тренажёр для учебника по дискретной математике (DM2024.pdf). **Работает полностью офлайн** — не требует внешних API.

## Возможности

- **Поиск по учебнику** — BM25 полнотекстовый поиск по содержимому секций. Результаты ведут на точную страницу, где найдены ключевые слова.
- **RAG-чат** — задавайте вопросы на естественном языке, получайте ответы с цитатами из учебника и ссылками на страницы. Ответы кэшируются для повторных запросов.
- **Тренажёр/Quiz** — режим проверки знаний с тремя типами вопросов на секцию. Семантическая валидация ответов через GGUF embedding-модель.
- **Умные ключевые слова** — извлечение из таблиц ключевых терминов учебника и предметного указателя.
- **Просмотр страниц** — PNG-изображения страниц учебника с навигацией.

## Требования

- Docker и Docker Compose
- Python 3.11+ (только для генерации индекса)
- CPU-only
- ~2.5GB RAM (без LLM) / ~5GB RAM (с LLM)
- ~500MB disk space

## Быстрый старт

### 1. Подготовка данных (один раз)

```bash
# Положить учебник в books/DM2024.pdf

# Создать venv и установить зависимости
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Запустить генерацию индекса
python build_keywords.py --pdf books/DM2024.pdf --output data/sections_index.json
```

Генерация занимает 2-5 минут. Данные сохранятся в `data/`.

### 2. Скачать модели

Создайте директорию `models/` и поместите в неё GGUF-модели:

**LLM для чата** (одна из):
- [`gemma-4-E2B-it-Q4_0.gguf`](https://huggingface.co/bartowski/gemma-4-E2B-it-GGUF) (~2GB, рекомендуется)
- [`gemma-4-E4B-it-Q4_K_M.gguf`](https://huggingface.co/bartowski/gemma-4-E4B-it-GGUF) (~4GB)

**Embedding для валидации ответов** (обязательно):
- [`paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf`](https://huggingface.co/bartowski/paraphrase-multilingual-MiniLM-L12-118M-v2-GGUF) (~45MB)

```bash
mkdir -p models/
# Скачайте модели в папку models/ (например, через huggingface-cli или git lfs)
huggingface-cli download bartowski/gemma-4-E2B-it-GGUF gemma-4-E2B-it-Q4_0.gguf --local-dir models/ --local-dir-use-symlinks false
huggingface-cli download bartowski/paraphrase-multilingual-MiniLM-L12-118M-v2-GGUF paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf --local-dir models/ --local-dir-use-symlinks false
```

Или скачайте вручную и положите файлы в `models/`.

### 3. Настроить модели

Скопируйте `.env.example` в `.env` и укажите имена файлов моделей:

```bash
cp .env.example .env
```

```ini
# .env
LLM_MODEL_PATH=/models/gemma-4-E2B-it-Q4_0.gguf
LLM_THREADS=4
EMBEDDING_MODEL_PATH=/models/paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf
```

Все пути указаны относительно контейнера (`/models/` = папка `models/` в проекте).

### 4. Запустить приложение

```bash
docker compose up --build -d
```

### 5. Открыть в браузере

`http://localhost:8000`

## Без моделей

Без LLM чат работает в fallback-режиме — показывает найденные разделы учебника.

Без embedding-модели тренажёр не запустится — валидация ответов требует GGUF embedding.

## Кэширование чата

Повторные запросы к чату возвращают результат мгновенно (TTL 1 час, до 256 записей). Кэш сбрасывается при перезапуске сервера.

## Доступ к данным

- `data/pages/` — PNG изображения страниц учебника
- `data/sections_index.json` — индекс секций с вопросами и текстом страниц

## Структура проекта

```
coursework6-uxui/
  main.py                    # FastAPI приложение
  docker-compose.yml         # Docker Compose конфигурация
  Dockerfile                 # Docker конфигурация
  .env.example               # Пример конфигурации моделей
  build_keywords.py          # Скрипт генерации индекса
  app/
    search/
      simple_search.py   # BM25 поиск с ранжированием по страницам
    chat/
      rag_engine.py      # RAG чат с LLM (llama-cpp-python)
    processors/
      pdf_keyword_extractor.py       # Извлечение ключевых слов (предметный указатель)
      key_terms_table_parser.py      # Парсинг таблиц ключевых терминов
      question_template_generator.py # Генерация вопросов для тренажёра
      text_cleaner.py                # Очистка текста от артефактов PDF
    models/
      answer_validator.py  # Семантическая проверка ответов (GGUF embeddings)
  templates/
    index.html             # UI поиска
    chat.html              # UI RAG-чата (KaTeX + markdown)
    simulator.html         # UI тренажёра
  data/
    pages/                 # PNG страницы
    sections_index.json   # Индекс секций
  models/                  # GGUF модели (LLM + embedding)
    gemma-4-E2B-it-Q4_0.gguf
    paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf
  books/
    DM2024.pdf            # Исходный учебник
```

## Архитектура

### Поиск

BM25 на объединённом корпусе: `{заголовок} {ключевые слова} {текст страниц}`.
- Полное совпадение фразы в заголовке — ×2 бонус
- Частичное совпадение слов заголовка — пропорциональный бонус
- Подсекции ранжируются выше родительских разделов (специфичность)
- Результат указывает на конкретную страницу внутри секции, где встречаются термины запроса

### Ключевые слова

Два источника с приоритетом:
1. **Таблицы ключевых терминов** — авторские термины из начала разделов учебника
2. **Предметный указатель** — парсинг последних 50 страниц PDF с привязкой к секциям

Красный текст и частотный анализ **удалены** — они производили слишком много шума.

### RAG-чат

1. BM25 находит релевантные разделы по запросу
2. Текст разделов передаётся в локальную LLM (GGUF, llama-cpp-python)
3. LLM генерирует ответ с использованием контекста учебника
4. Ответ рендерится с KaTeX (формулы) и markdown (списки, заголовки)
5. Ответ кэшируется — повторный запрос возвращается мгновенно

### Валидация ответов

Используется GGUF embedding-модель (llama-cpp-python) для вычисления семантической близости между ответом студента и эталонным ответом.

### Генерация вопросов

Каждая секция получает 3 вопроса разных типов:
- **Концепция** — «Что такое X?» (определение)
- **Свойства** — «Какие свойства/шаги/утверждения у X?»
- **Контекст** — «Где применяется/Как связано X с другими понятиями?»

Все вопросы уникальны в пределах секции и между секциями.

## API

### Поиск

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{"query":"графы", "top_k": 3}'
```

### RAG-чат

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Что такое бинарное отношение?", "top_k": 5}'
```

### Тренажёр

```bash
curl -X POST http://localhost:8000/api/simulator/next \
  -H "Content-Type: application/json" \
  -d '{"chapter": "7"}'

curl -X POST http://localhost:8000/api/simulator/validate \
  -H "Content-Type: application/json" \
  -d '{"question_id": "7.1.6", "answer": "мой ответ"}'
```

## Размеры

- Исходный PDF: ~30MB
- PNG изображения: ~167MB (1738 страниц)
- Индекс секций: ~200KB
- LLM модель: ~2-4GB (GGUF)
- Embedding модель: ~45MB (GGUF)
- Docker образ: ~500MB (без PyTorch)

## Ограничения

- LLM работает на CPU, ответ занимает 10-30 секунд
- Качество чата зависит от релевантности найденных разделов
- Всё работает офлайн, без внешних API
