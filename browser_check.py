from pathlib import Path
from playwright.sync_api import sync_playwright

def run():
    root=Path("results").resolve()
    screenshots=root/"screenshots"
    screenshots.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser=p.chromium.launch()
        for name,width,height in [("desktop",1440,1000),("mobile",390,844)]:
            page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
            errors=[]
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto((root/"report.html").as_uri())
            assert page.locator(".stat strong").all_text_contents()==["12","4","7","1"]
            for view in ("overview","ledger","inventory"):
                page.click(f'button[data-view="{view}"]')
                assert page.locator("#view tbody tr").count()>0
                if view=="ledger":
                    page.click("#next")
                    assert page.locator("#pageInfo").inner_text()=="7–12 of 12"
                    page.click("#prev")
                    page.select_option("#status","rejected")
                    assert page.locator("#pageInfo").inner_text()=="1–6 of 7"
                    page.select_option("#row","7")
                    assert "duplicate sku" in page.locator(".status").inner_text()
                    assert page.locator(".submitted").inner_text().find("1300")>=0
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),(name,view)
                page.screenshot(path=str(screenshots/f"{name}-{view}.jpg"),type="jpeg",quality=78,full_page=True)
            assert page.locator(".stat strong").all_text_contents()==["20","8","10","2"]
            assert page.locator("#batch").is_disabled()
            page.click('button[data-view="overview"]')
            page.select_option("#batch","1")
            assert page.locator(".stat strong").all_text_contents()==["8","4","3","1"]
            assert not errors,errors
            page.close()
        browser.close()

if __name__=="__main__":
    run()
