from unittest import TestCase
import audit_trends


class Decisions(TestCase):
    def page(self, cost=200, goals=1, term='Тест', day=15):
        def row(n,c,g,q):
            return {'День':f'{n:02}.10.2026','Расход, ₽':str(c),'Клики':'10',
                    'Конверсии':str(g),'Поисковый запрос':q}
        return audit_trends.render([row(1,100,2,'тест'),row(8,cost,goals,term),row(day,1,1,'')])

    def test_both(self):
        page = self.page()
        for text in ('Клик дороже','CR снизился','с кликами — 1','CPA 50.00','CPA 200.00'):
            self.assertIn(text,page)

    def test_zero(self):
        page = self.page(100,0,'')
        self.assertIn('Нет общих',page)
        self.assertNotIn('Клик дороже',page)

    def test_price(self):
        self.assertNotIn('CR снизился',self.page(200,2))

    def test_hold(self):
        self.assertIn('сохраните настройки',self.page(100,2))

    def test_partial(self):
        self.assertNotIn('Клик дороже',self.page(day=12))
