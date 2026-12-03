# Агент поиска курсов LMS МАИ

Локальный агент ищет курсы в PostgreSQL и отвечает со ссылками через Ollama. Для запуска нужны зависимости из `requirements.txt`, заполненная база, настройки подключения в `.env` и модель Ollama `qwen3:8b`.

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
