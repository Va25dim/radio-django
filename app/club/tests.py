from datetime import timedelta
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.utils import timezone
from .models import Category, FieldSpot, GalleryPhoto, MemberConsent, Page, PhotoAlbum, Post, RdaStation

TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

class RadioPortalRegressionTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.cat = Category.objects.create(name="Новости клуба", slug="news")
        self.page = Page.objects.create(title="Новости", category=self.cat, content="<p>Раздел новостей</p>", order=1)
        self.post = Post.objects.create(
            title="Тестовая публикация",
            excerpt="Краткий анонс",
            content="Полный текст тестовой публикации",
            is_published=True,
        )
        self.post.categories.add(self.cat)
        self.arch_post = Post.objects.create(
            title="Архивное положение",
            content="Текст архива",
            is_published=True,
            is_archived=True,
        )
        self.arch_post.categories.add(self.cat)
        self.rda = RdaStation.objects.create(
            rda_code="PS-01",
            district_name="г. Псков",
            callsigns="R1WAB, UA1W",
            lat=57.8136,
            lon=28.3496,
        )
        self.album = PhotoAlbum.objects.create(title="Полевой выезд", description="Тест альбома", order=1)
        self.photo1 = GalleryPhoto.objects.create(
            album=self.album,
            title="Фото 1",
            image=SimpleUploadedFile("p1.png", TINY_PNG, content_type="image/png"),
        )
        self.photo2 = GalleryPhoto.objects.create(
            album=self.album,
            title="Фото 2",
            image=SimpleUploadedFile("p2.png", TINY_PNG, content_type="image/png"),
        )

    def tearDown(self):
        for p in (self.photo1, self.photo2):
            if p.image:
                p.image.delete(save=False)

    def test_main_routes_render_200(self):
        urls = [
            "/",
            f"/?cat={self.cat.slug}",
            f"/post/{self.post.pk}/",
            f"/page/{self.page.pk}/",
            "/map/",
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Ошибка загрузки {url}: {resp.status_code}")

    def test_page_shows_active_and_archived_posts(self):
        resp = self.client.get(f"/page/{self.page.pk}/")
        html = resp.content.decode("utf-8")
        self.assertIn("Тестовая публикация", html)
        self.assertIn("Архивное положение", html)

    @patch("club.views.send_tg")
    def test_vote_post_increments_counters(self, mock_tg):
        r1 = self.client.post(f"/vote/{self.post.pk}/like/")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["likes"], 1)
        r2 = self.client.post(f"/vote/{self.post.pk}/dislike/")
        self.assertEqual(r2.json()["dislikes"], 1)
        self.assertEqual(mock_tg.call_count, 2)

    @patch("club.views.send_tg")
    def test_add_spot_and_rate_limit(self, mock_tg):
        resp1 = self.client.post(
            "/spot/add/",
            {"callsign": "r1wab/p", "rda_id": self.rda.pk, "frequency": "7.115 LSB", "hours": "3"},
            REMOTE_ADDR="10.10.10.55",
        )
        self.assertEqual(resp1.status_code, 302)
        self.assertEqual(FieldSpot.objects.filter(callsign="R1WAB/P").count(), 1)
        self.assertEqual(mock_tg.call_count, 1)

        resp2 = self.client.post(
            "/spot/add/",
            {"callsign": "R1WAB/M", "rda_id": self.rda.pk, "frequency": "14.150 USB", "hours": "2"},
            REMOTE_ADDR="10.10.10.55",
        )
        self.assertEqual(resp2.status_code, 302)
        self.assertEqual(FieldSpot.objects.filter(callsign="R1WAB/M").count(), 0)

    def test_member_consent_anonymization(self):
        m = MemberConsent.objects.create(callsign="R1TEST", full_name="Иванов Иван", has_consent=False)
        self.assertEqual(m.public_label(), "R1TEST")
        m.has_consent = True
        self.assertEqual(m.public_label(), "R1TEST (Иванов Иван)")
