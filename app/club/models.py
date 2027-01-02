from django.db import models
from django.utils import timezone

class Category(models.Model):
    name = models.CharField("Категория / Рубрика", max_length=100)
    slug = models.SlugField("URL-код", unique=True)
    def __str__(self): return self.name
    class Meta:
        verbose_name = "Категория / Рубрика"
        verbose_name_plural = "Категории и рубрики"

class Page(models.Model):
    title = models.CharField("Название в верхнем меню", max_length=255)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Автовывод публикаций из рубрики")
    content = models.TextField("Вступительный текст / Содержимое (HTML)", blank=True)
    order = models.IntegerField("Порядок в меню", default=0)
    def __str__(self): return self.title
    class Meta:
        verbose_name = "Раздел меню"
        verbose_name_plural = "Разделы верхнего меню"
        ordering = ['order', 'id']

class PageRevision(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="revisions")
    saved_at = models.DateTimeField("Дата сохранения", auto_now_add=True)
    content_backup = models.TextField("Сохранённая версия текста")
    def __str__(self): return f"Версия от {self.saved_at:%d.%m.%Y %H:%M}"
    class Meta:
        verbose_name = "Ревизия страницы"
        verbose_name_plural = "История версий (Ревизии)"
        ordering = ['-saved_at']

class Post(models.Model):
    title = models.CharField("Заголовок публикации", max_length=255)
    excerpt = models.TextField("Краткий анонс для ленты (необязательно)", blank=True)
    content = models.TextField("Полный текст публикации")
    attachment = models.FileField("Прикрепленный документ (PDF / Word / Excel)", upload_to="docs/", blank=True, null=True)
    video_url = models.URLField("Ссылка на видео (ВК Видео / RuTube)", blank=True, null=True)
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)
    publish_at = models.DateTimeField("Отложенная публикация (дата/время)", default=timezone.now)
    is_published = models.BooleanField("Опубликовано (видно всем)", default=True)
    is_pinned = models.BooleanField("Закрепить вверху", default=False)
    is_archived = models.BooleanField("В архиве (устаревший документ/положение)", default=False)
    likes = models.IntegerField("Интересно (лайки)", default=0)
    dislikes = models.IntegerField("Не интересно (дизлайки)", default=0)
    categories = models.ManyToManyField(Category, verbose_name="Рубрики / Разделы", blank=True)
    def __str__(self): return self.title
    class Meta:
        verbose_name = "Публикация / Документ"
        verbose_name_plural = "Публикации (Новости, Статьи, Документы)"
        ordering = ['-is_pinned', 'is_archived', '-publish_at', '-id']

class RdaStation(models.Model):
    rda_code = models.CharField("Район RDA (напр. PS-01)", max_length=20)
    district_name = models.CharField("Название района / города", max_length=120)
    callsigns = models.TextField("Позывные радиолюбителей (через запятую)")
    lat = models.FloatField("Широта (Lat)")
    lon = models.FloatField("Долгота (Lon)")
    def __str__(self): return f"{self.rda_code} — {self.district_name}"
    class Meta:
        verbose_name = "Точка RDA на карте"
        verbose_name_plural = "Карта районов RDA"
        ordering = ['rda_code']

class ExternalNews(models.Model):
    title = models.CharField("Заголовок новости", max_length=300)
    url = models.URLField("Ссылка на источник", unique=True)
    published_date = models.CharField("Дата", max_length=50, blank=True)
    is_visible = models.BooleanField("Показывать на главной", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.title
    class Meta:
        verbose_name = "Внешняя новость (QRZ.RU)"
        verbose_name_plural = "Внешние новости (QRZ.RU)"
        ordering = ['-id']

class PhotoAlbum(models.Model):
    title = models.CharField("Название альбома", max_length=200)
    description = models.CharField("Короткое описание", max_length=300, blank=True)
    order = models.IntegerField("Порядок вывода", default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.title
    class Meta:
        verbose_name = "Фотоальбом"
        verbose_name_plural = "Фотоальбомы (Разделы)"
        ordering = ['order', '-id']

class GalleryPhoto(models.Model):
    album = models.ForeignKey(PhotoAlbum, on_delete=models.CASCADE, verbose_name="Альбом", null=True, blank=True, related_name="photos")
    title = models.CharField("Подпись к фото", max_length=200, blank=True)
    image = models.ImageField("Фотография", upload_to="gallery/")
    created_at = models.DateTimeField(auto_now_add=True)
    def __str__(self): return self.title or self.image.name
    class Meta:
        verbose_name = "Фотография галереи"
        verbose_name_plural = "Фотогалерея"
        ordering = ['-id']

class MemberConsent(models.Model):
    callsign = models.CharField("Позывной", max_length=20, unique=True)
    full_name = models.CharField("ФИО (хранится в закрытой БД)", max_length=200)
    rda_code = models.CharField("Район RDA", max_length=20, blank=True)
    srr_number = models.CharField("Номер СРР", max_length=30, blank=True)
    has_consent = models.BooleanField("Согласие на публикацию ФИО (ст. 10.1 152-ФЗ)", default=False)
    paper_form_number = models.CharField("Номер бумажного бланка", max_length=50, blank=True)
    consent_source = models.CharField("Способ получения (бумага / портал)", max_length=100, default="Не получено")
    updated_at = models.DateTimeField(auto_now=True)
    def public_label(self):
        return f"{self.callsign} ({self.full_name})" if self.has_consent else f"{self.callsign}"
    def __str__(self): return f"{self.callsign} — {'Согласие ЕСТЬ' if self.has_consent else 'ОБЕЗЛИЧЕНО'}"
    class Meta:
        verbose_name = "Согласие 152-ФЗ (Реестр)"
        verbose_name_plural = "152-ФЗ: Согласия и обезличивание"
        ordering = ['callsign']

class FieldSpot(models.Model):
    callsign = models.CharField("Позывной (напр. R1XX/P)", max_length=25)
    rda = models.ForeignKey(RdaStation, on_delete=models.CASCADE, verbose_name="Район RDA", null=True, blank=True)
    frequency = models.CharField("Частота и мода (напр. 7.115 LSB)", max_length=50)
    qth = models.CharField("Свой QTH-локатор (напр. KO47hi)", max_length=10, blank=True)
    lat = models.FloatField("Точная широта GPS", null=True, blank=True)
    lon = models.FloatField("Точная долгота GPS", null=True, blank=True)
    comment = models.CharField("Комментарий (необязательно)", max_length=200, blank=True)
    created_at = models.DateTimeField("Время спота", auto_now_add=True)
    expires_at = models.DateTimeField("Активен до")

    def __str__(self):
        return f"{self.callsign} ({self.rda.rda_code if self.rda else self.qth}) — {self.frequency}"

    class Meta:
        verbose_name = "Полевой спот / Анонс"
        verbose_name_plural = "Полевые споты (Я в эфире)"
        ordering = ['-created_at']
