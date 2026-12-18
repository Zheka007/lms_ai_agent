# Агент поиска курсов LMS МАИ

Локальный агент ищет курсы в PostgreSQL и отвечает со ссылками через Ollama. Для запуска нужны зависимости из `requirements.txt`, заполненная база, настройки подключения в `.env` и модель Ollama `qwen3:8b`.

## Веб-чат на macOS

Из корня проекта с установленным Python 3.13 для Apple Silicon:

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

Если окружение уже создано, достаточно последней команды. Открой [LMS Assistant МАИ](http://127.0.0.1:8501) и выбери RAG или GraphRAG в боковой панели. Если `PG_DB` не задана, чат сразу открывается в демонстрационном режиме с тестовыми ответами.

Для поиска по каталогу после настройки сервисов выключи демонстрационный режим. В `.env` задай `PG_HOST`, `PG_PORT`, `PG_DB`, `PG_USER` и `PG_PASSWORD` для PostgreSQL с pgvector, загруженными курсами и эмбеддингами. Для GraphRAG нужны также тематические связи из `sql/course_topics.sql`. Ollama по умолчанию должна работать на порту 11434 с загруженной моделью `qwen3:8b`. Другой адрес или модель можно задать через `OLLAMA_URL` и `AGENT_MODEL`.

## Запуск из терминала

Веб-интерфейс на Windows запускается из корня проекта:

```powershell
& .\.venv\Scripts\python.exe -m streamlit run app.py
```

Этап обработки запроса отображается в чате. По умолчанию ожидание ответа
на один запрос к Ollama ограничено 120 секундами; другой предел можно задать
через `OLLAMA_TIMEOUT` в `.env`. При сбоях CUDA можно попробовать
`OLLAMA_NUM_GPU=0` для работы LLM на CPU (медленнее). После изменения `.env`
перезапусти интерфейс. Настройка CPU не исправляет несовместимость драйвера
NVIDIA и CUDA: для работы на GPU нужен совместимый драйвер.

Для запуска всего агента на CPU задай в `.env`:

```dotenv
AGENT_MODEL=qwen2.5:3b
OLLAMA_NUM_GPU=0
EMBEDDING_DEVICE=cpu
OLLAMA_TIMEOUT=300
```

Модель должна быть установлена в Ollama (`ollama pull qwen2.5:3b`, если её
ещё нет). `OLLAMA_NUM_GPU=0` отключает GPU для LLM, а `EMBEDDING_DEVICE=cpu`
задаёт устройство модели эмбеддингов для обоих режимов, RAG и GraphRAG.
Лимит ожидания 300 секунд применяется к каждому запросу LLM; на CPU ответ
может занимать больше времени. После изменения настроек перезапусти Streamlit.
Если модель эмбеддингов уже скачана, `EMBEDDING_LOCAL_FILES_ONLY=1` в `.env`
загружает её из кеша без обращений к Hugging Face. При первом скачивании
модели этот параметр нужно убрать или установить в `0`.

Запускай команды из корня проекта в PowerShell:

```powershell
& .\.venv\Scripts\python.exe -m agent.chat
& .\.venv\Scripts\python.exe -m agent.graph_search
```

Первая команда запускает обычный RAG, вторая — GraphRAG. В каждом случае введи вопрос в терминале.

| Папка | Содержимое |
|---|---|
| `agent/` | Агент, гибридный поиск и поиск по связям |
| `scripts/` | Сбор каталога, загрузка данных и подготовка эмбеддингов |
| `sql/` | Схема базы и правила тематической разметки |
| `experiments/` | Проверка поисковой выдачи, диагностика агента и аудит данных |
| `docs/` | Материалы для презентации и архив ранних экспериментов |

Для восстановления каталога создай схему через `sql/schema.sql` и папку `data/raw/`. Затем из корня проекта запусти скрипты из `scripts/` в порядке: `fetch_categories`, `collect_courses`, `load_categories`, `load_teachers`, `load_courses`, `load_course_teachers`, `description_candidates`, `generate_descriptions`, `load_descriptions`, `course_embeddings`, `vector_index`. Для тематических связей выполни `sql/course_topics.sql` после загрузки каталога. Скрипты читают и пишут локальные данные относительно корня проекта.

```powershell
& .\.venv\Scripts\python.exe -m experiments.evaluate_search
& .\.venv\Scripts\python.exe -m experiments.evaluate_search --agent
```

Первая проверка сравнивает поиск точных названий. Вторая прогоняет вопросы через локального агента. Подробности и результаты тематических экспериментов есть в [материалах для презентации](docs/RAG_PRESENTATION.md). Одноразовые пробы Moodle и PostgreSQL собраны в [архиве](docs/early_experiments.md).
