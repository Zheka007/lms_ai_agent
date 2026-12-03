-- Воспроизводимая начальная разметка по названиям, без LLM.
-- Это ограниченный словарь тем, а не полный анализ содержания.
BEGIN;
WITH rules(name, pattern) AS (VALUES
 ('Самолетостроение', 'самол[её]т|авиастро|летательных аппаратов'),
 ('Авиационные двигатели', 'авиационных двигател|авиадвигател|двигателей летательных'),
 ('Аэродинамика', 'аэродинами'),
 ('Ракетная техника', 'ракет'),
 ('Машинное обучение', 'машинн.{0,5} обуч|machine learning'),
 ('Искусственный интеллект', 'искусственн.{0,5} интеллект|artificial intelligence'),
 ('Термодинамика', 'термодинами|теплопередач'),
 ('Программирование', 'программирован|programming'),
 ('Математика', 'математ|теория вероятност'),
 ('Электротехника', 'электротех'),
 ('Робототехника', 'робот'),
 ('Материаловедение', 'материаловед')),
 inserted AS (
 INSERT INTO topics(name) SELECT name FROM rules
 ON CONFLICT(name) DO UPDATE SET name = EXCLUDED.name RETURNING id, name
 )
 INSERT INTO course_topics(course_id, topic_id, source)
 SELECT c.id, t.id, 'title_rules_v1'
 FROM courses c CROSS JOIN rules r JOIN inserted t ON t.name = r.name
 WHERE lower(c.fullname) ~ r.pattern
 ON CONFLICT(course_id, topic_id) DO NOTHING;
COMMIT;
SELECT source, count(*) FROM course_topics GROUP BY source;
