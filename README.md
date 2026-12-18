# Metacritic AI

Сервис ежечасного сбора игр с Metacritic с AI-резюме отзывов критиков и игроков, подбором похожих игр (`pgvector`), анализом популярных YouTube-летсплеев и live-мониторингом воркеров.

## Стек
- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2.0 (async/sync), Celery + Beat, Redis
- **База данных**: PostgreSQL 16 + `pgvector` (HNSW косинусный поиск похожих игр)
- **Скрапинг**: `curl_cffi` (внутреннее JSON API `backend.metacritic.com` + автообновление `apiKey` + блок *New Releases* на `/game/`)
- **AI (бесплатные тиры)**: роутер **Gemini → Groq → OpenRouter `:free`** + локальные эмбеддинги `fastembed` (`BAAI/bge-small-en-v1.5`)
- **YouTube (Доп. 1)**: `yt-dlp` + `youtube-transcript-api` → фоллбэк на аудио (до 10 мин) + **Groq Whisper**
- **Frontend**: React 18, TypeScript, Vite, Tailwind CSS + SSE Live-мониторинг (Доп. 2)
- **Деплой**: Docker Compose + Caddy

## Быстрый деплой на VPS (Docker)

1. Клонируйте репозиторий и создайте `.env`:
   ```bash
   cp .env.example .env
   nano .env
   ```
   Заполните `POSTGRES_PASSWORD`, `GEMINI_API_KEY`, `GROQ_API_KEY` (опционально `OPENROUTER_API_KEY`). По умолчанию Caddy слушает только **порт 80** (`http://metacritic.minky24.dynv6.net`, `auto_https off`), порт 443 не занимается.

2. Запустите все сервисы:
   ```bash
   docker compose up -d --build
   ```

3. Откройте веб-интерфейс по адресу `http://metacritic.minky24.dynv6.net/`.
   - Во вкладке **Live Мониторинг** можно нажать **«Запустить сбор сейчас»**, чтобы сразу загрузить первую пачку игр, не дожидаясь начала часа.

## Полезные заметки для VPS в Германии
- Если YouTube на IP датацентра требует подтверждение («Sign in to confirm you're not a bot»), экспортируйте `cookies.txt` (Netscape format), примонтируйте в контейнер `worker` и укажите `YOUTUBE_COOKIES_FILE=/app/cookies.txt` (или задайте `YOUTUBE_PROXY_URL` / `YOUTUBE_API_KEY`).
- Если на какой-то игре YouTube недоступен, игра всё равно полностью сохраняется в БД со всеми оценками, резюме и похожими играми.
