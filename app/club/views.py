from django.utils import timezone
from datetime import datetime
import time, base64, json, httpx
from bs4 import BeautifulSoup
from django.shortcuts import render, get_object_or_404
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.views.decorators.csrf import csrf_exempt


from .tg_notify import send_tg
from .models import Post, Page, Category, RdaStation, ExternalNews

QRZ_LAST_SYNC = 0

def sync_qrz_news(force=False):
    global QRZ_LAST_SYNC
    now = time.time()
    if not force and (now - QRZ_LAST_SYNC < 3600) and ExternalNews.objects.exists():
        return
    import xml.etree.ElementTree as ET
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Accept-Language': 'ru-RU,ru;q=0.9',
    }
    added = 0
    # 1. Пробуем RSS-ленту
    try:
        r = httpx.get('https://www.qrz.ru/rss/news', headers=headers, timeout=8.0, follow_redirects=True)
        if r.status_code == 200 and '<item>' in r.text:
            root = ET.fromstring(r.text)
            for item in root.findall('.//item')[:8]:
                t = (item.findtext('title') or '').strip()
                u = (item.findtext('link') or '').strip()
                d = (item.findtext('pubDate') or '')[:16].strip()
                if t and u:
                    ExternalNews.objects.get_or_create(url=u, defaults={'title': t, 'published_date': d})
                    added += 1
    except Exception:
        pass

    # 2. Если RSS не отдал — парсим напрямую HTML-страницу /news/
    if added == 0:
        try:
            r = httpx.get('https://www.qrz.ru/news/', headers=headers, timeout=10.0, follow_redirects=True)
            if r.status_code == 200:
                soup = BeautifulSoup(r.text, 'html.parser')
                for a in soup.select('h2 a, h3 a, h4 a, .news-title a, a[href*="/news/"]'):
                    t = a.get_text(' ', strip=True)
                    href = a.get('href', '')
                    if len(t) > 25 and ('/news/' in href or 'qrz.ru' in href) and not any(x in t.lower() for x in ['подробнее', 'читать', 'все новости', 'комментар']):
                        full_u = href if href.startswith('http') else 'https://qrz.ru' + href
                        ExternalNews.objects.get_or_create(url=full_u, defaults={'title': t, 'published_date': datetime.now().strftime('%d.%m.%Y')})
                        added += 1
                        if added >= 8:
                            break
        except Exception as e:
            print('Ошибка парсинга HTML QRZ:', e)

    if added > 0:
        QRZ_LAST_SYNC = now

def get_qrz_news():
    sync_qrz_news(force=False)
    return ExternalNews.objects.filter(is_visible=True)[:5]
    url = base64.b64decode('aHR0cHM6Ly93d3cucXJ6LnJ1L25ld3Mv').decode()
    items = []
    try:
        r = httpx.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=6.0, follow_redirects=True)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, 'html.parser')
            for a in soup.select('a[href*="/news/"]')[:18]:
                t = a.get_text(strip=True)
                href = a.get('href', '')
                if len(t) > 25 and '/news/' in href and not any(x['title'] == t for x in items):
                    full_url = href if href.startswith('http') else 'https://qrz.ru' + href
                    items.append({'title': t, 'url': full_url})
                if len(items) >= 5:
                    break
    except Exception:
        pass
    if items:
        QRZ_CACHE['ts'] = now
        QRZ_CACHE['items'] = items
    return QRZ_CACHE['items']

import xml.etree.ElementTree as ET
SOLAR_CACHE = {'ts': 0, 'sfi': '145', 'a': '8', 'k': '2', 'cond': 'Спокойно (хорошее КВ)'}

def get_solar_data():
    import time, httpx
    now = time.time()
    if now - SOLAR_CACHE['ts'] < 3600 and SOLAR_CACHE['ts'] > 0:
        return SOLAR_CACHE
    try:
        r1 = httpx.get('https://services.swpc.noaa.gov/products/summary/10cm-flux.json', timeout=4.0)
        if r1.status_code == 200:
            SOLAR_CACHE['sfi'] = str(r1.json().get('Flux', '145'))
        r2 = httpx.get('https://services.swpc.noaa.gov/products/summary/noaa-planetary-kindex.json', timeout=4.0)
        if r2.status_code == 200:
            data = r2.json()
            if len(data) > 1:
                kp = float(data[-1][1])
                SOLAR_CACHE['k'] = str(round(kp))
                SOLAR_CACHE['a'] = str(round(kp * 4))
                SOLAR_CACHE['cond'] = 'Спокойно (хорошее КВ)' if kp <= 2.5 else ('Возмущения' if kp <= 4.5 else 'Магнитная буря!')
        SOLAR_CACHE['ts'] = now
    except Exception:
        pass
    return SOLAR_CACHE
    try:
        r = httpx.get('https://www.hamqsl.com/solarxml.php', timeout=5.0)
        if r.status_code == 200:
            root = ET.fromstring(r.text)
            sd = root.find('solardata')
            if sd is not None:
                SOLAR_CACHE['sfi'] = (sd.findtext('solarflux') or '—').strip()
                SOLAR_CACHE['a'] = (sd.findtext('aindex') or '—').strip()
                SOLAR_CACHE['k'] = (sd.findtext('kindex') or '—').strip()
                k_val = int(SOLAR_CACHE['k']) if SOLAR_CACHE['k'].isdigit() else 2
                SOLAR_CACHE['cond'] = 'Спокойно (хорошее КВ)' if k_val <= 2 else ('Возмущения' if k_val <= 4 else 'Магнитная буря!')
                SOLAR_CACHE['ts'] = now
    except Exception:
        pass
    return SOLAR_CACHE

from datetime import timedelta
from django.shortcuts import redirect
from .models import FieldSpot

def get_client_ip(request):
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    xri = request.META.get("HTTP_X_REAL_IP")
    if xri:
        return xri.strip()
    return request.META.get("REMOTE_ADDR", "")


SPOT_RATE = {}

@require_POST
def add_spot(request):
    import time
    ip = get_client_ip(request)
    now_ts = time.time()
    if now_ts - SPOT_RATE.get(ip, 0) < 300:
        return redirect('/')

    callsign = request.POST.get('callsign', '').strip().upper()[:25]
    rda_id = request.POST.get('rda_id', '').strip()
    freq = request.POST.get('frequency', '').strip()[:50]
    qth = request.POST.get('qth', '').strip()[:10]
    try:
        gps_lat = float(request.POST.get('gps_lat', ''))
        gps_lon = float(request.POST.get('gps_lon', ''))
    except (ValueError, TypeError):
        gps_lat, gps_lon = None, None
    comment = request.POST.get('comment', '').strip()[:200]
    hours = int(request.POST.get('hours', 3) or 3)
    hours = max(1, min(12, hours))

    if callsign and freq and (rda_id or qth):
        rda = RdaStation.objects.filter(pk=rda_id).first() if rda_id else None
        now = timezone.now()
        SPOT_RATE[ip] = now_ts
        FieldSpot.objects.create(
            callsign=callsign,
            rda=rda,
            frequency=freq,
            qth=qth,
            lat=gps_lat,
            lon=gps_lon,
            comment=comment,
            expires_at=now + timedelta(hours=hours)
        )
        loc_info = f"<b>{rda.rda_code}</b> ({rda.district_name})" if rda else ""
        if qth:
            loc_info += (f" • QTH: <code>{qth}</code>" if loc_info else f"QTH: <code>{qth}</code>")
        send_tg(
            f"📡 <b>Новый полевой спот в эфире!</b>\n"
            f"🎙 Позывной: <code>{callsign}</code>\n"
            f"📍 Локация: {loc_info}\n"
            f"📻 Частота: <b>{freq}</b>\n"
            f"💬 {comment or 'Без комментария'}",
            importance="important"
        )
    return redirect('/')

def index(request):
    cat_slug = request.GET.get('cat')
    active_cat = None
    posts_qs = Post.objects.all()
    if cat_slug:
        active_cat = get_object_or_404(Category, slug=cat_slug)
        posts_qs = posts_qs.filter(categories=active_cat)

    paginator = Paginator(posts_qs, 4)
    page_obj = paginator.get_page(request.GET.get('page'))
    stations = list(RdaStation.objects.values('rda_code', 'district_name', 'callsigns', 'lat', 'lon'))

    return render(request, 'club/index.html', {'solar': get_solar_data(), 'active_spots': FieldSpot.objects.filter(expires_at__gt=timezone.now()), 'rda_list': RdaStation.objects.all(), 
        'page_obj': page_obj,
        'pages': Page.objects.all(),
        'categories': Category.objects.all(),
        'active_cat': active_cat,
        'stations_json': json.dumps(stations, ensure_ascii=False),
        'qrz_news': get_qrz_news(),
    })

def convert_doc_to_pdf(file_path):
    import os, subprocess
    out_dir = os.path.dirname(file_path)
    base_name = os.path.splitext(os.path.basename(file_path))[0]
    pdf_path = os.path.join(out_dir, base_name + '.pdf')
    if not os.path.exists(pdf_path) or os.path.getmtime(file_path) > os.path.getmtime(pdf_path):
        subprocess.run(['libreoffice', '--headless', '--convert-to', 'pdf', '--outdir', out_dir, file_path], check=True)
    return base_name + '.pdf'

def render_xlsx_file(file_path):
    out = []
    try:
        import openpyxl
        wb = openpyxl.load_workbook(file_path, data_only=True)
        for sheet in wb.sheetnames[:3]:
            ws = wb[sheet]
            out.append('<div style="overflow-x:auto;"><table style="width:100%;border-collapse:collapse;font-size:13px;background:#fff;">')
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if not any(row): continue
                cells = []
                for cell in ws[r_idx + 1]:
                    val = cell.value if cell.value is not None else ''
                    is_bold = cell.font and cell.font.bold
                    fill_color = cell.fill.start_color.rgb if (cell.fill and cell.fill.fill_type == 'solid' and cell.fill.start_color) else ''
                    style = 'padding:6px 9px;border:1px solid #cbd5e1;text-align:left;'
                    if fill_color and len(fill_color) == 8 and fill_color != '00000000':
                        style += f'background:#{fill_color[2:]};color:#fff;font-weight:700;'
                    elif is_bold:
                        style += 'font-weight:700;background:#f8fafc;'
                    cells.append(f'<td style="{style}">{val}</td>')
                out.append(f'<tr>{"".join(cells)}</tr>')
            out.append('</table></div>')
    except Exception as e:
        out.append(f'<div style="color:#b91c1c;">Ошибка чтения таблицы: {e}</div>')
    return ''.join(out)

def build_video_embed(url):
    if not url:
        return ''
    import re
    # ВК Видео: https://vk.com или vkvideo.ru/video-123_456
    m_vk = re.search(r'video(-?\d+)_(\d+)', url)
    if ('vk.com' in url or 'vkvideo.ru' in url) and m_vk:
        oid, vid = m_vk.group(1), m_vk.group(2)
        return f'https://vk.com{oid}&id={vid}&hd=2'
    # RuTube: rutube.ru/video/<id>/
    m_rt = re.search(r'rutube\.ru/(?:video|play/embed)/([a-zA-Z0-9]+)', url)
    if m_rt:
        return f'https://rutube.ru{m_rt.group(1)}'
    return ''

def post_detail(request, pk):
    post = get_object_or_404(Post, pk=pk)
    office_html = ''
    pdf_url = ''
    if post.attachment:
        name = post.attachment.name.lower()
        if name.endswith('.pdf'):
            pdf_url = post.attachment.url
        elif name.endswith(('.doc', '.docx', '.odt', '.rtf')):
            try:
                pdf_fname = convert_doc_to_pdf(post.attachment.path)
                pdf_url = '/media/docs/' + pdf_fname
            except Exception as e:
                office_html = f'<div style="color:#b91c1c;">Ошибка конвертации документа: {e}</div>'
        elif name.endswith('.xlsx'):
            office_html = render_xlsx_file(post.attachment.path)
    return render(request, 'club/post_detail.html', {
        'post': post,
        'pages': Page.objects.all(),
        'categories': Category.objects.all(),
        'office_html': office_html,
        'pdf_url': pdf_url, 'video_embed': build_video_embed(post.video_url), 'related_posts': Post.objects.filter(categories__in=post.categories.all(), is_published=True).exclude(pk=post.pk).distinct()[:3],
    })

def page_detail(request, pk):
    page = get_object_or_404(Page, pk=pk)
    if page.category:
        qs = Post.objects.filter(categories=page.category)
        if not request.user.is_staff:
            qs = qs.filter(is_published=True, publish_at__lte=timezone.now())
        active_posts = qs.filter(is_archived=False).distinct()
        arch_posts = qs.filter(is_archived=True).distinct()

        def render_cards(items, is_arch=False):
            out = []
            for dp in items:
                ext = dp.attachment.name.split('.')[-1].upper() if dp.attachment else 'СТАТЬЯ'
                arch_tag = '<span style="background:#e2e8f0;color:#475569;font-size:11px;padding:2px 6px;border-radius:4px;margin-right:6px;">АРХИВ</span>' if is_arch else ''
                dl_btn = f'<a href="{dp.attachment.url}" download class="vote-btn" style="font-size:13px;padding:6px 10px;text-decoration:none;">⬇ Скачать</a>' if dp.attachment else ''
                sub = dp.excerpt[:180] if dp.excerpt else f'Тип материала: <b>{ext}</b>'
                out.append(f'<div style="padding:12px 14px;border:1px solid #cbd5e1;border-radius:8px;background:{"#f1f5f9" if is_arch else "#f8fafc"};display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;"><div style="flex:1;min-width:220px;"><div style="font-weight:700;color:#0f172a;font-size:15px;">{arch_tag}{dp.title}</div><div style="font-size:12px;color:#64748b;margin-top:4px;">{sub}</div></div><div style="display:flex;gap:8px;"><a href="/post/{dp.id}/" class="btn-primary" style="font-size:13px;padding:6px 12px;">Открыть →</a>{dl_btn}</div></div>')
            return '<div style="display:grid;gap:10px;margin-top:12px;">' + ''.join(out) + '</div>'

        extra = render_cards(active_posts, False) if active_posts else ''
        if arch_posts:
            extra += f'<details style="margin-top:20px;border:1px solid #cbd5e1;border-radius:8px;padding:10px 14px;background:#fff;"><summary style="cursor:pointer;font-weight:700;color:#475569;">🗄 Архивные материалы ({arch_posts.count()})</summary>' + render_cards(arch_posts, True) + '</details>'
        page.content = (page.content or '') + extra
    return render(request, 'club/page_detail.html', {'page': page, 'pages': Page.objects.all()})

def rda_map(request):
    stations = list(RdaStation.objects.values('rda_code', 'district_name', 'callsigns', 'lat', 'lon'))
    return render(request, 'club/rda_map.html', {'active_spots': FieldSpot.objects.filter(expires_at__gt=timezone.now()), 
        'stations': RdaStation.objects.all(),
        'stations_json': json.dumps(stations, ensure_ascii=False),
        'pages': Page.objects.all(),
    })

@csrf_exempt
@require_POST
def vote_post(request, pk, action):
    post = get_object_or_404(Post, pk=pk)
    if action == 'like':
        post.likes += 1
    elif action == 'dislike':
        post.dislikes += 1
    post.save()
    emoji = '👍 Интересно' if action == 'like' else '👎 Не интересно'
    send_tg(f"{emoji} — оценка новости:\n«{post.title[:80]}»\n(Итого: 👍 {post.likes} / 👎 {post.dislikes})")
    return JsonResponse({'likes': post.likes, 'dislikes': post.dislikes})
