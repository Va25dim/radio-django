import os, io
from PIL import Image, ImageOps
from django import forms
from django.utils.html import format_html, mark_safe
from django.core.files.base import ContentFile
from django.contrib import admin
from django.contrib.auth.signals import user_login_failed, user_logged_in
from django.dispatch import receiver
from django.conf import settings
from .models import Post, Page, PageRevision, Category, RdaStation, ExternalNews, PhotoAlbum, GalleryPhoto, MemberConsent, FieldSpot
from .views import sync_qrz_news
from .tg_notify import send_tg
from .middleware import get_client_ip

def rebuild_gallery_page():
    albums = list(PhotoAlbum.objects.prefetch_related('photos').all())
    all_photos = list(GalleryPhoto.objects.select_related('album').all())
    if not all_photos:
        return
    btns = [f'<button class="gal-tab active" onclick="filterGal(\'all\', this)" style="border:none;background:#1d4ed8;color:#fff;padding:7px 14px;border-radius:20px;font-size:13px;font-weight:600;cursor:pointer;">Все снимки ({len(all_photos)})</button>']
    for alb in albums:
        cnt = alb.photos.count()
        if cnt:
            btns.append(f'<button class="gal-tab" onclick="filterGal(\'alb-{alb.id}\', this)" style="border:1px solid #cbd5e1;background:#f8fafc;color:#334155;padding:7px 14px;border-radius:20px;font-size:13px;font-weight:600;cursor:pointer;">{alb.title} ({cnt})</button>')
    cards = []
    for p in all_photos:
        aid = f"alb-{p.album.id}" if p.album else "alb-none"
        cap = p.title or (p.album.title if p.album else "")
        badge = f'<div style="position:absolute;bottom:8px;left:8px;right:8px;background:rgba(15,23,42,0.72);backdrop-filter:blur(4px);color:#fff;font-size:12px;padding:4px 9px;border-radius:6px;pointer-events:none;">{cap}</div>' if cap else ''
        cards.append(
            f'<div class="gal-item {aid}" style="break-inside:avoid;margin-bottom:14px;position:relative;border-radius:12px;overflow:hidden;box-shadow:0 4px 12px rgba(0,0,0,0.08);background:#0f172a;">'
            f'<img src="{p.image.url}" data-title="{cap}" onclick="openLb(this.src)" style="width:100%;height:auto;display:block;cursor:zoom-in;transition:transform 0.3s ease;" onmouseover="this.style.transform=\'scale(1.04)\'" onmouseout="this.style.transform=\'scale(1)\'">'
            f'{badge}</div>'
        )
    html = (
        '<style>.masonry-grid{column-count:3;column-gap:14px;}@media(max-width:900px){.masonry-grid{column-count:2;}}@media(max-width:540px){.masonry-grid{column-count:1;}}</style>'
        '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:18px;">' + ''.join(btns) + '</div>'
        '<div class="masonry-grid">' + ''.join(cards) + '</div>'
        '<script>function filterGal(c,b){document.querySelectorAll(".gal-tab").forEach(x=>{x.style.background="#f8fafc";x.style.color="#334155";x.style.border="1px solid #cbd5e1";});b.style.background="#1d4ed8";b.style.color="#fff";b.style.border="none";document.querySelectorAll(".gal-item").forEach(e=>{e.style.display=(c==="all"||e.classList.contains(c))?"block":"none";});}</script>'
    )
    Page.objects.filter(title__icontains='Фотоальбомы').update(content=html)

def compress_upload(uploaded_file):
    img = Image.open(uploaded_file)
    img = ImageOps.exif_transpose(img).convert('RGB')
    img.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format='JPEG', quality=85, optimize=True)
    base = os.path.splitext(os.path.basename(uploaded_file.name))[0]
    return ContentFile(buf.getvalue(), name=f"{base}.jpg")

class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True

class MultiFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultiFileInput())
        super().__init__(*args, **kwargs)
    def clean(self, data, initial=None):
        single_clean = super().clean
        return [single_clean(d, initial) for d in data] if isinstance(data, (list, tuple)) else ([single_clean(data, initial)] if data else [])

class AlbumAdminForm(forms.ModelForm):
    upload_photos = MultiFileField(label="Добавить пачку фото в этот альбом (Ctrl+A)", required=False)
    class Meta:
        model = PhotoAlbum
        fields = ('title', 'description', 'order', 'upload_photos')

class PhotoInline(admin.TabularInline):
    model = GalleryPhoto
    extra = 0
    fields = ('preview', 'title', 'image')
    readonly_fields = ('preview',)
    def preview(self, obj):
        return format_html('<img src="{}" style="width:72px;height:48px;object-fit:cover;border-radius:4px;border:1px solid #cbd5e1;" />', obj.image.url) if obj.image else "—"
    preview.short_description = "Снимок"

@admin.register(PhotoAlbum)
class PhotoAlbumAdmin(admin.ModelAdmin):
    form = AlbumAdminForm
    inlines = [PhotoInline]
    list_display = ('cover', 'title', 'photo_count', 'description', 'order')
    list_editable = ('order',)
    search_fields = ('title', 'description')
    def cover(self, obj):
        first = obj.photos.first()
        return format_html('<img src="{}" style="width:64px;height:44px;object-fit:cover;border-radius:4px;" />', first.image.url) if first and first.image else "📁"
    cover.short_description = "Обложка"
    def photo_count(self, obj):
        return format_html('<span class="badge badge-primary">{} фото</span>', obj.photos.count())
    photo_count.short_description = "В альбоме"
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        for f in (form.cleaned_data.get('upload_photos') or []):
            GalleryPhoto.objects.create(album=obj, image=compress_upload(f))
        rebuild_gallery_page()
    def save_formset(self, request, form, formset, change):
        super().save_formset(request, form, formset, change)
        rebuild_gallery_page()
    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        rebuild_gallery_page()

class RevisionInline(admin.TabularInline):
    model = PageRevision
    extra = 0
    can_delete = True
    fields = ('saved_at', 'short_text')
    readonly_fields = ('saved_at', 'short_text')
    def short_text(self, obj):
        return (obj.content_backup[:140] + '...') if len(obj.content_backup) > 140 else obj.content_backup
    short_text.short_description = "Фрагмент старой версии"

@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    class Media:
        js = ('https://cdn.jsdelivr.net/npm/@ckeditor/ckeditor5-build-classic@41.4.2/build/ckeditor.js', 'https://cdn.jsdelivr.net/npm/@ckeditor/ckeditor5-build-classic@41.4.2/build/translations/ru.js', '/static/ck_init.js')
    inlines = [RevisionInline]
    list_display = ('title', 'category', 'order')
    list_editable = ('category', 'order')
    def save_model(self, request, obj, form, change):
        if change and obj.pk:
            old = Page.objects.filter(pk=obj.pk).first()
            if old and old.content and old.content != obj.content:
                PageRevision.objects.create(page=old, content_backup=old.content)
        super().save_model(request, obj, form, change)

@admin.action(description="Опубликовать выбранные материалы")
def make_published(modeladmin, request, queryset): queryset.update(is_published=True)

@admin.action(description="Снять с публикации (в черновики)")
def make_draft(modeladmin, request, queryset): queryset.update(is_published=False)

@admin.action(description="Отправить в архив (устарело)")
def make_archived(modeladmin, request, queryset): queryset.update(is_archived=True)

@admin.action(description="Очистить неиспользуемые файлы в media/")
def clean_orphan_files(modeladmin, request, queryset):
    used = set()
    for p in Post.objects.exclude(attachment=''):
        used.add(os.path.basename(p.attachment.name))
        used.add(os.path.splitext(os.path.basename(p.attachment.name))[0] + '.pdf')
    for g in GalleryPhoto.objects.exclude(image=''):
        used.add(os.path.basename(g.image.name))
    removed = 0
    for sub in ('docs', 'gallery'):
        folder = os.path.join(settings.MEDIA_ROOT, sub)
        if os.path.exists(folder):
            for fn in os.listdir(folder):
                if fn not in used:
                    os.remove(os.path.join(folder, fn))
                    removed += 1
    modeladmin.message_user(request, f"Очистка завершена! Удалено неиспользуемых файлов: {removed}")

@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    class Media:
        js = ('https://cdn.jsdelivr.net/npm/@ckeditor/ckeditor5-build-classic@41.4.2/build/ckeditor.js', 'https://cdn.jsdelivr.net/npm/@ckeditor/ckeditor5-build-classic@41.4.2/build/translations/ru.js', '/static/ck_init.js')
    list_display = ('title', 'doc_badge', 'is_published', 'is_pinned', 'is_archived', 'publish_at')
    list_filter = ('is_published', 'is_pinned', 'is_archived', 'categories')
    list_editable = ('is_published', 'is_pinned', 'is_archived')
    search_fields = ('title', 'excerpt', 'content')
    filter_horizontal = ('categories',)
    actions = [make_published, make_draft, make_archived, clean_orphan_files]
    fieldsets = (
        ("1. Текст и анонс", {"fields": ("title", "excerpt", "content")}),
        ("2. Документы и видео", {"fields": ("attachment", "video_url")}),
        ("3. Публикация и архив", {"fields": ("is_published", "is_pinned", "is_archived", "publish_at")}),
        ("4. Рубрики и статистика", {"fields": ("categories", "likes", "dislikes")}),
    )
    def doc_badge(self, obj):
        return format_html('<span class="badge badge-primary">📎 {}</span>', obj.attachment.name.split('.')[-1].upper()) if obj.attachment else "—"
    doc_badge.short_description = "Файл"
    def log_change(self, request, obj, message):
        if obj.attachment: message = f'Файл: {obj.attachment.name}'
        super().log_change(request, obj, message)

@admin.register(MemberConsent)
class MemberConsentAdmin(admin.ModelAdmin):
    list_display = ('callsign', 'full_name', 'rda_code', 'consent_badge', 'has_consent', 'paper_form_number', 'consent_source')
    list_filter = ('has_consent', 'rda_code')
    list_editable = ('has_consent', 'paper_form_number', 'consent_source')
    search_fields = ('callsign', 'full_name', 'srr_number', 'paper_form_number')
    def consent_badge(self, obj):
        return mark_safe('<span class="badge badge-success">✔ Разрешено</span>') if obj.has_consent else mark_safe('<span class="badge badge-secondary">🔒 Обезличено</span>')
    consent_badge.short_description = "Статус ПДн"

@admin.register(RdaStation)
class RdaStationAdmin(admin.ModelAdmin):
    list_display = ('rda_code', 'district_name', 'callsigns', 'lat', 'lon')
    search_fields = ('rda_code', 'district_name', 'callsigns')

@admin.action(description="Подтянуть свежие новости с QRZ.RU прямо сейчас")
def force_sync_qrz(modeladmin, request, queryset):
    sync_qrz_news(force=True)
    modeladmin.message_user(request, "Лента новостей QRZ.RU успешно обновлена!")

@admin.register(ExternalNews)
class ExternalNewsAdmin(admin.ModelAdmin):
    list_display = ('title', 'published_date', 'is_visible')
    list_editable = ('is_visible',)
    search_fields = ('title',)
    actions = [force_sync_qrz]

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug')
    prepopulated_fields = {'slug': ('name',)}

@receiver(user_logged_in)
def log_success_login(sender, request, user, **kwargs):
    ip = get_client_ip(request) if request else 'unknown'
    send_tg(f"✅ <b>Успешный вход в админку портала!</b>\n👤 Логин: <code>{user.username}</code>\n🌐 IP: <code>{ip}</code>", importance="important")

@receiver(user_login_failed)
def log_failed_login(sender, credentials, request, **kwargs):
    ip = get_client_ip(request) if request else 'unknown'
    u, pw = credentials.get('username', ''), credentials.get('password', '')
    print(f"[HACK-WATCH] Неудачный вход! IP: {ip} | Логин: {u} | Пароль: {pw}", flush=True)
    send_tg(f"🚨 <b>Неудачная попытка входа в админку!</b>\n🌐 IP: <code>{ip}</code>\n👤 Логин: <code>{u}</code>\n🔑 Пароль: <code>{pw}</code>", importance="important")


@admin.register(FieldSpot)
class FieldSpotAdmin(admin.ModelAdmin):
    list_display = ('callsign', 'rda', 'frequency', 'comment', 'created_at', 'expires_at')
    search_fields = ('callsign', 'frequency', 'comment')
