"""Generate an Excel / Google Sheets compatible monthly client report."""
import datetime as dt
import xlsxwriter

def build(path, rows=()):
    w=xlsxwriter.Workbook(path, {'strings_to_urls':False})
    def fmt(bg,fg='#ffffff',**kw):
        return w.add_format(dict(bg_color=bg,font_color=fg,valign='vcenter',**kw))
    title=fmt('#24182D',bold=True,font_size=15)
    head=fmt('#77395B',bold=True,text_wrap=True)
    note=fmt('#F6F3F0','#352A38',text_wrap=True)
    date=fmt('#FFEBDD','#763A21',num_format='dd.mm.yyyy')
    inp=fmt('#FFEBDD','#763A21',text_wrap=True)
    money=fmt('#FFFFFF','#281D30',num_format='#,##0.00')
    names=['Сводка','Дни','Недели','Месяцы','Кампании','Цели','Гипотезы','Журнал']
    pages=[w.add_worksheet(n) for n in names]
    summary,days,weeks,months,camps,goals,tests,log=pages
    def layout(sh,label,guide,cols,widths):
        sh.hide_gridlines(2)
        sh.freeze_panes(4,1)
        sh.set_default_row(23)
        sh.set_row(0,34)
        sh.set_row(1,38)
        sh.set_row(3,36)
        sh.merge_range(0,0,0,len(cols)-1,label,title)
        sh.merge_range(1,0,1,len(cols)-1,guide,note)
        sh.write_row(3,0,cols,head)
        for i,k in enumerate(widths):sh.set_column(i,i,k,inp if sh != summary else None)
        sh.set_landscape()
        sh.fit_to_pages(1,0)
    layout(days,'01   /   Дневная статистика · ₽','Одна строка на дату и кампанию. Только уникальные заявки без дублей. Пусто = нет данных, 0 = подтверждённый ноль. Одинаковая база НДС.', ['Дата','Кампания','Расход','Клики','Заявки','Целевые заявки','Продажи','Выручка','Отказы'],[17,30,16,12,12,15,12,17,12])
    days.set_column(0,0,17,date)
    days.autofilter('A4:I2004')
    layout(summary,'Результаты рекламы','Введите на листе «Дни» статистику, на «Кампании» — названия, на «Цели» — достижения. Персиковые поля для ввода. Примеры ниже не являются данными клиента.', ['Месяц • любая дата','Бюджет, ₽','План заявок','План CPL, ₽','Проект','Данные на','Источник','Статус'],[24,17,17,17,22,17,20,20])
    for col in (1,2,3,5,6,7): summary.write_blank(4,col,None,inp)
    summary.write_datetime('A5',dt.datetime(2026,12,1),date)
    summary.write('E5','Шаблон',inp)
    summary.write_row('A7',['Показатель','Этот месяц','Предыдущий','Изменение, %','План','Факт − план','Единица',''],head)
    metrics=['Расход','Клики','Заявки','CPL','Целевые заявки','Цена целевой заявки','Продажи','Стоимость продажи','Выручка','ДРР, %','Отказы','CPC']
    for i,(name,col) in enumerate(zip(metrics,'CDEFGHIJKLMN'),8):
        summary.write('A'+str(i),name,note)
        for c,r in [('B',16),('C',15)]:
            summary.write_formula(f'{c}{i}',f'=IF(ISNUMBER(Месяцы!{col}{r}),Месяцы!{col}{r},"")',money,'')
        summary.write_formula(f'D{i}',f'=IF(AND(ISNUMBER(B{i}),C{i}>0,ISNUMBER(C{i})),(B{i}/C{i}-1)*100,"")',money,'')
        summary.write(f'G{i}','шт.' if col in 'DEGIM' else '%' if col=='L' else '₽',note)
    for i,c in [(8,'B'),(10,'C'),(11,'D')]:
        summary.write_formula(f'E{i}',f'=IF(ISNUMBER({c}5),{c}5,"")',money,'')
        summary.write_formula(f'F{i}',f'=IF(COUNT(B{i},E{i})=2,B{i}-E{i},"")',money,'')
    for i,k in enumerate(['Что изменили','Что получилось','Что не сработало','Что проверяем','План и срок','Вопрос клиенту'],21):
        summary.write(f'A{i}',k,head)
        summary.merge_range(f'B{i}:H{i}','',inp)
        summary.set_row(i-1,36)
    summary.merge_range('A28:H28','Контрольный пример Влада · 48 000 ₽ / 60 заявок = 800 ₽. Из них 30 целевых по 1 600 ₽ и 12 продаж по 4 000 ₽.',note)
    start='DATE(YEAR(Сводка!A5),MONTH(Сводка!A5),1)'
    end='EOMONTH(Сводка!A5,0)'
    for sh,last in [(weeks,10),(months,16),(camps,54)]:
        iscamp=sh==camps
        layout(sh,sh.name+'   /   Динамика и стоимость', 'Укажите точные названия кампаний с листа «Дни». Выбранный месяц.' if iscamp else 'Недели пн–вс в границах месяца. При неполных данных показатель пуст. Суммы в рублях. Без результатов стоимость не определена.', (['Кампания','Месяц'] if iscamp else ['С','По'])+metrics,[28 if iscamp else 16,16]+[16]*12)
        for i in range(5,last+1):
            def write(col,formula,style=money):
                sh.write_formula(f'{col}{i}','='+formula,style,'')
            if iscamp:write('B',start,date)
            elif sh==months:
                write('A',f'EDATE({start},{i-16})',date)
                write('B',f'EOMONTH(A{i},0)',date)
            else:
                write('A',start if i==5 else f'IF(OR(B{i-1}="",B{i-1}>={end}),"",B{i-1}+1)',date)
                write('B',f'IF(A{i}="","",MIN({end},A{i}+7-WEEKDAY(A{i},2)))',date)
            d='Дни!$A$5:$A$2004'
            cond=f'{d},">="&'+(start if iscamp else f'A{i}')+f',{d},"<="&'+(end if iscamp else f'B{i}')
            if iscamp:cond+=f',Дни!$B$5:$B$2004,A{i}'
            for col,src in zip('CDEGIKM','CDEFGHI'):
                rng=f'Дни!${src}$5:${src}$2004'
                write(col,f'IF(OR(A{i}="",COUNTIFS({cond})=0,COUNTIFS({cond},{rng},"")>0),"",SUMIFS({rng},{cond}))')
            for col,den in zip('FHJLN','EGIKD'):
                write(col,f'IF(AND(COUNT(C{i},{den}{i})=2,{den}{i}>0),C{i}/{den}{i}'+('*100' if col=='L' else '')+',"")')
    weeks.write('A12','Ср. полных недель',head)
    weeks.set_row(11,38)
    for i in range(5,11):
        weeks.write_formula(f'O{i}',f'=IF(AND(ISNUMBER(A{i}),B{i}-A{i}=6),1,0)',money,0)
    weeks.write('O4','Полная неделя',head)
    weeks.set_column('O:O',17)
    for c in 'FHJ':
        weeks.write_formula(c+'12',f'=IFERROR(AVERAGEIF(O5:O10,1,{c}5:{c}10),"")',money,'')
    weeks.merge_range('A14:N14','Среднее только по полным календарным неделям с рассчитанной стоимостью. Итог месяца на «Сводке» считается по суммам. Проверьте полноту выгрузки.',note)
    layout(goals,'Цели   /   CPA по действиям','Одна строка на цель и период. Расход того же среза. Не суммируйте расходы между целями. Достижения целей могут пересекаться.', ['С','По','Кампания','ID цели','Цель','Расход','Достижения','CPA, ₽'],[15,15,24,16,30,16,16,16])
    goals.set_column('A:B',15,date)
    for i in range(5,505):goals.write_formula(f'H{i}',f'=IF(AND(COUNT(F{i}:G{i})=2,G{i}>0),F{i}/G{i},"")',money,'')
    goals.autofilter('A4:H504')
    for sh,cols in [(tests,['Старт','Кампания','Гипотеза','Метрика','До','После','Решение','Дата проверки']),(log,['Дата','Кампания','Что изменили','Зачем','Результат','Следующий шаг','Ответственный','Срок'])]:
        layout(sh,sh.name+'   /   Работа за период','Используйте только обезличенные данные. Отделяйте наблюдения от предположений.',cols,[16,24,35,23,20,25,24,18])
        sh.set_column('A:A',16,date)
        sh.set_column('H:H',18,date)
        sh.autofilter('A4:H504')
    chart=w.add_chart({'type':'line'})
    chart.add_series({'name':'CPL, ₽','categories':'=Месяцы!$A$5:$A$16','values':'=Месяцы!$F$5:$F$16','line':{'color':'#77395B','width':3}})
    chart.set_title({'name':'Стоимость заявки за 12 месяцев'})
    chart.set_legend({'none':True})
    chart.set_x_axis({'num_format':'mmm yy'})
    summary.insert_chart('A30',chart)
    if rows:
        summary.write_datetime("A5",max(r[0] for r in rows),date)
        summary.write("G5","Директ с НДС",inp)
        for i,row in enumerate(rows,4):
            days.write_datetime(i,0,row[0],date)
            days.write_string(i,1,row[1],inp)
            days.write_row(i,2,row[2:],inp)
        for i,name in enumerate(sorted(set(r[1] for r in rows)),4):
            camps.write_string(i,0,name,inp)
    w.close()

if __name__=='__main__':
    import argparse
    from pathlib import Path
    from report_source import load
    parser=argparse.ArgumentParser()
    parser.add_argument("--direct",nargs=2,metavar=("START","END"))
    parser.add_argument("--output",default="Результаты рекламы.xlsx")
    args=parser.parse_args()
    if Path(args.output).exists():
        parser.error("Укажите новое имя файла")
    build(args.output,load(*args.direct) if args.direct else ())
