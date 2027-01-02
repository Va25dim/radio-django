import json
import threading
import traceback
import urllib.request
from .tg_notify import send_tg

BOT_SIGNS = ('bot', 'crawler', 'spider', 'curl', 'wget', 'python', 'uptime', 'yandex', 'googlebot')

def get_client_ip(request):
    for header in ('HTTP_CF_CONNECTING_IP', 'HTTP_X_REAL_IP', 'HTTP_X_FORWARDED_FOR'):
        val = request.META.get(header, '')
        if val:
            for ip in val.split(','):
                ip = ip.strip()
                if ip and not ip.startswith(('127.', '::1')):
                    return ip
    return request.META.get('REMOTE_ADDR') or 'unknown'

def get_geo_info(ip):
    if ip == 'unknown' or ip.startswith(('10.', '192.168.', '172.16.', '172.17.', '172.18.', '172.19.', '172.2', '172.30.', '172.31.', '127.')):
        return 'Локальная сеть'
    try:
        req = urllib.request.Request(f"https://ipwho.is{ip}?lang=ru", headers={'User-Agent': 'PortalMonitor/1.0'})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            if data.get('success'):
                loc = ", ".join(filter(None, [data.get('country'), data.get('city')]))
                conn = data.get('connection') or {}
                prov = conn.get('isp') or conn.get('org') or ''
                return " | ".join(filter(None, [loc, prov])) or 'Не определено'
    except Exception:
        pass
    try:
        req = urllib.request.Request(f"https://ipinfo.io{ip}/json", headers={'User-Agent': 'PortalMonitor/1.0'})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            loc = ", ".join(filter(None, [data.get('country'), data.get('city')]))
            prov = data.get('org') or ''
            return " | ".join(filter(None, [loc, prov])) or 'Не определено'
    except Exception:
        pass
    return 'Не определено'

def notify_visit_async(ip, path, short_ua):
    geo = get_geo_info(ip)
    send_tg(
        f"👀 <b>Посетитель на радиопортале</b>\n"
        f"🌐 IP: <code>{ip}</code>\n"
        f"📍 Гео/Провайдер: <i>{geo}</i>\n"
        f"📄 Страница: <code>{path}</code>\n"
        f"📱 Устройство: <i>{short_ua}</i>",
        importance="important",
        dedup_key=f"radio_visit_{ip}"
    )

class PortalMonitorMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if not path.startswith(('/admin/', '/static/', '/media/', '/vote/', '/favicon')):
            ua = request.META.get('HTTP_USER_AGENT', '')
            if not any(b in ua.lower() for b in BOT_SIGNS):
                ip = get_client_ip(request)
                short_ua = ua[:75] + ('...' if len(ua) > 75 else '')
                threading.Thread(target=notify_visit_async, args=(ip, path, short_ua), daemon=True).start()
        return self.get_response(request)

    def process_exception(self, request, exception):
        ip = get_client_ip(request)
        err = traceback.format_exc().splitlines()[-1]
        send_tg(
            f"🔥 <b>Ошибка 500 на радиопортале!</b>\n"
            f"📄 URL: <code>{request.path}</code> | IP: <code>{ip}</code>\n"
            f"⚠️ <code>{err[:200]}</code>",
            importance="important"
        )
        return None
