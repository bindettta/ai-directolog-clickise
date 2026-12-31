"""Explicit snapshots in the current local browser."""
CONTROLS = """
<p>Версии хранятся в этом браузере без шифрования. Используйте обезличенные данные.</p>
<button type="button" id="saveBrief">Сохранить версию</button>
<select aria-label="Версии брифа" id="versions"><option value="">Выберите версию</option></select>
<button type="button" id="restoreBrief">Восстановить</button>
<output id="notice"></output>
<script>
document.addEventListener('DOMContentLoaded', () => {
  const form = document.querySelector('#campaign'), list = document.querySelector('#versions');
  const notice = document.querySelector('#notice'), key = 'clickise.briefs.v2.'+JSON.stringify([form.elements.account.value,form.elements.project.value]);
  for (const btn of form.querySelectorAll('.term')) btn.onclick = () => {
    const field = form.elements.phrases;
    field.value = [...new Set([...field.value.split(/\\n/).filter(Boolean), btn.dataset.term])].join('\\n');
    field.dispatchEvent(new Event('input',{bubbles:true}));
  };
  function load() { return JSON.parse(localStorage.getItem(key) || '[]'); }
  function refresh() {
    list.length = 1;
    load().forEach(({date, fields}, i) => list.add(new Option(
      '#' + (i+1) + ' • ' + date + ' • ' + fields.niche + ' • ' + fields.geography, i)));
  }
  function invalidate() {
    document.querySelector('.result')?.remove();
  }
  form.addEventListener('input', invalidate);
  for (const key of ['niche','website','goal','lead_definition','counter','objective']) {
    form.elements[key].addEventListener('input', () => {
      form.elements.confirmed.value = '';
      notice.textContent = 'Проверьте цель и статистику повторно.';
    });
  }
  const geo = form.elements.geography, region = form.elements.region;
  geo.oninput = () => {region.value = '';};
  for (const field of [geo, region, form.elements.niche]) {
    field.addEventListener('input', () => {
      form.querySelectorAll('details:has(.term)').forEach(e=>e.remove());
      notice.textContent = 'Проверьте введённые вручную фразы и минус-фразы перед новым сбором.';
    });
  }
  document.querySelector('#saveBrief').onclick = () => {
    try {
      const items = load();
      items.push({date:new Date().toLocaleString('ru'), fields:Object.fromEntries(new FormData(form))});
      localStorage.setItem(key, JSON.stringify(items));
      refresh();
      list.value = items.length - 1;
      notice.textContent = 'Версия сохранена';
    } catch {notice.textContent = 'Не удалось сохранить. Проверьте доступ и место в браузере.';}
  };
  document.querySelector('#restoreBrief').onclick = () => {
    if (!list.value || !confirm('Заменить текущие поля выбранной версией?')) return;
    const saved = load()[list.value].fields;
    for (const field of form.elements) if (field.name && !['account','project','choice_id','choice'].includes(field.name)) field.value = saved[field.name] || '';
    form.querySelectorAll('details:has(.term),select[name=choice],input[name=choice_id]').forEach(e=>e.remove());
    invalidate();
    form.elements.confirmed.value = '';
    notice.textContent = 'Версия восстановлена. Соберите черновик заново.';
  };
  try {refresh();} catch {notice.textContent = 'Хранилище браузера недоступно';}
});
</script>
"""
