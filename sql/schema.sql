-- Схема базы lms (PostgreSQL 17 + pgvector).
-- Применить: docker exec -i lms-postgres psql -U lms -d lms < schema.sql

CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY,                  -- тот же id, что в Moodle
    parent_id   INTEGER REFERENCES categories (id),   -- NULL у верхнего уровня (в Moodle там 0)
    name        TEXT    NOT NULL,                     -- «5 курс»
    full_name   TEXT    NOT NULL,                     -- «Институт №1 … / Кафедра 109Б … / 5 курс»
    description TEXT,
    depth       INTEGER NOT NULL,                     -- 1 = верхний уровень
    path        TEXT    NOT NULL,                     -- '/191/200/420'
    sortorder   INTEGER,
    coursecount INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS categories_parent_id_idx ON categories (parent_id);

CREATE TABLE IF NOT EXISTS teachers (
    id       INTEGER PRIMARY KEY,                     -- id пользователя Moodle из contacts
    fullname TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS courses (
    id                 INTEGER PRIMARY KEY,                              -- тот же id, что в Moodle
    category_id        INTEGER NOT NULL REFERENCES categories (id),
    institute_id       INTEGER NOT NULL REFERENCES categories (id),      -- корень пути: институт, филиал, ДПО…
    fullname           TEXT    NOT NULL,
    shortname          TEXT    NOT NULL,
    summary_html       TEXT,                                             -- как пришло из API
    summary_text       TEXT,                                             -- после clean_html, для поиска
    has_description    BOOLEAN NOT NULL,                                 -- текст длиннее 50 символов
    url                TEXT    NOT NULL,
    enrollment_methods TEXT[]  NOT NULL,                                 -- {manual,itk,self,guest}
    is_guest           BOOLEAN GENERATED ALWAYS AS ('guest' = ANY (enrollment_methods)) STORED,
    is_self            BOOLEAN GENERATED ALWAYS AS ('self'  = ANY (enrollment_methods)) STORED,
    level              TEXT,                                             -- Бакалавриат / Магистратура / … из пути категории
    is_archive         BOOLEAN NOT NULL,                                 -- в пути категории есть «Архив»
    credits            INTEGER,                                          -- «(N з.е.)» из описания
    lang               TEXT    NOT NULL,                                 -- 'ru' / 'en', грубая оценка по буквам
    image_modified     TIMESTAMPTZ,                                      -- время картинки курса, косвенный возраст
    raw                JSONB   NOT NULL,                                 -- ответ API целиком
    loaded_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS courses_category_id_idx  ON courses (category_id);
CREATE INDEX IF NOT EXISTS courses_institute_id_idx ON courses (institute_id);

-- связь многие-ко-многим: ребро графа «курс — преподаватель»
CREATE TABLE IF NOT EXISTS course_teachers (
    course_id  INTEGER NOT NULL REFERENCES courses (id)  ON DELETE CASCADE,
    teacher_id INTEGER NOT NULL REFERENCES teachers (id) ON DELETE CASCADE,
    PRIMARY KEY (course_id, teacher_id)
);

-- индекс по course_id даёт сам PRIMARY KEY (он первый), по teacher_id — нужен отдельный
CREATE INDEX IF NOT EXISTS course_teachers_teacher_id_idx ON course_teachers (teacher_id);

-- эмбеддинги отдельно от курсов: можно хранить и сравнивать несколько моделей.
-- Размерность не указана (зависит от модели); HNSW-индекс создадим, когда выберем модель:
-- CREATE INDEX ON course_embeddings USING hnsw ((embedding::vector(768)) vector_cosine_ops)
--     WHERE model = '...';
CREATE TABLE IF NOT EXISTS course_embeddings (
    course_id  INTEGER NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
    model      TEXT    NOT NULL,                      -- имя модели эмбеддингов
    text       TEXT    NOT NULL,                      -- что именно векторизовали
    embedding  vector  NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (course_id, model)
);

-- Дополнительные описания: исходный summary_text не перезаписываем.
CREATE TABLE IF NOT EXISTS course_descriptions (
    course_id   INTEGER PRIMARY KEY REFERENCES courses (id) ON DELETE CASCADE,
    description TEXT NOT NULL,
    source      TEXT NOT NULL,                 -- например, 'generated'
    model       TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ===== Этап 2: GraphRAG (таблицы пока пустые, заполним на шаге с темами) =====

CREATE TABLE IF NOT EXISTS topics (
    id   SERIAL PRIMARY KEY,                          -- свой id: в Moodle тем нет
    name TEXT   NOT NULL UNIQUE                       -- «машинное обучение»
);

-- ребро «курс — тема»; source = откуда тема: 'llm', 'title', 'category'…
CREATE TABLE IF NOT EXISTS course_topics (
    course_id INTEGER NOT NULL REFERENCES courses (id) ON DELETE CASCADE,
    topic_id  INTEGER NOT NULL REFERENCES topics (id)  ON DELETE CASCADE,
    source    TEXT    NOT NULL,
    PRIMARY KEY (course_id, topic_id)
);

CREATE INDEX IF NOT EXISTS course_topics_topic_id_idx ON course_topics (topic_id);

-- ребро «тема — тема»: relation = 'subtopic_of', 'related_to'…
CREATE TABLE IF NOT EXISTS topic_relations (
    topic_id   INTEGER NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
    related_id INTEGER NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
    relation   TEXT    NOT NULL,
    PRIMARY KEY (topic_id, related_id, relation),
    CHECK (topic_id <> related_id)
);
