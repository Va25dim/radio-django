## 6. DevOps-инженер — `VseGPT: deepseek-chat` (13.3с | 8787 симв. | 9339 ток. | 31 упом. файлов)

# DevOps-ревью проекта radio-django

Ниже — разбор по трём уровням критичности с привязкой к конкретным файлам и строкам. Dockerfile в присланных материалах **отсутствует** — это само по себе первый пункт для разбора (см. «Критично»).

---

## 🔴 Критично

### 1. Dockerfile отсутствует в проекте — сборка невоспроизводима
В присланных файлах есть только `docker-compose.yml`, но нет `Dockerfile`, хотя `docker-compose.yml:3` ссылается на готовый образ:

```yaml
image: radio-django-ready:latest
```

Это значит:
- образ `radio-django-ready:latest` где-то собран вручную и лежит локально/в приватном registry;
- нет `build: .` — при пересборке compose не пересоберёт образ, а возьмёт старый;
- невозможно проверить: какой базовый образ, какой пользователь, есть ли `gunicorn`, установлены ли зависимости (`httpx`, `beautifulsoup4`, `django-jazzmin`, `whitenoise` — они импортируются в `app/club/views.py:4-5` и `app/portal/settings.py:33`).

**Что сделать:** добавить `Dockerfile` и переключить compose на `build:`. Минимальный корректный вариант:

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        curl && rm -rf /var/lib/apt/lists/*

COPY app/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# непривилегированный пользователь
RUN useradd -m -u 1000 appuser
COPY --chown=appuser:appuser app/ /app/
USER appuser

EXPOSE 8000
CMD ["gunicorn", "portal.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2"]
```

### 2. `runserver` в проде — недопустимо
`docker-compose.yml:7`:

```yaml
command: python manage.py runserver 0.0.0.0:8000
```

Проблемы:
- `runserver` — dev-сервер, однопоточный, без graceful restart, без нормальной обработки конкурентных запросов;
- при `DEBUG=False` (`app/portal/settings.py:29`) Django **не отдаёт** статику через `runserver` — а именно на это завязана раздача в `urls.py`;
- нет `--noreload`, значит в контейнере крутится autoreloader, который следит за файлами (лишний CPU, лишние процессы);
- при `restart: unless-stopped` и падении воркера контейнер будет перезапускаться, но без healthcheck (см. п. 5) оркестратор не поймёт, что сервис «жив».

**Что сделать:** `gunicorn` (или `uvicorn` + `gunicorn` для ASGI) + `--workers 2-4 --timeout 30 --access-logfile -`. Плюс `--preload` для экономии памяти.

### 3. Раздача static/media через `django.views.static.serve` в `urls.py` — антипаттерн и дыра
`app/portal/urls.py:15-16`:

```python
re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT}),
```

Проблемы:
- `django.views.static.serve` — **отладочная** вьюха, не предназначена для продакшена (нет кэширования, нет Range-запросов, нет ETag, синхронный Python-хендлер на каждый файл);
- при этом в `MIDDLEWARE` уже подключён `whitenoise.middleware.WhiteNoiseMiddleware` (`app/portal/settings.py:38`) — то есть статика раздаётся **дважды**, и `whitenoise` не используется по назначению (нет `STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"`);
- `serve` не защищён от path traversal в старых версиях Django, а `MEDIA_ROOT` содержит пользовательские загрузки (`gallery/`, `docs/` — см. `app/club/models.py:63, 100`);
- `STATIC_ROOT = BASE_DIR / 'staticfiles'` (`settings.py:130`) — но `collectstatic` в compose-команде не запускается, значит папка может быть пустой → 404 на всю статику.

**Что сделать:**
- убрать оба `re_path` из `urls.py`;
- статику отдать через `WhiteNoise` (включить `CompressedManifestStaticFilesStorage`);
- media отдать через `nginx` (sidecar) или `whitenoise` не умеет media — тогда отдельный `nginx`-контейнер с `alias /app/media/`;
- в `Dockerfile`/entrypoint добавить `python manage.py collectstatic --noinput`.

### 4. `volumes: ./app:/app` полностью перекрывает образ и ломает изоляцию
`docker-compose.yml:8-9`:

```yaml
volumes:
  - ./app:/app
```

Последствия:
- код монтируется с хоста — образ фактически не используется, «пересборка» ничего не меняет;
- **БД и медиа лежат внутри `./app`** (`db.sqlite3` — `settings.py:66`, `media/` — `settings.py:127`), то есть они на хосте, но:
  - нет отдельного volume для БД/медиа — при переносе на другой сервер или при `docker compose down -v` (если кто-то добавит volume) данные потеряются;
  - права файлов на хосте (UID владельца) могут не совпадать с UID пользователя в контейнере → `OperationalError: attempt to write a readonly database` или `PermissionError` на загрузку фото;
  - `db.sqlite3` пишется одновременно из контейнера и может быть случайно перезаписан при `git checkout`/`rsync` с хоста;
- при `docker build` код из образа не проверяется — можно задеплоить битый образ и не заметить.

**Что сделать:** разделить код и данные:

```yaml
volumes:
  - ./app:/app:ro            # код только для чтения (или вообще убрать в проде)
  - radio_db:/data           # БД
  - radio_media:/app/media   # медиа
```

и в `settings.py` вынести `DATABASES['default']['NAME'] = os.getenv('DB_PATH', BASE_DIR / 'db.sqlite3')`, `MEDIA_ROOT = os.getenv('MEDIA_ROOT', BASE_DIR / 'media')`.

### 5. Healthcheck отсутствует
В `docker-compose.yml` нет `healthcheck`. При `restart: unless-stopped` контейнер может быть «running», но приложение — висеть (например, `runserver` завис на импорте `httpx`/`bs4` или на блокирующем запросе к `qrz.ru` — см. `views.py:29, 50`).

**Что сделать:**

```yaml
healthcheck:
  test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8000/"]
  interval: 30s
  timeout: 5s
  retries: 3
  start_period: 20s
```

Плюс эндпоинт `/healthz/` в `urls.py`, который не ходит в БД и не дёргает внешние API (важно: `index()` в `views.py` вызывает `get_solar_data()` и `sync_qrz_news()` — это сетевые вызовы с таймаутами 4–10 с, healthcheck на `/` может ложно падать).

### 6. Права пользователя в контейнере не контролируются
В `docker-compose.yml` нет `user:`, в `Dockerfile` (которого нет) — тоже. Значит контейнер, скорее всего, работает от `root`. Это:
- нарушает принцип наименьших привилегий;
- при монтировании `./app:/app` создаёт файлы `db.sqlite3`, `media/*` с владельцем `root:root` на хосте → потом невозможно редактировать/бэкапить без `sudo`;
- при `USER appuser` (UID 1000) нужно убедиться, что UID на хосте совпадает, иначе снова `PermissionError`.

**Что сделать:** `USER appuser` в Dockerfile + в compose `user: "${UID:-1000}:${GID:-1000}"` + `chown -R appuser:appuser /app /data /app/media` в entrypoint.

### 7. `SECRET_KEY` захардкожен в репозитории
`app/portal/settings.py:26`:

```python
SECRET_KEY = 'django-insecure-!g!9t-jwe*$($0f9ftdauo#w6d&$-ien3ozf^u9pnjlsud7f(d'
```

При `DEBUG=False` и публичном `ALLOWED_HOSTS=['*']` (`settings.py:30, 122`) это означает: любой, у кого есть доступ к репозиторию, может подделать сессионную cookie/CSRF-токен. Плюс `ALLOWED_HOSTS=['*']` открывает Host-header injection.

**Что сделать:** `SECRET_KEY = os.environ['DJANGO_SECRET_KEY']`, `ALLOWED_HOSTS = os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',')`, передавать через `env_file`/`secrets` в compose.

---

## 🟠 Важно

### 8. SQLite + `runserver` + внешние HTTP-вызовы в запросе = блокировки и таймауты
`app/portal/settings.py:64-67` — SQLite. `app/club/views.py:29, 50, 79, 88` — синхронные `httpx.get` с таймаутами 4–10 с прямо в обработчике `index()`. При `runserver` (один поток) любой медленный ответ `qrz.ru` или `swpc.noaa.gov` **блокирует весь сайт**. SQLite при параллельных записях (`FieldSpot.objects.create` в `add_spot`, `views.py:139`) даёт `database is locked`.

**Что сделать:**
- перейти на PostgreSQL (в compose добавить сервис `db`), либо как минимум включить `PRAGMA journal_mode=WAL` и `timeout=20` в `OPTIONS`;
- вынести `sync_qrz_news` и `get_solar_data` в Celery/management-команду по cron, а в `index()` читать из кэша/БД;
- кэш `QRZ_LAST_SYNC` и `SOLAR_CACHE` — это **in-memory** переменные (`views.py:17, 74`), при нескольких воркерах gunicorn они не разделяются → каждый воркер будет ходить в сеть. Нужен Redis/Django cache.

### 9. `db.sqlite3` и `media/` не защищены от пересборки/пересоздания
Сейчас они лежат в `./app` (bind-mount), поэтому при `docker compose down` не теряются. Но:
- при переходе на `build:` + удалении bind-mount (что рекомендуется) они **исчезнут** вместе с контейнером;
- нет бэкапов: `db.sqlite3` пишется без `VACUUM INTO`/`.backup`, при падении контейнера в момент записи можно получить битый файл;
- `media/` содержит `gallery/` и `docs/` (`models.py:63, 100`) — пользовательские загрузки, их нельзя терять.

**Что сделать:**
- named volumes `radio_db` и `radio_media` (см. п. 4);
- cron-бэкап: `sqlite3 /data/db.sqlite3 ".backup '/backups/db-

---
