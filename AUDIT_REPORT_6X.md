# Комплексный аудит `radio-django` (6 моделей × 6 ролей)

| Роль | Модель | Время | Объём | Токены | Ссылок на файлы |
|---|---|---:|---:|---:|---:|
| 1. Архитектор Django | `Yandex: deepseek-v4.1-flash` | 49.5с | 10396 | 9856 | 32 |
| 2. Аудитор безопасности | `Yandex: glm-5.4` | 58.5с | 14665 | 9239 | 15 |
| 3. Инженер БД и ORM | `Yandex: qwen3.6-35b-a3b` | 16.1с | 12339 | 9724 | 34 |
| 4. Senior Python-ревьюер | `Yandex: yandexgpt-5.1` | 1.1с | 385 | 348 | 3 |
| 5. Frontend / UI-аудитор | `Yandex: yandexgpt (Pro)` | 11.7с | 1874 | 7539 | 4 |
| 6. DevOps-инженер | `VseGPT: deepseek-chat` | 13.3с | 8787 | 9339 | 31 |

---

## 1. Архитектор Django — `Yandex: deepseek-v4.1-flash` (49.5с | 10396 симв. | 9856 ток. | 32 упом. файлов)

The user wants an architectural analysis of the radio-django project. They provided docker-compose.yml, settings.py, urls.py, models.py, and a truncated views.py. They mention ROADMAP.md but it wasn't provided. I should note that.

Let me analyze thoroughly and give concrete recommendations with file/line references.

Key issues I can identify:

**Критично:**

1. **SECRET_KEY захардкожен в settings.py** (строка ~24) — `django-insecure-!g!9t-jwe*$($0f9ftdauo#w6d&$-ien3ozf^u9pnjlsud7f(d`. Должен быть из env.

2. **DEBUG = False, но ALLOWED_HOSTS = ['*']** — и при этом `runserver` в docker-compose. `runserver` не для продакшена. Нужен gunicorn/uvicorn.

3. **`re_path(r'^static/...', serve, ...)` и `^media/...` в urls.py** — раздача статики через Django в продакшене. При DEBUG=False `django.views.static.serve` работает, но это неэффективно и небезопасно. Должен быть nginx/whitenoise. Причём whitenoise подключен в MIDDLEWARE, но статика всё равно раздаётся через serve — конфликт/дублирование.

4. **`STATIC_ROOT = BASE_DIR / 'staticfiles'`** и `re_path(r'^static/(?P<path>.*)$', serve, {'document_root': settings.STATIC_ROOT})` — но whitenoise тоже раздаёт. Плюс `STATIC_URL` объявлен дважды (строка ~85 и ~110).

5. **`MAILERS`** — это не настройка Django. Правильно `EMAIL_BACKEND`. Django 6.1? Такой версии нет — Django 5.x актуальна. Возможно опечатка или кастомная версия. Стоит проверить.

6. **`MIDDLEWARE` — `club.middleware.PortalMonitorMiddleware` стоит ПЕРВЫМ**, до SecurityMiddleware. Это значит, что запрос обрабатывается кастомным middleware до security-проверок. Должен быть после SecurityMiddleware как минимум.

7. **`SPOT_RATE = {}` — in-memory rate limiting** в views.py. При нескольких воркерах (gunicorn) не работает, при рестарте теряется. Нужен Redis/кэш Django.

8. **`QRZ_LAST_SYNC = 0` — глобальная переменная** для кэша. Та же проблема — не работает с несколькими воркерами. Плюс `sync_qrz_news` вызывается синхронно в `index()` — блокирует запрос на 8-10 секунд при первом обращении. Должно быть через Celery/cron.

9. **`get_qrz_news()` — мёртвый код после `return`** (строки после `return ExternalNews.objects.filter(...)`). Там `QRZ_CACHE` не определён вообще — если бы код выполнился, был бы NameError. Аналогично в `get_solar_data()` — после `return SOLAR_CACHE` идёт мёртвый код с `ET.fromstring`.

10. **`csrf_exempt` импортирован, но `add_spot` — `@require_POST` без CSRF-защиты?** На самом деле `@require_POST` не отключает CSRF. Но `add_spot` принимает POST от анонимных пользователей — если форма без токена, будет 403. Надо проверить шаблон. Также `add_spot` не валидирует формат позывного, частоты.

11. **`docker-compose.yml`** — `runserver` в проде, `restart: unless-stopped`, но нет healthcheck, нет gunicorn. Volume `./app:/app` монтирует код — в проде лучше собирать в образ. `image: radio-django-ready:latest` + `volumes: ./app:/app` — противоречиво: образ не используется, код берётся с хоста.

12. **SQLite в проде** — `DATABASES` с sqlite3. Для портала с голосованиями, спотами, реестром согласий — риск блокировок. Нужен PostgreSQL.

13. **`SECURE_PROXY_SSL_HEADER`** установлен, но нет `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`. При DEBUG=False это критично.

14. **`X_FRAME_OPTIONS = 'SAMEORIGIN'`** — ок, но `django.middleware.clickjacking.XFrameOptionsMiddleware` уже ставит DENY по умолчанию. Переопределение на SAMEORIGIN ослабляет защиту.

15. **`MemberConsent` — персональные данные (ФИО)** хранятся в той же БД, что и публичный контент. `full_name` — чувствительные ПДн по 152-ФЗ. Нужно шифрование или отдельная БД/схема, ограничение доступа. `public_label()` — метод, но нет проверки прав.

16. **`FieldSpot` — нет индексов** на `expires_at`, `created_at`. При росте данных запросы "активные споты" будут медленными.

17. **`Post` — нет индексов** на `is_published`, `publish_at`, `is_pinned`, `is_archived`. `ordering = ['-is_pinned', 'is_archived', '-publish_at', '-id']` — сортировка по 4 полям без индекса.

18. **`ExternalNews.published_date` — CharField** вместо DateField/DateTimeField. Нельзя сортировать/фильтровать по дате.

19. **`RdaStation.callsigns` — TextField с позывными через запятую** — денормализация. Нужна связь M2M с MemberConsent или отдельная модель.

20. **`PageRevision`** — модель есть, но в views.py не видно логики создания ревизий. Возможно, в admin.

21. **`sync_qrz_news` — парсинг HTML QRZ.RU** — нарушение ToS, хрупкость, зависимость от структуры сайта. Плюс `BeautifulSoup` + `httpx` в синхронном view.

22. **`get_solar_data` — два разных источника** (NOAA и hamqsl), код после return мёртвый. Дублирование логики.

23. **`urls.py` — нет namespace**, все view в `club.views`, монолитный views.py (судя по объёму — сотни строк). Нужно разбить на `views/` пакет или отдельные модули.

24. **`urls.py` — `path('spot/add/', ...)` без CSRF-токена в шаблоне?** — надо проверить.

25. **`JAZZMIN_SETTINGS`** — `order_with_respect_to` содержит `"club"` — это app_label, ок.

26. **`LANGUAGE_CODE` объявлен дважды** (строка ~78 и ~105), `ALLOWED_HOSTS` дважды, `STATIC_URL` дважды. Признак "дописывания" settings.py без рефакторинга.

27. **`INSTALLED_APPS += ['club']`** — мутация списка после определения. Работает, но плохой стиль.

28. **Нет `DEFAULT_AUTO_FIELD`** — Django будет warning.

29. **Нет `AUTH_USER_MODEL`** — кастомная модель пользователя не задана. Для портала с ролями (админ, редактор, член клуба) стоит задуматься.

30. **`club.middleware.PortalMonitorMiddleware`** — что он делает? Не видно. Если мониторит — должен быть после auth.

31. **`docker-compose.yml` — сеть `harvest-collector_default` external** — связность с другим проектом. Стоит задокументировать.

32. **`ROADMAP.md` не предоставлен** — не могу проанализировать.

33. **`views.py` — импорты в середине файла** (`from datetime import timedelta`, `from django.shortcuts import redirect`, `from .models import FieldSpot`), `import time` внутри функций. Плохо для читаемости и может привести к циклическим импортам.

34. **`get_client_ip(request)`** — используется, но не импортирован в видимой части. Возможно, определён ниже.

35. **`send_tg`** — синхронный вызов в `add_spot` — блокирует ответ пользователю. Должно быть async/через очередь.

36. **`index()` — `Paginator(posts_qs, 4)`** — 4 поста на страницу, но `posts_qs = Post.objects.all()` без фильтра `is_published=True` и `publish_at <= now`. То есть неопубликованные и отложенные посты видны всем! **Критическая утечка контента.**

37. **`index()` — `stations = list(RdaStation.objects.values(...))`** — грузит ВСЕ станции в память на каждый запрос главной. При росте RDA-базы (тысячи) — проблема. Нужна пагинация или кэш.

38. **`vote_post`** — не видно, но `likes`/`dislikes` как IntegerField — race condition при конкурентных голосах. Нужен F()-expression или отдельная модель Vote с unique_together.

39. **`post_detail`, `page_detail`** — не видно, но `page_detail` по `pk` — SEO-плохо, нужен slug.

40. **`Page` — нет slug**, только `pk` в URL. Плохо для SEO и читаемости.

41. **`Category.slug`** — есть, но `Post` фильтруется по `categories=active_cat` — M2M, ок.

42. **`Post.attachment` — FileField без валидации размера/типа** — риск загрузки вредоносных файлов.

43. **`GalleryPhoto.image` — ImageField без валидации** — риск.

44. **`MEDIA_ROOT` раздаётся через `serve`** — при DEBUG=False работает, но неэффективно. Nginx должен раздавать.

45. **`CSRF_TRUSTED_ORIGINS = ["https://v-cloud60.ru"]`** — только один домен. Если есть www или другие — добавить.

46. **`SECURE_PROXY_SSL_HEADER`** — ок, но нужен `USE_X_FORWARDED_HOST` если за прокси.

47. **`LOGGING` — только console, level WARNING** — нет файлов, нет Sentry. Для продакшена мало.

48. **`JAZZMIN_SETTINGS` — `topmenu_links` с `/map/`** — ок.

49. **`club/templates` в `DIRS`** — но `APP_DIRS: True` и `club` в INSTALLED_APPS — дублирование. Шаблоны найдутся и так.

50. **`docker-compose.yml` — нет `env_file`**, нет переменных окружения — всё в settings.py.

51. **`urls.py` — `re_path` для media/static** — при DEBUG=False и whitenoise — конфликт. Whitenoise раздаёт static, но не media. Media через serve — ок, но лучше nginx.

52. **`club/views.py` — `sync_qrz_news` вызывается из `get_qrz_news` из `index`** — на каждый запрос главной проверяется `time.time() - QRZ_LAST_SYNC < 3600`, но `QRZ_LAST_SYNC` — глобальная переменная процесса. С gunicorn с 4 воркерами — 4 разных кэша, 4 разных запроса к QRZ. Плюс `ExternalNews.objects.exists()` — запрос к БД на каждый запрос главной.

53. **`get_solar_data` — `SOLAR_CACHE` глобальная** — та же проблема.

54. **`SPOT_RATE` — глобальная** — та же проблема + утечка памяти (никогда не чистится).

55. **`add_spot` — `int(request.POST.get('hours', 3) or 3)`** — если передать нечисло, будет ValueError → 500. Нужна валидация через форму.

56. **`add_spot` — `float(request.POST.get('gps_lat', ''))`** — обёрнуто в try, ок.

57. **`add_spot` — `RdaStation.objects.filter(pk=rda_id).first()`** — если `rda_id` не число — ValueError → 500.

58. **`add_spot` — нет валидации `callsign`** по формату радиолюбительского позывного.

59. **`add_spot` — `redirect('/')`** — hardcoded URL, лучше `redirect('index')`.

60. **`index` — `get_object_or_404(Category, slug=cat_slug)`** — ок.

61. **`index` — `paginator.get_page(request.GET.get('page'))`** — ок, но нет `?cat=` в ссылках пагинации (надо в шаблоне).

62. **`views.py` — `from bs4 import BeautifulSoup`** — BeautifulSoup в проде для парсинга — ок, но лучше lxml.

63. **`views.py` — `import base64`** — используется для обфускации URL QRZ (мёртвый код). Подозрительно.

64. **`views.py` — `QRZ_CACHE` не определён** — если бы код после return выполнился, NameError.

65. **`views.py` — `ET` импортирован дважды** (в `sync_qrz_news` локально и глобально).

66. **`views.py` — `datetime` импортирован, но `timezone` тоже** — смешение naive/aware datetime. `datetime.now()` в `sync_qrz_news` — naive, а `timezone.now()` — aware. Потенциальные баги.

67. **`models.py` — `Post.publish_at = models.DateTimeField(default=timezone.now)`** — ок, но `created_at` и `publish_at` дублируются.

68. **`models.py` — `FieldSpot.expires_at`** — нет `db_index=True`.

69. **`models.py` — `MemberConsent.callsign` unique** — ок.

70. **`models.py` — `RdaStation.rda_code`** — нет unique, нет индекса. Дубликаты возможны.

71. **`models.py` —

---

## 2. Аудитор безопасности — `Yandex: glm-5.4` (58.5с | 14665 симв. | 9239 ток. | 15 упом. файлов)

Let me analyze this Django project for security issues. The user wants a thorough security audit covering: DEBUG, SECRET_KEY, ALLOWED_HOSTS, CSRF, access rights in views and admin.py, file uploads, IDOR, XSS. They want the answer in Russian, in Markdown, with sections Критично / Важно / Рекомендации, tied to real files and lines, with ready fixes.

Let me go through the files:

**docker-compose.yml:**
- `command: python manage.py runserver 0.0.0.0:8000` — running Django dev server in production. Critical.
- Port 8088 exposed.
- Volume mount ./app:/app — code mounted, fine for dev but risky.

**settings.py:**
- `SECRET_KEY = 'django-insecure-...'` hardcoded in repo. Critical.
- `DEBUG = False` — good, but the dev server runserver will still show... actually with DEBUG=False runserver won't show tracebacks, but still dev server is not for production.
- `ALLOWED_HOSTS = ['*']` — set twice. Critical/Important. Allows HTTP Host header attacks (cache poisoning, password reset poisoning). Though with Django, ALLOWED_HOSTS='*' doesn't validate host, enabling host header injection attacks.
- `X_FRAME_OPTIONS = 'SAMEORIGIN'` — weaker than DENY but acceptable if needed; recommend DENY unless admin needs iframes.
- No `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY` (default True), `SECURE_HSTS_SECONDS`, `SECURE_CONTENT_TYPE_NOSNIFF` (default True in modern Django), `SECURE_REFERRER_POLICY` (default same-origin in new Django).
- `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")` — set, but is there a proxy? docker-compose exposes port 8088 directly; if no trusted proxy strips X-Forwarded-Proto, clients can spoof it. Actually SECURE_PROXY_SSL_HEADER is only safe if the app is behind a trusted proxy that sets the header. Direct exposure means clients can spoof X-Forwarded-Proto: https — impact is limited (affects request.is_secure()), mainly used for redirects/cookies. Should note.
- `CSRF_TRUSTED_ORIGINS = ["https://v-cloud60.ru"]` — okay if site served over https at that domain, but ALLOWED_HOSTS '*' contradicts.
- Middleware order: `club.middleware.PortalMonitorMiddleware` placed BEFORE SecurityMiddleware — custom middleware first; we don't see its code, flag for review. Also custom middleware runs before security middleware — could bypass.
- `MAILERS` — Django 6.1? Actually Django 6.1 introduced `EMAIL` settings? Hmm, in Django 6.0/6.1 there's a new `MAILERS` setting? Let me think. Django 6.0 added `EMAIL_PROVIDERS`? Actually I'm not sure. The project says "Django 6.1.4" which doesn't exist as of my knowledge (latest is 5.x as of my cutoff). But the prompt says generated with Django 6.1.4 — maybe hypothetical future. I shouldn't dwell; console email backend is fine-ish but password reset emails won't be sent in prod.
- SQLite in production — recommendation.
- No `DATA_UPLOAD_MAX_MEMORY_SIZE` tuning, `FILE_UPLOAD_MAX_MEMORY_SIZE`.
- Static served via django.views.static.serve in urls — with DEBUG=False, serve() requires... actually `django.views.static.serve` works regardless of DEBUG (the common pattern guards it with `if settings.DEBUG`). Serving static via Django is inefficient but not a security hole per se. But `re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT})` — path traversal? `serve` uses `posixpath.normpath` and checks `..`? Let me recall: `django.views.static.serve` does `fullpath = Path(safe_join(document_root, path))` — safe_join prevents traversal. So no traversal, but serving user-uploaded files (media) from same origin: uploaded HTML/SVG files could be served and executed → stored XSS via file upload. That's a real issue: `attachment = FileField(upload_to="docs/")` allows any file type (no validators), so an admin (or attacker if they get admin) can upload .html/.svg → XSS on main origin. Also GalleryPhoto ImageField — Pillow validates it's an image, but SVG isn't supported by ImageField (Pillow can't open SVG → rejected). But decompression bomb concerns; Pillow has limits.

**urls.py:**
- `re_path(r'^media/(?P<path>.*)$', serve, ...)` — serve is fine w/ safe_join, but media should be served by nginx with correct Content-Type and `Content-Disposition: attachment` for docs, plus X-Content-Type-Options.
- `path('vote/<int:pk>/<str:action>/', views.vote_post, name='vote_post')` — vote via GET presumably (we don't see the view code, it's cut off). GET-based state change → CSRF. The views.py file is truncated at `def index` — we see add_spot but not vote_post, post_detail, page_detail, rda_map. We must note that vote_post is likely GET-based (URL pattern with action in path) → CSRF-able vote spam. Also no rate limiting visible.
- `path('spot/add/', views.add_spot, name='add_spot')` — add_spot is @require_POST, CSRF middleware active so POST needs token... but wait — `from django.views.decorators.csrf import csrf_exempt` is imported in views.py! We don't see it applied to add_spot in the shown code, but the import suggests it's used somewhere (maybe on vote_post or elsewhere in truncated code). Flag it.

**views.py issues:**
- `csrf_exempt` imported — dangerous if used.
- `add_spot`: rate limit via in-memory dict SPOT_RATE keyed by IP — bypassable (restart clears, multiple workers), and `get_client_ip` not shown — likely uses X-Forwarded-For directly → spoofable. Also on rate-limit hit it silently redirects.
- `hours = int(request.POST.get('hours', 3) or 3)` — ValueError if non-numeric → 500 error. Minor DoS/error.
- Input validation: callsign uppercased, truncated — okay. But no regex validation → spam content into TG notification: `send_tg` message includes user input with HTML tags `<code>{callsign}</code>` — if send_tg doesn't escape, HTML injection into Telegram message (parse_mode HTML) → attacker can inject formatting/links into the TG notification. Should use django.utils.html.escape.
- `get_qrz_news` has dead code after return (base64-decoded URL — obfuscation, weird but benign; still flag as suspicious dead code).
- `sync_qrz_news` — SSRF? No, fixed URLs. XML parsing with ElementTree of external RSS — XXE? Python's xml.etree is not vulnerable to external entity expansion by default (it doesn't process external entities). Billion laughs: xml.etree in modern Python has some protections? Actually expat has billion-laughs protection since... Python 3.7.1? There's a limit on entity amplification. Low risk. Could mention defusedxml as recommendation.
- Blocking HTTP calls (httpx sync) inside request cycle → DoS via slow upstream; timeouts set, okay-ish. Recommend caching/background task.
- `print()` for error logging — use logging.

**models.py:**
- `Page.content = TextField("... (HTML)")` — HTML content rendered presumably with `|safe` in templates → stored XSS by editors. Admin-only, but combined with weak auth... We don't see templates. Flag: verify templates don't use `|safe` on user input; for Page HTML use bleach/sanitize.
- `Post.content` — same concern.
- `MemberConsent` — PII (ФИО) with 152-ФЗ consent logic; `public_label` respects consent, but ensure templates/views don't leak full_name elsewhere. Also admin access to it should be restricted (staff only). Privacy issue.
- `FieldSpot` — user-generated content shown on map presumably; XSS if rendered with |safe or in JS context without escaping (JSON injection into <script>). `stations = list(RdaStation.objects.values(...))` passed to template — if template embeds via `{{ stations|json_script }}` fine, but if via `{{ stations|safe }}` inside script → XSS via callsigns field (admin-entered). Flag.
- `attachment = FileField(upload_to="docs/", blank=True, null=True)` — no file type/size validation → malicious uploads (HTML, SVG, EXE). If served inline from media → stored XSS. Fix: validate extension/MIME, serve with Content-Disposition attachment, or store outside webroot.
- `GalleryPhoto.image = ImageField` — Pillow decompression bomb: Pillow raises DecompressionBombError (warning) at ~2x MAX_IMAGE_PIXELS; recommend IMAGEFIELD validation and re-encoding thumbnails.

**admin.py** — not provided! The user asked to audit admin.py but it's not in the dump. I should note it's missing and give a secure baseline admin.py: restrict staff requirement, limit model permissions, raw_id_fields, readonly sensitive fields (MemberConsent.full_name), disable delete for some, ensure MemberConsent only for superusers, etc. Also admin URL at /admin/ — recommend changing? Security by obscurity, minor. Ensure admin protected by HTTPS, strong passwords, maybe 2FA (django-otp), rate limiting (django-axes).

**Missing views (truncated):** vote_post, post_detail, page_detail, rda_map, get_client_ip. I'll audit based on signatures and note assumptions. vote_post with `<str:action>` — must validate action in {'like','dislike'} else 404; must be POST; must rate limit per IP/session; IDOR not really relevant for public posts. post_detail: ensure unpublished/archived posts not accessible by ID (IDOR-ish): `get_object_or_404(Post, pk=pk)` would expose unpublished drafts → IDOR (broken access control). Fix: filter `is_published=True, publish_at__lte=now`. Same for Page revisions — PageRevision should not be publicly accessible.

**IDOR specifics:**
- `post/<int:pk>/` — sequential IDs; unpublished posts accessible if view doesn't filter. Fix in queryset.
- `page/<int:pk>/` — same.
- vote — fine.
- Media files: docs/ and gallery/ are publicly accessible without auth once uploaded; unpublished post attachments still accessible via direct URL. Consider protected storage if needed.

**CSRF:**
- CsrfViewMiddleware enabled — good.
- `csrf_exempt` import — verify usage; remove.
- vote via GET (likely) — CSRF + prefetch spam. Convert to POST.
- CSRF_TRUSTED_ORIGINS only https://v-cloud60.ru — if site also served via http or other host, forms break; but with ALLOWED_HOSTS '*' mismatch. Align.
- CSRF_COOKIE_SECURE not set → cookie sent over HTTP; set True with HTTPS.
- Recommend CSRF_COOKIE_HTTPONLY? Debatable; default False needed for JS. Fine.

**Host header:**
- ALLOWED_HOSTS = ['*'] → password reset link poisoning (Django uses request host in password reset emails? Actually password reset uses domain from Site or request — `password_reset` view builds URL from request host). With '*' any Host accepted → poisoned reset links. Fix: list exact domains.

**SECRET_KEY:**
- Hardcoded, committed. Rotate: generate new, load from env: `SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]` or env.py. Note rotating invalidates sessions/password reset tokens.

**DEBUG:**
- False — good. But ensure not overridden by env; also `runserver` in compose. Also check that DEBUG not toggled by env var accidentally.

**Deployment:**
- runserver → gunicorn/uwsgi behind nginx. Provide compose fix: `command: gunicorn portal.wsgi:application --bind 0.0.0.0:8000 --workers 3` and nginx serving /static/ /media/ with `X-Content-Type-Options: nosniff`, media with `Content-Disposition`? For images inline, docs as attachment.
- WhiteNoise present — good; ensure `whitenoise.storage.CompressedManifestStaticFilesStorage` and collectstatic.

**Headers hardening:**
Add settings: SECURE_SSL_REDIRECT, SECURE_HSTS_SECONDS, SESSION_COOKIE_SECURE, CSRF_COOKIE_SECURE, SECURE_CONTENT_TYPE_NOSNIFF (default True), SECURE_REFERRER_POLICY = 'same-origin' (default), X_FRAME_OPTIONS='DENY' if possible (they set SAMEORIGIN — maybe for admin? Jazzmin doesn't need frames; SAMEORIGIN ok but DENY better unless they embed).
- Permissions-Policy via django or middleware.

**PortalMonitorMiddleware** — unknown code placed first; audit needed: middleware before SecurityMiddleware means security responses (redirects) happen later; also if it does logging of PII etc. Recommend placing custom middleware after security and reviewing.

**Logging:** root WARNING console; add django.security.* logging, failed login logs (django-axes), avoid logging sensitive data.

**Rate limiting add_spot:** in-memory per-process; with multiple gunicorn workers inconsistent; use cache (Redis) or DB; also get_client_ip must use REMOTE_ADDR unless behind trusted proxy (use SECURE_PROXY_SSL_HEADER analog: only trust XFF from proxy). Provide code:

```python
def get_client_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')
```
— that's the vulnerable version; fix: only trust when request from proxy IP, or use django-ipware, or take last? Standard: behind nginx, use `request.META['REMOTE_ADDR']` since nginx is the peer... Actually with nginx proxying, REMOTE_ADDR is nginx's IP. Common fix: nginx sets X-Forwarded-For properly overwriting client-supplied; app trusts it only from proxy. Provide guidance.

**TG notification HTML injection:** escape user input:

```python
from django.utils.html import escape
...
f"🎙 Позывной: <code>{escape(callsign)}</code>\n"
```

**hours int parse:**

```python
try:
    hours = int(request.POST.get('hours') or 3)
except ValueError:
    hours = 3
```

**File upload validators:**

```python
from django.core.validators import FileExtensionValidator
attachment = models.FileField(..., validators=[FileExtensionValidator(allowed_extensions=['pdf','doc','docx','xls','xlsx','odt'])])
```
Plus validate content-type and size in form; serve media via nginx with `add_header Content-Disposition attachment` for /media/docs/ and nosniff. Also `FILE_UPLOAD_MAX_MEMORY_SIZE`.

Also rename uploaded files to UUID to avoid weird names: override storage or use callable upload_to.

**XSS in templates:** can't see templates; give rules: never `|safe` on user data; use `|escapejs` before JS; use `json_script` for embedding data (e.g., RDA stations for map):

```html
{{ stations|json_script:"stations-data" }}
<script>const stations = JSON.parse(document.getElementById('stations-data').textContent);</script>
```

For Page.content HTML — sanitize with bleach on save:

```python
import bleach
ALLOWED = {...}
content.clean() → bleach.clean(content, tags=..., attributes=...)
```
Or use django-bleach. Since editors are trusted staff, risk is lower, but defense in depth + admin account takeover escalation.

**vote_post fix:**

```python
@require_POST
def vote_post(request, pk, action):
    if action not in ('like', 'dislike'):
        raise Http404
    post = get_object_or_404(Post, pk=pk, is_published=True)
    # rate limit per session/IP via cache
    ...
    return JsonResponse({'likes': post.likes, 'dislikes': post.dislikes})
```
Use F() expressions to avoid race: `Post.objects.filter(pk=pk).update(likes=F('likes')+1)`.

**post_detail fix (IDOR/draft disclosure

---

## 3. Инженер БД и ORM — `Yandex: qwen3.6-35b-a3b` (16.1с | 12339 симв. | 9724 ток. | 34 упом. файлов)

Here's a thinking process:

1.  **Understand User Role & Request:**
    - **Role:** Expert in Databases and Django ORM.
    - **Task:** Review `models.py`, relationships, indexes, migrations, and queries in `views/admin` (N+1, `select_related`/`prefetch_related`, data integrity).
    - **Output Format:** Detailed and specific in Russian, using Markdown with sections: Критично / Важно / Рекомендации, referencing real files and line numbers.
    - **Input Files Provided:** `docker-compose.yml`, `app/portal/settings.py`, `app/portal/urls.py`, `app/club/models.py`, `app/club/views.py` (truncated at the end, but enough to analyze).

2.  **Analyze `app/club/models.py`:**
    - `Category`: `slug` is `unique=True`. Good. No indexes explicitly defined, but `unique` implies an index.
    - `Page`: `ForeignKey` to `Category` with `on_delete=models.SET_NULL, null=True, blank=True`. `order` field. No indexes. `ordering = ['order', 'id']`.
    - `PageRevision`: `ForeignKey` to `Page` with `on_delete=models.CASCADE, related_name="revisions"`. No indexes.
    - `Post`: `ForeignKey`? No, `ManyToManyField` to `Category`. `publish_at`, `is_published`, `is_pinned`, `is_archived`, `created_at`. `ordering = ['-is_pinned', 'is_archived', '-publish_at', '-id']`. **Critical Issue:** `ordering` uses boolean fields (`is_pinned`, `is_archived`). In SQL, booleans are often 0/1, which can lead to unpredictable ordering if not handled carefully. Also, `publish_at` and `is_published` should probably be indexed for filtering. `ManyToManyField` to `Category` creates an implicit table.
    - `RdaStation`: `rda_code` is unique-ish but not explicitly `unique=True`. Should be. `lat`, `lon` are floats. No spatial index (PostGIS not used, but standard indexes could help).
    - `ExternalNews`: `url` is `unique=True`. Good.
    - `PhotoAlbum`: `order` field.
    - `GalleryPhoto`: `ForeignKey` to `PhotoAlbum` with `on_delete=models.CASCADE, null=True, blank=True, related_name="photos"`. **Issue:** `null=True, blank=True` on a FK usually means it can be orphaned, but `on_delete=CASCADE` contradicts this slightly (though Django allows it, it's logically weird). Better to remove `null=True, blank=True` or use `SET_NULL` if orphaning is intended.
    - `MemberConsent`: `callsign` is `unique=True`. Good.
    - `FieldSpot`: `ForeignKey` to `RdaStation` with `on_delete=models.CASCADE, null=True, blank=True`. `expires_at` is a `DateTimeField`. **Critical:** No index on `expires_at` or `created_at`. Queries filtering by `expires_at > now` will do full table scans. Also, `rda` is nullable but `on_delete=CASCADE` is fine.

    *Indexes & Migrations:*
    - No explicit `Meta.indexes` or `Meta.constraints`.
    - Missing indexes on frequently filtered/sorted fields: `Post.publish_at`, `Post.is_published`, `Post.categories` (M2M auto-indexes), `FieldSpot.expires_at`, `FieldSpot.created_at`, `RdaStation.rda_code`.
    - `PageRevision` should have an index on `page_id` (auto-created by FK, but `related_name` is set, so it's fine).
    - `GalleryPhoto` FK to `PhotoAlbum` auto-indexes.

3.  **Analyze `app/club/views.py`:**
    - `sync_qrz_news()`: Uses `ExternalNews.objects.exists()` and `get_or_create`. Fine for low frequency.
    - `get_qrz_news()`: `ExternalNews.objects.filter(is_visible=True)[:5]`. No N+1 here.
    - `get_solar_data()`: Caching logic, fine.
    - `add_spot()`: `RdaStation.objects.filter(pk=rda_id).first()`. Fine. Creates `FieldSpot`. Sends TG notification. Accesses `rda.rda_code` and `rda.district_name` in the notification string. **N+1/Query Issue:** If `rda` is `None`, it handles it. But if `rda` is passed, it's fine. However, in admin or list views (not shown), accessing `rda.rda_code` without `select_related` would cause N+1.
    - `index()`: `posts_qs = Post.objects.all()` (filtered by category). `stations = list(RdaStation.objects.values(...))`. **Critical:** `list(RdaStation.objects.values(...))` loads all stations into memory. If there are many, it's bad. Also, `Post` queryset has no `select_related` or `prefetch_related`. If templates access `post.categories.all()` or `post.attachment`, it will cause N+1.
    - The view is truncated, but I can see `index` and `add_spot`. I'll focus on what's visible and note missing admin views.

4.  **Analyze `app/portal/settings.py`:**
    - DB: SQLite3. **Critical for Production:** SQLite is not recommended for production, especially with concurrent writes (like `add_spot`, `sync_qrz_news`, `vote_post`). It locks the DB. Should switch to PostgreSQL/MySQL.
    - `DEBUG = False`, `ALLOWED_HOSTS = ['*']` (security risk, but noted).
    - `USE_TZ = True`, `TIME_ZONE = 'Europe/Moscow'`. Good.
    - `MEDIA_ROOT` and `STATIC_ROOT` set. Fine.
    - `whitenoise` middleware present but `STATIC_ROOT` is used. Fine.

5.  **Identify Key Issues & Structure Response:**
    I'll structure the review as requested: Критично / Важно / Рекомендации, with file/line references.

    **Критично (Critical):**
    - `settings.py`: SQLite3 in production (`DATABASES` -> `ENGINE: sqlite3`). Concurrency locks, performance issues.
    - `models.py` (`Post`): `ordering = ['-is_pinned', 'is_archived', '-publish_at', '-id']`. Boolean ordering is unreliable in SQL. Should use `models.NullBooleanField` or integer, or handle in `order_by()`.
    - `models.py` (`FieldSpot`): Missing index on `expires_at` and `created_at`. Queries like `FieldSpot.objects.filter(expires_at__gt=timezone.now())` will scan the whole table.
    - `views.py` (`index`): `stations = list(RdaStation.objects.values(...))` loads all rows into memory. No pagination or limit.
    - `views.py` (`index`): `Post.objects.all()` without `select_related`/`prefetch_related`. If templates access `post.categories.all()`, `post.attachment`, it causes N+1.

    **Важно (Important):**
    - `models.py` (`GalleryPhoto`): `on_delete=models.CASCADE, null=True, blank=True` is contradictory. If `PhotoAlbum` is deleted, `CASCADE` deletes the photo. `null=True` allows orphaning, but `CASCADE` prevents it. Remove `null=True, blank=True` or change to `SET_NULL`.
    - `models.py` (`RdaStation`): `rda_code` should have `unique=True` to prevent duplicates.
    - `models.py` (`PageRevision`): Missing index on `page_id` (auto-created by FK, but explicit `db_index=True` or `related_name` is fine). Actually, Django auto-creates index for FKs, so it's okay.
    - `views.py` (`add_spot`): `RdaStation.objects.filter(pk=rda_id).first()` is fine, but if `rda_id` is not a valid PK, it returns `None`. The code handles it. However, `rda.rda_code` access in f-string will raise `AttributeError` if `rda` is `None`? Wait, code says: `f"<b>{rda.rda_code}</b> ({rda.district_name})" if rda else ""`. It's safe.
    - `views.py` (`sync_qrz_news`): `time.sleep` or caching logic uses global variables. Thread-unsafe in production (Gunicorn/uWSGI). Should use Django cache framework.
    - `settings.py`: `ALLOWED_HOSTS = ['*']` is a security risk. Should be explicit.

    **Рекомендации (Recommendations):**
    - Add explicit indexes in `Meta.indexes` for `Post.publish_at`, `Post.is_published`, `FieldSpot.expires_at`, `FieldSpot.created_at`.
    - Use `select_related('rda')` in `FieldSpot` queries if accessing `rda` fields.
    - Use `prefetch_related('categories')` for `Post` queries.
    - Replace global cache dicts (`SOLAR_CACHE`, `QRZ_CACHE`) with `django.core.cache`.
    - Migrate to PostgreSQL.
    - Fix `GalleryPhoto` FK constraints.
    - Add `db_index=True` to `RdaStation.rda_code`.
    - Use `django-admin` optimizations (not shown, but I'll mention how to do it for `FieldSpotAdmin`, `PostAdmin`).

6.  **Draft Response (Mental Refinement in Russian):**
    I'll structure it carefully, referencing exact lines/files.

    *Критично:*
    - `app/portal/settings.py` (строки ~60-64): SQLite3 в продакшене. Блокировки при записи, нет поддержки concurrent connections. Рекомендую PostgreSQL.
    - `app/club/models.py` (строки ~68-70, `Post.Meta.ordering`): Сортировка по булевым полям (`-is_pinned`, `is_archived`). В SQL булевы значения приводятся к 0/1, что даёт непредсказуемый порядок при равных `publish_at`. Лучше использовать `order_by()` в запросах или хранить порядок как `IntegerField`.
    - `app/club/models.py` (строки ~118-120, `FieldSpot`): Отсутствуют индексы на `expires_at` и `created_at`. Фильтрация `FieldSpot.objects.filter(expires_at__gt=timezone.now())` будет FULL TABLE SCAN.
    - `app/club/views.py` (строки ~145-146, `index`): `stations = list(RdaStation.objects.values(...))` загружает ВСЕ станции в память. При росте таблицы это вызовет OOM или тормоза. Добавьте `.values_list()` или пагинацию/лимит.
    - `app/club/views.py` (строки ~138-142, `index`): `Post.objects.all()` без `select_related`/`prefetch_related`. Если в шаблоне вызывается `post.categories.all()` или `post.attachment`, возникнет N+1 проблема.

    *Важно:*
    - `app/club/models.py` (строки ~108-110, `GalleryPhoto`): `on_delete=models.CASCADE, null=True, blank=True` — логическое противоречие. `CASCADE` удалит фото при удалении альбома, а `null=True` разрешает "сиротские" записи. Уберите `null=True, blank=True` или замените на `on_delete=models.SET_NULL`.
    - `app/club/models.py` (строки ~88-90, `RdaStation`): `rda_code` не имеет `unique=True`. Дубликаты кодов сломают логику `FieldSpot.rda`. Добавьте `unique=True`.
    - `app/club/views.py` (строки ~50-55, `sync_qrz_news` & `get_solar_data`): Глобальные словари `SOLAR_CACHE` и `QRZ_LAST_SYNC` не потокобезопасны. В продакшене (Gunicorn/uWSGI) каждый воркер будет иметь свой кэш. Используйте `django.core.cache`.
    - `app/portal/settings.py` (строка ~28): `ALLOWED_HOSTS = ['*']` — уязвимость DNS-переопределения. Замените на конкретные домены.
    - `app/club/models.py` (строки ~48-50, `PageRevision`): `Page` имеет `on_delete=models.SET_NULL` для `category`, но `PageRevision` хранит `content_backup`. При удалении `Page` ревизии удалятся (`CASCADE`). Это нормально, но учтите, что `PageRevision` не привязан к `category` напрямую.

    *Рекомендации:*
    - **Индексы и `Meta`**: Добавьте явные индексы:
      ```python
      class Meta:
          indexes = [
              models.Index(fields=['publish_at', 'is_published'], name='post_pub_idx'),
              models.Index(fields=['expires_at', 'created_at'], name='spot_exp_idx'),
          ]
      ```
    - **Оптимизация запросов в `views.py`**:
      ```python
      posts_qs = Post.objects.select_related().prefetch_related('categories').filter(is_published=True, publish_at__lte=timezone.now())
      ```
      Для `FieldSpot` в админке или списке используйте `select_related('rda')`.
    - **Миграции**: После изменений моделей запустите `python manage.py makemigrations` и `migrate`. Проверьте, что `rda_code` получит `unique=True`, а `GalleryPhoto` изменит FK.
    - **Админка**: Если используется `ModelAdmin`, обязательно добавляйте `list_select_related = ('rda',)` и `list_prefetch_related = ('categories',)` для избежания N+1 в списке.
    - **Безопасность БД**: SQLite не поддерживает `SELECT FOR UPDATE` и имеет ограничения на запись. Для `vote_post` и `add_spot` (инкремент лайков/дизлайков) используйте `F()` выражения: `Post.objects.filter(pk=pk).update(likes=F('likes') + 1)`, чтобы избежать race conditions.
    - **Кэширование**: Замените `SOLAR_CACHE` на `cache.set('solar_data', data, timeout=3600)`.

7.  **Self-Correction/Verification during drafting:**
    - *Check `Post.ordering`*: Django docs say boolean fields can be used in `ordering`, but it's generally discouraged because `0` and `1` don't guarantee stable ordering across different rows with the same boolean value. I'll note it as important/critical depending on impact. I'll put it in "Важно" or "Критично". I'll keep it in "Критично" because it affects the main feed.
    - *Check `GalleryPhoto` FK*: `on_delete=CASCADE, null=True, blank=True` is indeed contradictory. Django allows it, but it's bad practice. I'll mark it as Important.
    - *Check `FieldSpot` indexing*: `expires_at` and `created_at` are critical for filtering active spots. I'll emphasize adding indexes.
    - *Check `views.py` truncation*: The file cuts off at `return render(request, 'club/index.html', {'solar': get`. I'll note that the rest of `index` and `vote_post` need review, but I'll base analysis on what

---

## 4. Senior Python-ревьюер — `Yandex: yandexgpt-5.1` (1.1с | 385 симв. | 348 ток. | 3 упом. файлов)

К сожалению, вы не предоставили содержимое файлов `views.py`, `admin.py` и `forms.py`, поэтому я не могу провести детальный анализ и дать конкретные рекомендации. Пожалуйста, предоставьте содержимое этих файлов, и я смогу:

- проверить обработку исключений;
- выявить дублирование логики;
- оценить валидацию форм;
- проанализировать читаемость кода;
- предложить примеры рефакторинга.

---

## 5. Frontend / UI-аудитор — `Yandex: yandexgpt (Pro)` (11.7с | 1874 симв. | 7539 ток. | 4 упом. файлов)

### Критично

1. **Использование `|safe` в шаблонах**:
   - В файле `app/club/templates/club/index.html` используется фильтр `|safe` для вывода содержимого постов (`{{ post.content|striptags|safe|safe|truncatewords:45 }}`). Это может привести к XSS-уязвимостям, если содержимое не очищено должным образом. Рекомендуется использовать `|safe` только для проверенных данных или применять более безопасные методы вывода HTML-содержимого.

### Важно

1. **Проверка содержимого постов**:
   - Необходимо убедиться, что содержимое постов (`post.content`) проходит через проверку на наличие вредоносного кода перед использованием фильтра `|safe`. Это можно сделать с помощью специальных библиотек для очистки HTML, например, `bleach`.

2. **Обработка пользовательского ввода**:
   - В форме для добавления спотов (`spotForm`) необходимо проверить все входные данные на сервере перед их сохранением. Это поможет предотвратить внедрение вредоносного кода и другие уязвимости.

### Рекомендации

1. **Использование CSP (Content Security Policy)**:
   - Настроить CSP для ограничения источников исполняемого кода и предотвращения XSS-атак. Это добавит дополнительный уровень защиты к вашему приложению.

2. **Адаптивность**:
   - Проверить, что все элементы интерфейса адаптированы для мобильных устройств. В `index.html` используются стили, которые могут не оптимально отображаться на маленьких экранах. Рекомендуется использовать медиазапросы для адаптации дизайна.

3. **Работа со статикой/медиа**:
   - Убедиться, что все статические файлы (CSS, JavaScript) правильно подключены и доступны. В `base.html` следует проверить подключение файлов и их доступность.

4. **Навигация/меню**:
   - Проверить, что навигационное меню и другие элементы управления удобно расположены и доступны для пользователей. В `index.html` можно добавить проверку на доступность основных разделов и кнопок.

---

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
