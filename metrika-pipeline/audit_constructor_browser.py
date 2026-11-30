"""Non-submitting browser audit on the public Caviar site; no real customer data."""
import asyncio
import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.async_api import async_playwright

URLS={
 "landing":"https://caviar-phones.ru/constructor/",
 "iphone18":"https://caviar-phones.ru/catalog/custom-iphone/constructor/",
 "duo":"https://caviar-phones.ru/collections/zodiac/contructor/",
}
BLOCK=("google-analytics.com","googletagmanager.com","analytics.google.com","mc.yandex.ru","mc.yandex.com","metrika.yandex","top-fwz1.mail.ru","verbox","doubleclick.net","facebook.net")
OUT=Path("constructor-audit")
OUT.mkdir(exist_ok=True)

async def main():
    results=[]
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True)
        for device,view in [("desktop",{"width":1440,"height":900}),("mobile",{"width":390,"height":844})]:
            context=await browser.new_context(viewport=view,is_mobile=device=="mobile",has_touch=device=="mobile",locale="ru-RU",device_scale_factor=1)
            async def route_handler(route):
                r=route.request
                host=(urlsplit(r.url).hostname or "").lower()
                if r.method not in ("GET","HEAD","OPTIONS") or any(host==v or host.endswith("."+v) or v in host for v in BLOCK):
                    await route.abort()
                else:
                    await route.continue_()
            await context.route("**/*",route_handler)
            for label,url in URLS.items():
                page=await context.new_page()
                errors=[]
                page.on("pageerror",lambda exc:errors.append(type(exc).__name__))
                item={"device":device,"page":label}
                try:
                    t=time.monotonic()
                    resp=await page.goto(url,wait_until="domcontentloaded",timeout=45000)
                    item["status"]=resp.status if resp else None
                    item["dom_ms"]=round((time.monotonic()-t)*1000)
                    await page.wait_for_timeout(2500)
                    item["final_path"]=urlsplit(page.url).path
                    item["title"]=(await page.title())[:150]
                    item.update(await page.evaluate("""() => {
                      const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
                      const clean = s => (s || '').trim().replace(/\\s+/g,' ').slice(0,100);
                      const link = e => {try{return new URL(e.href,location.href).pathname}catch{return ''}};
                      return {h1:[...document.querySelectorAll('h1')].filter(visible).map(e=>clean(e.innerText)),
                      viewport:innerWidth, document_width:document.documentElement.scrollWidth,
                      height:document.documentElement.scrollHeight,
                      visible_ctas:[...document.querySelectorAll('a,button')].filter(e=>visible(e)&&/конструктор|bespoke|замысел|собрать|дизайн|консультац/i.test(clean(e.innerText))).slice(0,40).map(e=>({text:clean(e.innerText),path:e.tagName==='A'?link(e):'',top:Math.round(e.getBoundingClientRect().top)})),
                      frames:[...document.querySelectorAll('iframe')].filter(visible).length,
                      canvases:[...document.querySelectorAll('canvas')].filter(visible).length,
                      image_failures:[...document.images].filter(e=>e.complete&&!e.naturalWidth&&visible(e)).length};
                    }"""))
                    await page.screenshot(path=str(OUT/(device+"-"+label+".png")),full_page=True,timeout=15000)
                    if label=="landing":
                        buttons=page.get_by_role("button",name=re.compile("Обсудить Bespoke|Обсудить замысел",re.I))
                        if await buttons.count():
                            await buttons.first.click(timeout=5000)
                            await page.wait_for_timeout(1000)
                            item["modal_visible_fields"]=await page.evaluate("""() => [...document.querySelectorAll('input,textarea')].filter(e=>e.getBoundingClientRect().width>0&&e.getBoundingClientRect().height>0).map(e=>({type:e.type,placeholder:(e.placeholder||'').slice(0,80)})).slice(0,20)""")
                            await page.screenshot(path=str(OUT/(device+"-modal.png")),timeout=15000)
                        else:
                            item["modal_test"]="CTA not found by accessible button name"
                except Exception as e:
                    item["error"]=type(e).__name__
                item["js_error_count"]=len(errors)
                results.append(item)
                print(json.dumps(item,ensure_ascii=False),flush=True)
                await page.close()
            await context.close()
        await browser.close()
    (OUT/"report.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
    # Never submit forms; all POST requests and common trackers are blocked.

if __name__=="__main__":
    asyncio.run(main())
