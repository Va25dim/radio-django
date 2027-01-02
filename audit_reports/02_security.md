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
