import os
from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("TEST_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

def check_page(page, path, label):
    errors, bad_resp = [], []
    page.on("pageerror", lambda err: errors.append(f"JS Error: {err}"))
    page.on("console", lambda msg: errors.append(f"Console Error: {msg.text}") if msg.type == "error" else None)
    page.on("response", lambda r: bad_resp.append(f"{r.status} {r.url}") if r.status >= 400 and "favicon" not in r.url else None)

    resp = page.goto(BASE_URL + path, wait_until="networkidle", timeout=20000)
    assert resp and resp.status == 200, f"[{label}] HTTP {resp.status if resp else 'NO_RESP'} на {path}"

    overflow = page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2")
    assert not overflow, f"[{label}] Горизонтальный скролл на {path}"

    broken_imgs = page.evaluate("""() => Array.from(document.querySelectorAll('img')).filter(i => i.id !== 'lbImg' && i.getAttribute('src') && (!i.complete || i.naturalWidth === 0)).map(i => i.src)""")
    assert not broken_imgs, f"[{label}] Битые картинки на {path}: {broken_imgs}"
    assert not errors, f"[{label}] Ошибки JS на {path}: {errors}"
    assert not bad_resp, f"[{label}] Битые ресурсы на {path}: {bad_resp}"
    print(f"OK [{label}] {path}")

def test_gallery_lightbox(page):
    candidate_paths = ["/"]
    links = page.evaluate("""() => Array.from(document.querySelectorAll('a[href^="/page/"], a[href^="/post/"]')).map(a => a.getAttribute('href'))""")
    for href in dict.fromkeys(links):
        if href not in candidate_paths:
            candidate_paths.append(href)

    for path in candidate_paths:
        page.goto(BASE_URL + path, wait_until="networkidle", timeout=20000)
        imgs = page.locator('img[onclick*="openLb"]:visible')
        count = imgs.count()
        if count >= 1:
            imgs.first.click()
            page.wait_for_selector("#lbModal", state="visible", timeout=5000)
            lb_src_1 = page.locator("#lbImg").get_attribute("src")
            cap_1 = page.locator("#lbCap").inner_text()
            assert lb_src_1 and "Фото 1 из" in cap_1, f"Сбой открытия лайтбокса: {cap_1}"

            page.locator("#lbImg").dblclick()
            page.wait_for_timeout(200)
            transform = page.locator("#lbImg").evaluate("el => el.style.transform")
            assert "scale(2.5)" in transform, f"Не сработал зум: {transform}"

            if count >= 2:
                page.locator('#lbModal button[onclick="stepLb(1)"]').click()
                page.wait_for_timeout(200)
                assert "Фото 2 из" in page.locator("#lbCap").inner_text(), "Не сработало листание вперёд"
                page.keyboard.press("ArrowLeft")
                page.wait_for_timeout(200)
                assert "Фото 1 из" in page.locator("#lbCap").inner_text(), "Не сработало листание назад"

            page.keyboard.press("Escape")
            page.wait_for_selector("#lbModal", state="hidden", timeout=5000)
            print(f"OK [Lightbox & Gallery Flip] проверено на {path} (фото: {count})")
            return

    page.goto(BASE_URL + "/", wait_until="networkidle")
    page.evaluate("openLb('/static/test.png')")
    page.wait_for_selector("#lbModal", state="visible", timeout=3000)
    page.keyboard.press("Escape")
    page.wait_for_selector("#lbModal", state="hidden", timeout=3000)
    print("OK [Lightbox] проверено открытие/закрытие модального окна")

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        ctx_desk = browser.new_context(viewport={"width": 1280, "height": 800})
        page = ctx_desk.new_page()
        for path in ["/", "/map/"]:
            check_page(page, path, "Desktop")
        sub_links = page.evaluate("""() => Array.from(document.querySelectorAll('a[href^="/page/"], a[href^="/post/"]')).slice(0, 6).map(a => a.getAttribute('href'))""")
        for href in dict.fromkeys(sub_links):
            check_page(page, href, "Desktop")
        test_gallery_lightbox(page)
        ctx_desk.close()

        ctx_mob = browser.new_context(viewport={"width": 375, "height": 812}, is_mobile=True)
        mpage = ctx_mob.new_page()
        for path in ["/", "/map/"]:
            check_page(mpage, path, "Mobile-375")
        ctx_mob.close()
        browser.close()
    print("ALL E2E BROWSER TESTS PASSED!")

if __name__ == "__main__":
    main()
