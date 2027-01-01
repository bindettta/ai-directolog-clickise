from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory
from owner_sales import EXAMPLE,save,page

class Patterns(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def transfer(self,i,niche='Бани',gain=1000,state='applied',closed=True):
        project=f'client{i}'
        for j in range(3):
            start=f'2025-01-{j*7+1:02}'
            end=f'2025-01-{j*7+7:02}'
            for k,channel in enumerate(('РСЯ','Поиск')):
                v=dict(EXAMPLE,handled=40,margin=15000 if k else 3000)
                if j==2:
                    v['spent']+=500 if k else -500
                    if k:v['margin']+=gain
                save(self.root,dict({key:str(value) for key,value in v.items()},project=project,campaign=channel,
                     channel=channel,niche=niche,start=start,end=end,closed='yes' if closed or j<2 else ''))
            if j==1:
                f=dict(project=project,start=start,end=end,source='РСЯ',target='Поиск',floor='0',room='500')
                page(dict(f,action='budget'),self.root)
                page(dict(f,action='decision',id=str(i),state=state),self.root)
        return page(dict(project=project,action='budget',start=start,end=end),self.root).decode()

    def test_isolation(self):
        self.transfer(1,'Мебель')
        self.transfer(2,state='skipped')
        self.transfer(3,closed=False)
        text=self.transfer(4,'  БАНИ ')
        self.assertIn('Переносов — 1, проектов — 1',text)
        self.assertIn('Медиана +41.67',text)
        self.assertIn('Мало наблюдений',text)
        self.assertNotIn('client3',text)

    def test_direction(self):
        for i in range(1,6):
            text=self.transfer(i,gain=-500 if i<5 else 50000)
        self.assertIn('Чаще наблюдалось ухудшение',text)
        self.assertIn('Медиана -20.83',text)
