# ZERO v0.20

Модульная раскладка существующего ZERO без изменения API и схемы данных.

## Структура
- `app.py` — Flask-сервер, API, авторизация, работа с БД и миграции.
- `templates/index.html` — HTML интерфейса.
- `static/css/main.css` — стили интерфейса.
- `static/js/app.js` — клиентская логика.
- `requirements.txt` — Python-зависимости.
- `Procfile` — команда запуска Gunicorn для хостинга.

## Запуск локально
```bash
pip install -r requirements.txt
python app.py
```

Для Layero используй Flask, корень репозитория и порт из `$PORT`; команда запуска: `gunicorn app:app --bind 0.0.0.0:$PORT`.

**Важно:** сохрани действующие переменные окружения (`DATABASE_URL`, `ZERO_DB_PATH`, `ZERO_UPLOAD_DIR` и почтовые настройки). Не удаляй постоянное хранилище базы данных и загрузок.
