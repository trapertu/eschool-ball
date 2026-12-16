import tempfile
import unittest
from unittest.mock import patch
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
from build import publish, seal
from eschool import parse_marks, parse_card, read_period, JournalError
import telegram_bot

class BallTests(unittest.TestCase):
    def test_cells(self):
        self.assertEqual(parse_marks("4 / 3/ 2"),[4,3,2])
        for item in ["б",".","н","у"," "]:
            self.assertEqual(parse_marks(item),[])
        with self.assertRaises(JournalError):
            parse_marks("5/6")

    def test_card(self):
        card='Название\nОпрос\nВесовой к-т\n1,35\nОценки\n4 (Учитель)'
        self.assertEqual(parse_card(card,[4]),('Опрос',1.35))
        for bad in [card.replace('1,35',''),card.replace('4 (','2 ('),'']:
            with self.assertRaises(JournalError):
                parse_card(bad,[4])

    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'out'
            publish(out,seal({'name':'test-grade-secret'},'aa'*32))
            self.assertEqual(len(list(out.iterdir())),7)
            for path in out.iterdir():
                self.assertNotIn(b'test-grade-secret',path.read_bytes())
            self.assertIn('data-journal="live"',(out/'index.html').read_text())

    def test_telegram(self):
        with patch.object(telegram_bot,'api') as api:
            api.side_effect=[True,True,[{'update_id':5,'message':{'chat':{'type':'private','id':10},'text':'/start'}}],True,[]]
            telegram_bot.configure('https://example.org/ball/')
            self.assertEqual(api.call_args_list[0].kwargs['menu_button']['web_app']['url'],'https://example.org/ball/')
            self.assertEqual(api.call_args_list[3].kwargs['chat_id'],10)
            self.assertEqual(api.call_args_list[4].kwargs['offset'],6)

    def test_synthetic_journal(self):
        # Offline fixture only. Runs without any secrets, eSchool or external network.
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv('TEST_CHROMIUM'))
            page=browser.new_page()
            page.context.set_offline(True)
            page.set_content("""<button id="period">1 полугодие</button>
              <button onclick="document.getElementById('period').textContent='2 четверть';document.querySelector('table').outerHTML=document.querySelector('table').outerHTML;this.remove()" hidden>2 четверть</button>
              <table><tr><th onclick="document.getElementById('card').hidden=true">Учебный предмет</th><th>07.11<br>пт</th><th>08.11<br>сб</th></tr>
              <tr><th><table><tr><td>Математика<br>9</td><td>7</td><td>3.67</td></tr></table></th>
              <td><div class="cell-mark">б</div><div class="cell-mark">5</div></td>
              <td><div class="cell-mark">2/4</div></td></tr></table>
              <div id="card" hidden><div>Информация о работе</div><div><div><div>Название</div><div>Опрос</div></div><div><div>Весовой к-т</div><div>1.75</div></div></div>
              <div>Оценки</div><div id="scores"></div></div>
              <script>document.getElementById('period').onclick=e=>e.target.nextElementSibling.hidden=false;
              document.addEventListener('click', e=>{if(e.target.classList.contains('cell-mark')){
                document.getElementById('card').hidden=false;
                document.getElementById('scores').innerText=e.target.innerText.split('/').map(x=>x+' (учитель)').join('\\n')
              }})</script>""")
            result=read_period(page,'2 четверть')
            self.assertEqual([x['value'] for x in result['subjects'][0]['marks']],[5,2,4])
            self.assertEqual(result['subjects'][0]['marks'][1]['weight'],1.75)
            browser.close()
