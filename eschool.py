"""Read the student's own visible eSchool grade table and work cards."""
import re
import traceback
from datetime import datetime, timezone
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

LOGIN = 'https://app.eschool.center/Login'
PERIOD = re.compile(r'^[1-4]\s+(?:четверть|полугодие|триместр)$', re.I)
QUARTER = re.compile(r'^[1-4]\s+четверть$', re.I)
WEIGHT = re.compile(r'^Весовой\s+к-т$', re.I)


class JournalError(Exception):
    """Only non-sensitive fixed error messages are exposed in CI."""


def parse_marks(text):
    text = re.sub(r'\s+', '', text)
    if not re.search(r'\d', text):
        return []
    if not re.fullmatch(r'[1-5](?:/[1-5])*', text):
        raise JournalError('Неизвестный формат оценки в таблице.')
    return [int(x) for x in text.split('/')]


def parse_card(text, expected):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    idx = next((i for i, line in enumerate(lines) if WEIGHT.fullmatch(line)), None)
    if idx is None or idx + 1 >= len(lines):
        raise JournalError('Не найден вес работы.')
    val = lines[idx + 1].replace(',', '.')
    if not re.fullmatch(r'\d+(?:\.\d+)?', val) or not 0 < float(val) <= 1000:
        raise JournalError('eSchool вернул неподдерживаемый коэффициент.')
    kind = lines[idx-1] if idx and 'Название' in lines[:idx] else 'Работа'
    if 'Оценки' in lines:
        seen = []
        for line in lines[lines.index('Оценки')+1:]:
            if line.startswith('Информация об уроке'):
                break
            match = re.match(r'^([1-5])(?:\s*\(|$)', line)
            if match:
                seen.append(int(match[1]))
        if seen and sorted(seen) != sorted(expected):
            raise JournalError('Оценки карточки и таблицы не совпали.')
    return kind[:80], float(val)


# Extract only the subject, summary, visible marks and dates, never teacher names.
TABLE = r"""() => {
 const tables=[...document.querySelectorAll('table')].filter(t=>
    t.rows.length>1 && t.offsetWidth && t.rows[0].innerText.includes('Учебный предмет'));
 const table=tables.sort((a,b)=>b.rows[0].cells.length-a.rows[0].cells.length)[0];
 if(!table)return [];
 const header=table.rows[0];
 const all=[...document.querySelectorAll('.cell-mark')];
 const rows=[];
 for(const row of [...table.rows].slice(1)){
   const h=row.cells[0];
   if(!h||!h.querySelector('table')||!row.offsetWidth)continue;
   const cols=h.querySelector('table').rows[0].cells;
   const name=cols[0].innerText.trim().split('\n')[0].trim();
   if(!name)continue;
   const cells=[];
   for(const c of [...row.cells].slice(1)){
     const date=header.cells[c.cellIndex]?.innerText.match(/\d\d\.\d\d/)?.[0];
     for(const m of c.querySelectorAll('.cell-mark')){
       if(m.getClientRects().length&&/\d/.test(m.innerText))
         cells.push({date,text:m.innerText,index:all.indexOf(m)});
     }
   }
   rows.push({name,reported:cols[2]?.innerText.trim()||'',cells});
 }
 return rows;
}"""


def dismiss_notice(page):
    # The optional duplicate-email notice must not change any profile settings.
    # The message is split across several inline elements, including the email address.
    buttons = page.get_by_role('button', name=re.compile('Закрыть')).filter(visible=True)
    for button in reversed(buttons.all()):
        if button.evaluate("""e=>{
            let r=e.getBoundingClientRect();
            const top=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
            return (top && e.contains(top)) || e.closest('.modal.in,.modal.show,[role=dialog]')!==null;
        }"""):
            button.click(timeout=6500)
            page.wait_for_timeout(450)
            return True
    return False


def select_period(page, label):
    menu = page.get_by_role('button', name=PERIOD).first
    menu.wait_for(timeout=20000)
    if menu.inner_text().strip() != label:
        previous = page.locator('.cell-mark').first.element_handle(timeout=5000) if page.locator('.cell-mark').count() else None
        menu.click()
        option = page.get_by_text(label, exact=True).filter(visible=True).last
        if not option.count():
            raise JournalError('В дневнике не найдена выбранная четверть.')
        option.click(timeout=5000)
        if previous:
            try:
                page.wait_for_function('e => !e.isConnected', arg=previous, timeout=6000)
            except Exception:
                # A view that retained the old table might still show a half-year.
                raise JournalError('Таблица не обновилась после переключения периода.') from None
    page.get_by_role('button', name=label, exact=True).first.wait_for(timeout=15000)
    page.wait_for_function("() => Array.from(document.querySelectorAll('table')).some(t=>t.rows.length>1 && t.offsetWidth && t.rows[0].innerText.includes('Учебный предмет'))", timeout=25000)
    page.wait_for_timeout(650)


def read_card(page, cell, values):
    m = page.locator('.cell-mark').nth(cell['index'])
    if parse_marks(m.inner_text()) != values:
        raise JournalError('Изменился порядок оценок.')
    # Center both axes so sticky columns cannot swallow the click.
    m.evaluate("e=>e.scrollIntoView({block:'center',inline:'center',behavior:'instant'})")
    m.click(timeout=7000)
    label = page.get_by_text(WEIGHT).filter(visible=True).last
    try:
        label.wait_for(timeout=6000)
    except Exception:
        if page.get_by_text(re.compile(r'Информация о работе', re.I)).filter(visible=True).count():
            raise JournalError('Карточка открылась без поля веса.') from None
        raise
    text = label.evaluate("""e=>{
      let p=e.parentElement.parentElement.parentElement, base=p;
      for(let i=0;i<6 && p && p!==document.body;i++,p=p.parentElement){
        if(p.innerText.includes('Информация о работе') && p.innerText.includes('Оценки')
           && p.innerText.length<3500)return p.innerText;
      }
      return base.innerText;
    }""")
    kind, weight = parse_card(text, values)
    # Click the neutral heading. The sticky table header may be covered by the popup.
    heading = page.get_by_text('Оценки за период', exact=True).filter(visible=True).last
    if heading.count() and heading.evaluate("e=>!e.closest('a,button')"):
        heading.click(timeout=3500)
    else:
        page.get_by_text('Учебный предмет', exact=True).first.click(timeout=3500)
    if label.count():
        page.mouse.move(1,1)
        label.wait_for(state='hidden', timeout=3500)
    return kind, weight


def read_period(page, label):
    select_period(page, label)
    print('Период загружен.', flush=True)
    rows = page.evaluate(TABLE)
    if not rows:
        raise JournalError('Не распознана таблица оценок.')
    subjects = []
    verified = False
    for row in rows:
        marks = []
        for cell in row['cells']:
            if not cell.get('date'):
                raise JournalError('Не найдена дата урока.')
            values = parse_marks(cell['text'])
            kind, weight = read_card(page, cell, values)
            if not verified:
                print('Первая карточка проверена.', flush=True)
                verified = True
            marks.extend(dict(value=v, weight=weight, kind=kind, date=cell['date']) for v in values)
        reported = row['reported'].replace(',', '.')
        if re.fullmatch(r'[1-5](?:\.\d+)?', reported):
            if not marks:
                raise JournalError('В таблице есть балл без доступных оценок.')
            calc = sum(m['value']*m['weight'] for m in marks) / sum(m['weight'] for m in marks)
            if abs(calc - float(reported)) > 0.010001:
                raise JournalError('Средний балл не совпал с eSchool. Старая выгрузка сохранена.')
        subjects.append(dict(name=row['name'], marks=marks))
    return dict(label=label, subjects=subjects)


def _collect(login, password, quarters, *, executable=None):
    if not quarters or not all(q in (1, 2, 3, 4) for q in quarters):
        raise JournalError('QUARTERS должен содержать номера четвертей от 1 до 4.')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=executable)
        page = browser.new_page(viewport={'width': 1800, 'height': 1050}, locale='ru-RU')
        page.set_default_timeout(12000)
        def resource_failed(req):
            if req.resource_type in ('script','document','stylesheet'):
                message = req.failure or ''
                code = next((x for x in ('ERR_CONNECTION_RESET','ERR_TIMED_OUT','ERR_CONNECTION_CLOSED','ERR_FAILED','ERR_NAME_NOT_RESOLVED','ERR_ABORTED') if x in message),'other')
                print('PHASE asset unavailable', req.resource_type, code, flush=True)
        page.on('requestfailed',resource_failed)
        def http_error(res):
            if res.request.resource_type in ('script','document','stylesheet') and res.status>=400:
                print('PHASE HTTP',res.request.resource_type,res.status,flush=True)
        page.on('response',http_error)
        # Retry an idempotent navigation only. Never resend credentials.
        for attempt in range(2):
            try:
                response = page.goto(LOGIN, wait_until='commit', timeout=32000)
                break
            except Exception:
                if attempt:
                    raise
                print('Страница входа не ответила. Повторяю загрузку без учётных данных.',flush=True)
                page.wait_for_timeout(3000)
        if response and response.status >= 400:
            raise JournalError(f'Страница входа eSchool вернула HTTP {response.status}.')
        print('Страница входа ответила.', flush=True)
        # Some deployments render the form only after the client has initialized.
        user = page.locator('input#inputLogin, input[name="username"], input[autocomplete="username"]').filter(visible=True).first
        secret = page.locator('input#inputPassword, input[name="inputPassword"], input[type="password"]').filter(visible=True).first
        try:
            user.wait_for(timeout=45000)
            secret.wait_for(timeout=12000)
        except Exception:
            state = page.evaluate("""() => {
              const t=document.body?.innerText || '';
              if (/captcha|капч|не робот|проверка браузера|проверяем ваш браузер|checking your browser|challenge|verify you are human/i.test(t)) return 'verification';
              if (/blocked|заблокирован|access denied|доступ ограничен|запрещен|доступ запрещён/i.test(t)) return 'denied';
              if (/технически[ех] работ|maintenance/i.test(t)) return 'maintenance';
              if (document.querySelector('input')) return 'other form';
              if (document.querySelector('iframe')) return 'external frame';
              if (t.trim().length===0) return 'blank page';
              if (/eschool|Электронная школа/i.test(t)) return 'school landing page';
              return 'unrecognized page'
            }""")
            raise JournalError(f'STEPFAIL login form: {state}, document {page.evaluate("document.readyState")}') from None
        url = urlsplit(page.url)
        if (url.scheme, url.netloc, url.path.lower().rstrip('/')) != ('https','app.eschool.center','/login'):
            raise JournalError('Страница входа eSchool изменилась.')
        user.fill(login)
        secret.fill(password)
        page.locator('#btn-login').click()
        try:
            page.wait_for_url('https://app.eschool.center/Private/**', timeout=35000)
        except Exception:
            raise JournalError('Вход не подтверждён. Проверь секреты и способ входа eSchool.') from None
        print('Вход подтверждён.', flush=True)
        page.wait_for_timeout(2000)
        if dismiss_notice(page):
            print('Уведомление закрыто.',flush=True)
        if '/Private/studentMarks' not in page.url:
            link = page.get_by_role('link', name='Оценки за период', exact=True).first
            link.wait_for(timeout=20000)
            # Use the journal's own same-origin link for the read-only grade view.
            dest = link.evaluate("a=>a.href")
            route=urlsplit(dest)
            if (route.scheme,route.netloc,route.path) != ('https','app.eschool.center','/Private/studentMarks'):
                raise JournalError('Адрес журнала изменился.')
            page.goto(dest, wait_until='domcontentloaded', timeout=45000)
        page.get_by_role('button', name=PERIOD).first.wait_for(timeout=25000)
        page.wait_for_timeout(1200)
        dismiss_notice(page)
        periods = [read_period(page, f'{q} четверть') for q in sorted(set(quarters))]
        browser.close()
    return dict(periods=periods, updated=datetime.now(timezone.utc).isoformat())

def collect(login, password, quarters, *, executable=None):
    """Report only fixed operation names and local line numbers in public CI."""
    try:
        return _collect(login, password, quarters, executable=executable)
    except JournalError:
        raise
    except Exception as exc:
        frames = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename == __file__]
        location = ', '.join(f'{f.name}:{f.lineno}' for f in frames)
        cause = next((name for name in ('ERR_CONNECTION_RESET', 'ERR_CERT_AUTHORITY_INVALID',
            'ERR_TIMED_OUT', 'ERR_NAME_NOT_RESOLVED', 'ERR_CONNECTION_CLOSED',
            'ERR_CONNECTION_REFUSED', 'ERR_CERT_DATE_INVALID', 'intercepts pointer events',
            'strict mode violation', 'not visible', 'Timeout') if name in str(exc)), 'unknown')
        raise JournalError(f'STEPFAIL {location} {type(exc).__name__} {cause}') from None
