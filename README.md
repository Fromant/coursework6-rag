# RAG-система для учебника по дискретной математике

Локальная система поиска, RAG-чат и тренажёр для учебника по дискретной математике (DM2024.pdf). **Работает полностью офлайн** - не требует внешних API.

**Важно:** Учебник и сгенерированные PNG-файлы **не** хранятся в репозитории. При первом запуске нужно положить PDF в `books/DM2024.pdf` и запустить скрипт генерации данных.

## Возможности

- **Поиск по учебнику** - BM25 полнотекстовый поиск по секциям с ключевыми словами
- **RAG-чат** - задавайте вопросы на естественном языке, получайте ответы с цитатами из учебника
- **Тренажёр/Quiz** - режим проверки знаний с разнообразными вопросами
- **Умные ключевые слова** - извлечение из таблиц ключевых терминов + предметного указателя + красного текста
- **Просмотр страниц** - PNG-изображения страниц учебника с навигацией

## Требования

- Docker и Docker Compose
- Python 3.11+ (только для генерации индекса)
- CPU-only
- ~2.5GB RAM (без LLM) / ~5GB RAM (с LLM)
- ~500MB disk space
- **Не требует API ключей** - всё работает офлайн!

## Быстрый старт

### 1. Подготовка данных (один раз)

```bash
# Положить учебник в books/DM2024.pdf

# Создать venv и установить зависимости для генерации
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Запустить генерацию индекса с ключевыми словами и вопросами
python build_keywords.py --pdf books/DM2024.pdf --output data/sections_index.json
```

Генерация занимает 2-5 минут (зависит от размера PDF). Данные сохранятся в `data/`.

### 2. Запустить приложение

```bash
docker compose up --build -d
```

### 3. Открыть в браузере

`http://localhost:8000`

## RAG-чат

Для использования чата с LLM нужно указать путь к модели GGUF. Поддерживаемые модели:
- `gemma-4-E2B-it-Q4_0.gguf` (~2GB, рекомендуется)
- `gemma-4-E4B-it-Q4_K_M.gguf` (~4GB, лучше качество, медленнее)
- `qwen3.5-5b-instruct-q4_0.gguf` (~3GB)

По умолчанию модель монтируется из `/mnt/d/llama.cpp/models`. Измените `LLM_MODEL_PATH` в `docker-compose.yml` при необходимости.

```yaml
environment:
  - LLM_MODEL_PATH=/models/gemma-4-E2B-it-Q4_0.gguf
  - LLM_THREADS=4
volumes:
  - /path/to/your/models:/models:ro
```

**Без LLM** чат работает в режиме fallback — показывает найденные разделы учебника с ключевыми словами.

## Доступ к сгенерированным данным

Все данные доступны в локальной папке `./data`:

- `data/pages/` - PNG изображения страниц учебника
- `data/sections_index.json` - индекс секций с вопросами для тренажера

## Структура проекта

```
coursework6-uxui/
  main.py                    # FastAPI приложение
  docker-compose.yml         # Docker Compose конфигурация
  Dockerfile                 # Docker конфигурация
  requirements.txt          # Python зависимости
  build_keywords.py         # Скрипт генерации индекса
  app/
    search/
      simple_search.py   # BM25 поиск
    chat/
      rag_engine.py      # RAG чат с LLM
    processors/
      pdf_keyword_extractor.py       # Извлечение ключевых слов
      key_terms_table_parser.py      # Парсинг таблиц ключевых терминов
      question_template_generator.py # Генерация вопросов
    models/
      answer_validator.py  # Семантическая проверка ответов
  templates/
    index.html             # UI поиска
    chat.html              # UI RAG-чата
    simulator.html         # UI тренажёра
  data/
    pages/                 # PNG страницы
    sections_index.json   # Индекс секций
  books/
    DM2024.pdf            # Исходный учебник
```

## Архитектура

### Backend (FastAPI)

**main.py** - основное приложение:
- `POST /api/search` - поиск по учебнику
- `POST /api/chat` - RAG-чат (с LLM или fallback)
- `GET /api/pages/{page_num}` - получить диапазон страниц
- `POST /api/simulator/next` - следующий вопрос
- `POST /api/simulator/validate` - проверить ответ
- `GET /data/pages/{filename}` - отдать PNG страницу

**build_keywords.py** - pipeline генерации индекса:
- `SectionExtractor` - извлечение секций из PDF по паттернам
- `KeyTermsTableParser` - парсинг таблиц ключевых терминов
- `RedTextKeywordExtractor` - определение красного текста (ключевые слова)
- `SubjectIndexParser` - парсинг предметного указателя
- `QuestionTemplateGenerator` - шаблонная генерация вопросов

**app/chat/rag_engine.py** - RAG чат:
- Использует BM25 для поиска релевантных разделов
- Генерирует ответы через локальную LLM (GGUF, llama-cpp-python)
- Поддерживает Gemma и Qwen модели
- Fallback режим без LLM

**app/processors/pdf_keyword_extractor.py** - извлечение ключевых слов:
- **Таблицы ключевых терминов** (высший приоритет) - авторские термины из учебника
- **Предметный указатель** - парсинг последних 50 страниц PDF
- **Красный текст** - определение через PyMuPDF text dict
- **Слияние**: key_terms > subject_index > red (частотный анализ удалён)

**app/search/simple_search.py** - BM25 поиск:
- Использует библиотеку `rank-bm25`
- Индекс из заголовков секций и ключевых слов

**app/models/answer_validator.py** - проверка ответов:
- Модель `paraphrase-multilingual-MiniLM-L12-v2` (поддерживает русский)
- Семантическая схожесть + keyword matching

### Frontend

**templates/index.html** - страница поиска:
- Вертикальный скролл результатов
- Click-to-expand для просмотра страниц

**templates/chat.html** - RAG-чат:
- Интерфейс в стиле ChatGPT
- Предложения вопросов для быстрого старта
- Показ источников (разделы учебника) с кликабельными страницами
- Индикатор генерации и время ответа

**templates/simulator.html** - тренажёр:
- Вопрос без контекста
- Семантическая проверка ответа
- Показ правильных страниц после ответа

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

## Ключевые слова

Система использует три источника с приоритетами:

1. **Таблицы ключевых терминов** (высший приоритет)
   - Авторские термины из начала разделов учебника
   - Парсится формат: "термин; термин; термин"

2. **Предметный указатель** (средний приоритет)
   - Парсится из последних 50 страниц PDF
   - Формат: "Ключевое слово, 123, 145, 150"

3. **Красный текст** (резервный)
   - Определяется через PyMuPDF text dict с цветовой информацией
   - RGB: R >= 0.8, G <= 0.3, B <= 0.3

**Частотный анализ удалён** — он производил слишком много шума и нерелевантных ключевых слов.

## Размеры

- Исходный PDF: ~30MB
- PNG изображения: ~167MB (1738 страниц)
- Индекс секций: ~150KB (~400 записей)
- Модель sentence-transformers: ~120MB (кэшируется)
- LLM модель (опционально): ~2-4GB (GGUF)
- Docker образ: ~1.5GB (включая llama-cpp-python)

## Ограничения

- LLM работает только на CPU, ответ занимает 2-5 секунд
- Модель sentence-transformers требует ~500MB RAM
- Качество чата зависит от релевантности найденных разделов
- **Не требует внешних API** - всё работает офлайн!