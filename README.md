# RAG-система для учебника по дискретной математике

Локальная система поиска, RAG-чат и тренажёр для учебника по дискретной математике (DM2024.pdf). **Работает полностью офлайн** — не требует внешних API.

## Возможности

- **Поиск по учебнику** — BM25 полнотекстовый поиск по содержимому секций. Результаты ведут на точную страницу, где найдены ключевые слова.
- **RAG-чат** — задавайте вопросы на естественном языке, получайте ответы с цитатами из учебника и ссылками на страницы. **Токены генерируются в реальном времени** (как в ChatGPT), можно остановить генерацию.
- **Тренажёр/Quiz** — режим проверки знаний с тремя типами вопросов на секцию. Семантическая валидация ответов через GGUF embedding-модель.
- **Умные ключевые слова** — извлечение из таблиц ключевых терминов учебника и предметного указателя.
- **Просмотр страниц** — PNG-изображения страниц учебника с навигацией.
- **Навигация по разделам** — введите номер раздела (например, `3.4.5` или `3.4`) и перейдите к нужной странице.

## Требования

- Docker и Docker Compose
- PDF-учебник (`books/DM2024.pdf`)
- CPU-only
- ~2.5GB RAM (с LLM)
- ~500MB disk space

## Быстрый старт

### 1. Подготовить файлы

Положить учебник:

```bash
mkdir -p books
# Скопировать PDF -> books/DM2024.pdf
```

Скачать GGUF-модели в папку `models/`:

**LLM для чата**:
- [`gemma-4-E2B-it-Q4_0.gguf`](https://huggingface.co/bartowski/gemma-4-E2B-it-GGUF) (~3GB)
- [`gemma-4-E4B-it-Q4_K_M.gguf`](https://huggingface.co/bartowski/gemma-4-E4B-it-GGUF) (~5GB)

**Embedding для валидации ответов**:
- [`paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf`](https://huggingface.co/bartowski/paraphrase-multilingual-MiniLM-L12-118M-v2-GGUF) (~45MB)

```bash
mkdir -p models/
huggingface-cli download bartowski/gemma-4-E2B-it-GGUF gemma-4-E2B-it-Q4_0.gguf --local-dir models/ --local-dir-use-symlinks false
huggingface-cli download bartowski/paraphrase-multilingual-MiniLM-L12-118M-v2-GGUF paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf --local-dir models/ --local-dir-use-symlinks false
```

### 2. Настроить модели

```bash
cp .env.example .env
```

В `.env` указать пути к моделям (по умолчанию уже прописаны):

```ini
LLM_MODEL_PATH=/models/gemma-4-E2B-it-Q4_0.gguf
LLM_THREADS=16
EMBEDDING_MODEL_PATH=/models/paraphrase-multilingual-MiniLM-L12-118M-v2-Q4_K_M.gguf
```

### 3. Собрать и запустить

```bash
docker compose up --build -d
```

При сборке Docker автоматически:
1. Извлекает текст из PDF
2. Строит индекс секций с ключевыми словами
3. Генерирует PNG страниц
4. Упаковывает всё в образ

### 4. Открыть в браузере

`http://localhost:8000`

## Локальная генерация индекса (без Docker)

Если нужно перестроить индекс без Docker:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python scripts/build.py --pdf books/DM2024.pdf
```

Данные будут созданы в папке `data/`.

## Без моделей

Без LLM чат работает в fallback-режиме — показывает найденные разделы учебника.

Без embedding-модели тренажёр не запустится — валидация ответов требует GGUF embedding.

## Навигация по разделам

В поиске можно ввести номер раздела:
- `3` — перейти к первому разделу главы 3
- `3.4` — перейти к первому подразделу 3.4
- `3.4.5` — перейти точно к разделу 3.4.5

Или используйте URL: `/section/3.4.5`

## Структура проекта

```
coursework6-uxui/
├── main.py                 # FastAPI приложение
├── docker-compose.yml       # Docker Compose конфигурация
├── Dockerfile              # Multi-stage: build index → runtime
├── .env.example            # Пример конфигурации моделей
├── app/
│   ├── search/
│   │   └── simple_search.py   # BM25 поиск
│   ├── chat/
│   │   └── rag_engine.py      # RAG чат с LLM (llama-cpp-python)
│   ├── processors/
│   │   ├── pdf_keyword_extractor.py
│   │   ├── key_terms_table_parser.py
│   │   ├── question_template_generator.py
│   │   └── text_cleaner.py
│   └── models/
│       └── answer_validator.py
├── scripts/
│   └── build.py            # Скрипт генерации индекса и страниц
├── templates/
│   ├── index.html          # UI поиска
│   ├── chat.html          # UI RAG-чата (KaTeX + markdown)
│   └── simulator.html      # UI тренажёра
├── models/                 # GGUF модели (LLM + embedding)
├── books/
│   └── DM2024.pdf         # Исходный учебник
└── data/                   # Сгенерированные данные (в Docker)
```

**Примечание:** Папка `data/` генерируется при сборке Docker и не хранится в репозитории.

## Архитектура

### Поиск

BM25 на объединённом корпусе: `{заголовок} {ключевые слова} {текст страниц}`.
- Полное совпадение фразы в заголовке — ×2 бонус
- Частичное совпадение слов заголовка — пропорциональный бонус
- Подсекции ранжируются выше родительских разделов (специфичность)
- Результат указывает на конкретную страницу внутри секции

### Ключевые слова

Два источника с приоритетом:
1. **Таблицы ключевых терминов** — авторские термины из начала разделов учебника
2. **Предметный указатель** — парсинг последних 50 страниц PDF с привязкой к секциям

### RAG-чат

1. BM25 находит релевантные разделы по запросу
2. Текст разделов передаётся в локальную LLM (GGUF, llama-cpp-python)
3. **Токены генерируются в реальном времени** (SSE streaming)
4. LLM генерирует ответ с использованием контекста учебника
5. Ответ рендерится с KaTeX (формулы) и markdown (списки, заголовки)

### Валидация ответов

Используется GGUF embedding-модель (llama-cpp-python) для вычисления семантической близости между ответом студента и эталонным ответом.

### Генерация вопросов

Каждая секция получает 3 вопроса разных типов:
- **Концепция** — «Что такое X?» (определение)
- **Свойства** — «Какие свойства/шаги/утверждения у X?»
- **Контекст** — «Где применяется/Как связано X с другими понятиями?»

## API

### Поиск

```bash
curl -X POST http://localhost:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{"query":"графы", "top_k": 3}'
```

### RAG-чат (streaming)

```bash
curl -X POST http://localhost:8000/api/chat/stream \
  -H "Content-Type: application/json" \
  -H "Accept: text/event-stream" \
  -d '{"message":"Что такое бинарное отношение?", "top_k": 5}'
```

### RAG-чат (обычный)

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Что такое бинарное отношение?", "top_k": 5}'
```

### Навигация к разделу

```bash
# Перенаправляет на /?page={номер_страницы}
curl http://localhost:8000/section/3.4.5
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
- Docker образ: ~500MB (без PyTorch, без моделей)

## Ограничения

- LLM работает на CPU, скорость генерации зависит от модели и железа
- Качество чата зависит от релевантности найденных разделов
- Всё работает офлайн, без внешних API
