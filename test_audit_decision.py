from unittest import TestCase
import audit_trends


class Decisions(TestCase):
    def page(self, cost=200, goals=1, term='Тест', day=15, baseline=2):
        def row(n,c,g,q):
            return {'День':f'{n:02}.10.2026','Расход, ₽':str(c),'Клики':'10',
                    'Конверсии':str(g),'Поисковый запрос':q}
        return audit_trends.render([row(1,100,baseline,'тест'),row(8,cost,goals,term),row(day,1,1,'')])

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

    def test_lower_volume(self):
        for cost in (40, 50):
            page = self.page(cost, 1)
            self.assertIn('Конверсии 2 → 1', page)
            self.assertIn('CR 20.00% → 10.00%', page)
            self.assertNotIn('сохраните настройки', page)

    def test_no_conversions_in_either_week(self):
        page = self.page(200, 0, baseline=0)
        self.assertIn('20 кликов и 300.00 ₽ расхода без конверсий', page)
        self.assertIn('CPA не определён', page)
        self.assertNotIn('сохраните настройки', page)
