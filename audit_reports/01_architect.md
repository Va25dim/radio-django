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
