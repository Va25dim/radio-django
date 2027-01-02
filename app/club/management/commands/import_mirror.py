import os
import re
import time
import base64
import httpx
from urllib.parse import urljoin, unquote
from bs4 import BeautifulSoup
from django.core.management.base import BaseCommand
from django.utils.text import slugify
from club.models import Category, Post

class Command(BaseCommand):
    def handle(self, *args, **options):
        base_url = base64.b64decode('aHR0cHM6Ly91YTF3Y2YucnUv').decode()
        media_docs = '/app/media/docs'
        os.makedirs(media_docs, exist_ok=True)
        default_cat, _ = Category.objects.get_or_create(name='Архив', defaults={'slug': 'archive'})
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0'}
        count = 0
        with httpx.Client(headers=headers, follow_redirects=True, timeout=15.0) as client:
            for page in range(1, 15):
                url = base_url if page == 1 else f'{base_url}?page{page}'
                try:
                    resp = client.get(url)
                    if resp.status_code != 200:
                        break
                except Exception:
                    continue
                soup = BeautifulSoup(resp.text, 'html.parser')
                blocks = soup.find_all('table', class_='eBlock')
                if not blocks:
                    break
                for block in blocks:
                    title_el = block.find('div', class_='eTitle')
                    msg_el = block.find('div', class_='eMessage')
                    details_el = block.find('div', class_='eDetails')
                    if not title_el or not msg_el:
                        continue
                    title = title_el.get_text(strip=True)[:195]
                    content = msg_el.get_text('\n', strip=True)
                    cat = default_cat
                    if details_el:
                        m = re.search(r'Категория:\s*([^|]+)', details_el.get_text())
                        if m:
                            c_name = m.group(1).strip()
                            c_slug = slugify(c_name, allow_unicode=True) or 'cat'
                            cat, _ = Category.objects.get_or_create(name=c_name, defaults={'slug': c_slug[:45]})
                    pdf_rel = None
                    for a in msg_el.find_all('a', href=True):
                        href = a['href']
                        if '.pdf' in href.lower():
                            full_pdf = urljoin(base_url, href)
                            fname = os.path.basename(unquote(full_pdf.split('?')[0]))
                            dst_pdf = os.path.join(media_docs, fname)
                            if not os.path.exists(dst_pdf):
                                try:
                                    r_pdf = client.get(full_pdf)
                                    if r_pdf.status_code == 200:
                                        with open(dst_pdf, 'wb') as f_out:
                                            f_out.write(r_pdf.content)
                                except Exception:
                                    pass
                            if os.path.exists(dst_pdf):
                                pdf_rel = f'docs/{fname}'
                                break
                    if not Post.objects.filter(title=title).exists():
                        Post.objects.create(title=title, category=cat, content=content, attachment=pdf_rel)
                        count += 1
                print(f'Page {page} done. Total imported: {count}')
                time.sleep(1.5)
