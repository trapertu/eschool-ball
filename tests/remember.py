"""Isolated UI test with synthetic grades. No API, secrets or Telegram access."""
from pathlib import Path
import tempfile,sys,shutil
sys.path.insert(0,str(Path.cwd()))
from build import publish,seal
from playwright.sync_api import sync_playwright
from datetime import datetime, timezone, timedelta
K='ad'*32
def payload(key,minute=0):
    return seal({'updated':(datetime.now(timezone.utc)+timedelta(minutes=minute)).isoformat(),'periods':[{'label':'2 четверть','subjects':[{'name':'История','marks':[{'kind':'Тест','weight':1.75,'value':5 if minute else 3,'date':'15.12'}]}]}]},key)
with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    folder=Path(tmp)/'data'
    publish(folder,payload(K))
    def fixture(route):
        path=folder/(route.request.url.split('?')[0].split('/')[-1] or 'index.html')
        if not path.is_file():return route.abort()
        route.fulfill(path=path)
    def launch():
        browser=pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),executable_path=shutil.which('google-chrome') or shutil.which('chromium'),viewport={'width':375,'height':750})
        browser.route('**/*',fixture)
        page=browser.pages[0]
        page.on('pageerror',lambda e: print('Page error',e))
        page.set_default_timeout(9000)
        page.goto('https://localhost/ball/')
        return browser,page
    def login(k,save=True):
        page.get_by_label('Ключ оценок').fill(k)
        if save:page.locator('input[type=checkbox]').check()
        page.get_by_text('Открыть оценки',exact=True).click()
    browser,page=launch()
    login('00'*32)
    page.locator('#message [role=alert]').wait_for()
    page.reload()
    login(K)
    page.locator('#board').wait_for()
    assert page.locator('#now').text_content()=='3,00'
    browser.close()
    browser,page=launch()
    page.locator('#board').wait_for()
    assert page.locator('#now').text_content()=='3,00'
    print('Persistent profile auto-unlock OK')
    page.locator('#reload').click()
    page.get_by_text('Свежей выгрузки пока нет').wait_for()
    page.locator('#dismiss').click()
    (folder/'journal.enc').write_bytes(payload(K,1))
    page.locator('#reload').click()
    page.locator('#now').filter(has_text='5,00').wait_for(state='attached')
    print('New snapshot OK')
    page.locator('#status').click()
    page.get_by_text('Забыть ключ и выйти').click()
    page.locator('input[type=password]').wait_for()
    page.reload()
    login(K,False)
    page.locator('#board').wait_for()
    page.reload()
    page.locator('input[type=password]').wait_for()
    print('Forget and opt out OK')
    login(K)
    page.locator('#board').wait_for()
    (folder/'journal.enc').write_bytes(payload('ab'*32))
    page.reload()
    page.get_by_text('Сохранённый ключ не подошёл',exact=False).wait_for()
    login('ab'*32)
    page.locator('#board').wait_for()
    print('Key change OK')
    browser.close()
