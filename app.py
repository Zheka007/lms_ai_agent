"""Веб-чат для поиска курсов LMS МАИ."""

import logging
import os

import psycopg
import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)


def get_answer(question: str, mode: str, demo: bool, on_progress=None) -> str:
    if demo:
        return (
            f"**Тестовый ответ · {mode}**\n\n"
            "**Введение в программирование**\n\n"
            "[Открыть курс в LMS](https://example.com/course/1)\n\n"
            "Демонстрационный курс."
        )

    from agent.chat import run_agent

    if mode == "GraphRAG":
        from agent.graph_search import graph_search

        return run_agent(question, topic_search=graph_search, on_progress=on_progress)

    return run_agent(question, on_progress=on_progress)


st.set_page_config(page_title="LMS Assistant МАИ", layout="centered")
st.title("LMS Assistant МАИ")
st.caption("Интеллектуальный поиск учебных курсов МАИ")

with st.sidebar:
    if st.button("Новый чат"):
        st.session_state.messages = []
    mode = st.radio("Режим поиска", ["RAG", "GraphRAG"], horizontal=True)
    st.caption("RAG — поиск курсов по названию и смыслу запроса.")
    st.caption("GraphRAG — поиск с учётом связей по темам, институтам и преподавателям.")
    demo = st.toggle("Демонстрационный режим", value=not bool(os.getenv("PG_DB")))

if demo:
    st.info("Демонстрационный режим. В чате отображаются тестовые ответы.")

if "messages" not in st.session_state:
    st.session_state.messages = []


def render_message(role: str, content: str, error: bool = False) -> None:
    avatar = "👤" if role == "user" else "🤖"
    with st.chat_message(role, avatar=avatar):
        if error:
            st.error(content)
        elif role == "user":
            st.text(content)
        else:
            st.markdown(content)


for message in st.session_state.messages:
    render_message(*message)

question = st.chat_input("Спросите о курсах МАИ")
if question and question.strip():
    question = question.strip()
    st.session_state.messages.append(("user", question))
    render_message("user", question)

    error = True
    with st.status("Загружаю модули агента…", expanded=False) as status:
        try:
            answer = get_answer(question, mode, demo, on_progress=lambda text: status.update(label=text))
            error = False
        except psycopg.OperationalError:
            answer = (
                "Не удалось подключиться к PostgreSQL. Проверьте доступность базы "
                "и параметры PG_* в .env или включите демонстрационный режим."
            )
        except requests.exceptions.Timeout:
            answer = "Ollama не ответила вовремя. Повторите запрос или включите демонстрационный режим."
        except requests.exceptions.ConnectionError:
            answer = "Не удалось подключиться к Ollama. Проверьте запуск сервера и OLLAMA_URL в .env."
        except requests.exceptions.HTTPError as exc:
            if exc.response is not None and exc.response.status_code == 404:
                answer = "Ollama вернула ошибку 404. Проверьте адрес сервера и наличие модели AGENT_MODEL."
            elif exc.response is not None and exc.response.status_code == 500:
                answer = (
                    "Ollama вернула ошибку 500 при обработке запроса. Проверьте server.log Ollama. "
                    "Если журнал сообщает об ошибке CUDA, задайте OLLAMA_NUM_GPU=0 в .env "
                    "для запуска на CPU и перезапустите интерфейс."
                )
            else:
                answer = "Ollama вернула ошибку. Проверьте журнал сервера и повторите запрос."
        except Exception:
            logger.exception("Ошибка при обработке запроса в режиме %s", mode)
            answer = (
                "Не удалось выполнить поиск. Проверьте настройки и журнал приложения "
                "или включите демонстрационный режим."
            )
        status.update(label="Ошибка" if error else "Ответ готов", state="error" if error else "complete")

    st.session_state.messages.append(("assistant", answer, error))
    render_message("assistant", answer, error)
