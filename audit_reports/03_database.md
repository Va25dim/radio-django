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
