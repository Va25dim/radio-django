import os, asyncio, base64, hashlib, httpx
from urllib.parse import urljoin, urlparse, unquote
from bs4 import BeautifulSoup
from django.core.management.base import BaseCommand
from django.utils.text import slugify
from asgiref.sync import sync_to_async
from club.models import Page

class Command(BaseCommand):
    def handle(self, *args, **options):
        asyncio.run(self.run_crawler())

    async def download_asset(self, client, url, assets_dir):
        try:
            clean_url = url.split('?')[0]
            ext = os.path.splitext(unquote(clean_url))[1].lower()
            if ext not in ['.jpg', '.jpeg', '.png', '.gif', '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.zip', '.rar']:
                return None
            h = hashlib.md5(url.encode()).hexdigest()[:10]
            orig_name = os.path.basename(unquote(clean_url)) or f'file{ext}'
            fname = f'{h}_{orig_name}'
            dst = os.path.join(assets_dir, fname)
            if not os.path.exists(dst):
                r = await client.get(url)
                if r.status_code == 200:
                    with open(dst, 'wb') as f:
                        f.write(r.content)
            return f'/media/assets/{fname}' if os.path.exists(dst) else None
        except Exception:
            return None

    async def process_html(self, client, soup_block, base_url, assets_dir):
        if not soup_block:
            return ''
        for s in soup_block.find_all(['script', 'style', 'iframe']):
            s.decompose()
        for img in soup_block.find_all('img', src=True):
            full = urljoin(base_url, img['src'])
            local = await self.download_asset(client, full, assets_dir)
            if local:
                img['src'] = local
                img['style'] = 'max-width:100%; height:auto;'
        for a in soup_block.find_all('a', href=True):
            full = urljoin(base_url, a['href'])
            local = await self.download_asset(client, full, assets_dir)
            if local:
                a['href'] = local
                a['target'] = '_blank'
            elif urlparse(full).netloc == urlparse(base_url).netloc:
                a['href'] = full
                a['target'] = '_blank'
        return str(soup_block)

    async def run_crawler(self):
        base_url = base64.b64decode('aHR0cHM6Ly91YTF3Y2YucnUv').decode()
        assets_dir = '/app/media/assets'
        os.makedirs(assets_dir, exist_ok=True)
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0'}
        sem = asyncio.Semaphore(6)
        async with httpx.AsyncClient(headers=headers, follow_redirects=True, timeout=20.0) as client:
            r = await client.get(base_url)
            soup = BeautifulSoup(r.text, 'html.parser')
            menu_links = []
            seen = set()
            for idx, a in enumerate(soup.select('td.uMenuItem a, ul.uMenuRoot a, div.boxContent a')):
                href = a.get('href', '')
                title = a.get_text(strip=True)
                full = urljoin(base_url, href)
                if not title or title == 'Главная страница' or full in seen:
                    continue
                if urlparse(full).netloc == urlparse(base_url).netloc and '/news/' not in full and full.rstrip('/') != base_url.rstrip('/'):
                    seen.add(full)
                    menu_links.append((idx, title, full))

            async def fetch_page(idx, title, url):
                async with sem:
                    try:
                        resp = await client.get(url)
                        if resp.status_code != 200:
                            return
                        psoup = BeautifulSoup(resp.text, 'html.parser')
                        body = (
                            psoup.find('td', class_='content-block') or
                            psoup.find('div', class_='page-content-wrapper') or
                            psoup.find('td', class_='eText') or
                            psoup.find('div', class_='eMessage')
                        )
                        if not body:
                            for div in psoup.find_all(['div', 'td']):
                                if div.find('h1') and len(div.get_text(strip=True)) < 15000:
                                    body = div
                                    break
                        html_content = await self.process_html(client, body, url, assets_dir)
                        slug = slugify(title, allow_unicode=True)[:45] or f'page-{idx}'
                        await sync_to_async(Page.objects.update_or_create)(
                            slug=slug, defaults={'title': title[:195], 'content': html_content, 'order': idx}
                        )
                        print(f'Updated: {title} ({len(html_content)} bytes)')
                    except Exception:
                        pass

            await asyncio.gather(*(fetch_page(i, t, u) for i, t, u in menu_links))
