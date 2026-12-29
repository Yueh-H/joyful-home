import { CATEGORIES } from './contracts.js';

const endpoint = '/api/butler';
let draft;
let expanded = false;
window.resetButler = () => {draft=undefined;expanded=false;};
window.addEventListener('beforeunload', event => {
  if (draft?.panel.isConnected) { event.preventDefault(); event.returnValue = ''; }
});

window.mountButler = async function ({ state, request, refresh, esc, sessionGeneration }) {
  const toolbar = document.querySelector('#page .toolbar');
  if (!toolbar || !state?.butler || document.querySelector('#butler')) return;
  if (draft && sessionGeneration !== undefined && draft.sessionGeneration === sessionGeneration) {
    toolbar.before(draft.panel);
    return;
  }
  draft = undefined;
  const panel = document.createElement('details');
  panel.id = 'butler';
  panel.className = 'card';
  panel.open = expanded;
  panel.ontoggle = () => { if (panel.isConnected) expanded = panel.open; };
  panel.innerHTML = '<summary>庫存表與自動補貨</summary><p role="status">讀取家庭偏好與用量…</p>';
  toolbar.before(panel);
  const data = state.butler;
  const items = state.items;
  const forecasts = new Map(data.forecast.map(f => [String(f.item_id), f]));
  const fmt = x => Number(x).toLocaleString('zh-TW', { maximumFractionDigits: 3 });
  const summary = panel.querySelector('summary');
  summary.innerHTML = '庫存表與自動補貨 <small>共 ' + items.length + ' 項 · 用量預測與家庭偏好</small>';
  panel.querySelector('p').remove();
  panel.insertAdjacentHTML('beforeend', `
    <form><fieldset>
      <p class="subtitle">這裡列出全部物品。勾選「自動補貨」後，數量小於或等於最低庫存時列單補至目標，不會下單。關閉後保留現有清單。左右滑動可查看用量預測。</p>
      <div class="b-actions">
        <label><input type="checkbox" id="b-all"> 全選</label>
        <button class="button secondary small" type="button" id="b-enable">選取項目設為備品</button>
        <button class="button ghost small" type="button" id="b-disable">取消自動補貨</button>
        <button class="button secondary small" type="button" id="b-new">＋ 新增一列</button>
      </div>
      <div class="b-scroll" role="region" aria-label="庫存表格" tabindex="0">
        <table aria-label="家庭庫存與用量預測">
          <thead><tr>${['選取','物品名稱','目前數量','單位','最低庫存','目標庫存','自動補貨','每日用量','預估剩餘','建議補貨','分類','位置',''].map(t => '<th scope="col">'+t+'</th>').join('')}</tr></thead>
          <tbody></tbody>
        </table>
      </div>
      <p class="subtitle">上次檢查　${esc(data.last_check || '尚無紀錄')}　·　預測依已儲存的資料計算，資料不足時顯示「—」。</p>
      <label class="field"><span>家庭偏好記憶</span><textarea rows="2" placeholder="例如，優先買無香精洗衣精，補充包放在陽台。">${esc(data.preferences)}</textarea></label>
      <label><input type="checkbox" id="b-share" ${data.share_preferences?'checked':''}> 使用 Gemini 對話時一併傳送家庭偏好（預設不傳送）</label>
      <div class="b-actions">
        <button class="button" type="submit">儲存變更</button>
        <button class="button ghost" type="button" id="b-reset">放棄變更</button>
        <span role="status" aria-live="polite"></span>
      </div>
    </fieldset></form>`);
  const find = selector => panel.querySelector(selector);
  const form = find('form'), body = find('tbody'), status = find('[role=status]');
  const all = find('#b-all'), prefs = find('textarea');
  const original = new WeakMap();
  function read(row) {
    const values = {};
    if (row.dataset.id) values.id = Number(row.dataset.id);
    for (const field of row.querySelectorAll('[name]')) {
      values[field.name] = field.type === 'checkbox' ? field.checked :
        field.type === 'number' ? (field.value === '' ? null : Number(field.value)) : field.value.trim();
    }
    values.location ||= '未分類';
    return values;
  }
  function add(item) {
    const row = body.insertRow();
    const rule = data.rules[item.id] ?? {};
    const f = forecasts.get(String(item.id));
    if (item.id != null) row.dataset.id = item.id;
    if (item.id == null) item = {name:'',location:'',...item};
    const label = esc(item.name || '新物品');
    const check = (title, attrs) => `<td><input aria-label="${label} ${title}" type="checkbox" ${attrs}></td>`;
    const field = (key, title, attrs, value = item[key]) =>
      `<td><input aria-label="${label} ${title}" name="${key}" value="${esc(value)}" ${attrs}></td>`;
    const number = 'type="number" min="0" step="any"';
    row.innerHTML = check('選取', 'class="b-pick"') +
      field('name','名稱','maxlength="120" required') +
      field('quantity','目前數量',number+' required') +
      field('unit','單位','required maxlength="40"') +
      field('min_quantity','最低庫存',number+' required') +
      field('target','目標庫存',number,rule.target ?? '') +
      check('自動補貨', 'name="auto" '+(rule.auto ? 'checked' : '')) +
      `<td>${f?.daily == null ? '—' : fmt(f.daily)}</td>
       <td>${f?.days == null ? '—' : fmt(f.days)+' 天'}</td>
       <td>${f?.buy == null ? '—' : fmt(f.buy)+' '+esc(item.unit)}</td>
       <td><select aria-label="${label} 分類" name="category">${Object.entries(CATEGORIES).map(([key, cat]) =>
         `<option value="${key}" ${item.category === key ? 'selected' : ''}>${esc(cat.label)}</option>`).join('')}</select></td>` +
      field('location','位置','maxlength="120"') +
      '<td>'+(item.id == null ? '<button class="text-button" type="button">移除新列</button>' : '')+'</td>';
    if (item.id != null) original.set(row, JSON.stringify(read(row)));
    else {
      row.querySelector('button').onclick = () => { row.remove(); update(); };
      row.querySelector('[name=name]').focus();
    }
  }
  items.forEach(add);
  const presets = document.createElement('details');
  presets.innerHTML = '<summary>勾選常用備品範本</summary><div class="starter"></div><button class="button secondary small" type="button">加入勾選列</button><p>請填入實際數量後儲存。已有同名物品會略過。</p>';
  find('.b-actions').before(presets);
  const catalog='衛生紙包 廚房紙巾捲 面紙包 垃圾袋捲 廚餘袋捲 洗碗精瓶 菜瓜布個 排水口濾網個 保鮮膜捲 密封袋盒 洗衣精袋 衣物去漬劑瓶 洗手乳袋 洗髮精瓶 潤髮乳瓶 沐浴乳瓶 牙膏條 牙刷支 牙線盒 生理用品包 刮鬍刀片盒 棉花棒盒 馬桶清潔劑瓶 浴室清潔劑瓶 除濕盒個 口罩盒 OK繃盒 AA電池顆 AAA電池顆 淨水器濾芯組';
  for (const pair of catalog.split(' ')) {
    const name=pair.slice(0,-1);
    const label=document.createElement('label');
    const box=document.createElement('input');
    box.type='checkbox'; box.value=name; box.dataset.unit=pair.slice(-1);
    box.disabled=items.some(i=>i.name===name);
    label.append(box,name);presets.querySelector('.starter').append(label);
  }
  presets.querySelector('button').onclick=()=>{
    const names=new Set(Array.from(body.rows,r=>read(r).name));
    for (const box of presets.querySelectorAll('input:checked')) {
      if (!names.has(box.value)) add({name:box.value,unit:box.dataset.unit,category:'supplies',quantity:'',min_quantity:0});
      box.checked=false;
    }
    update();
    body.querySelector('input[name=quantity]:invalid')?.focus();
  };
  function update() {
    let count = 0, selected = 0;
    for (const row of body.rows) {
      const changed = original.get(row) !== JSON.stringify(read(row));
      row.classList.toggle('b-edited', changed);
      if (changed) count++;
      if (row.querySelector('.b-pick').checked) selected++;
    }
    all.checked = selected > 0 && selected === body.rows.length;
    all.indeterminate = selected > 0 && !all.checked;
    const dirty = find("#b-share").checked !== !!data.share_preferences || count > 0 || prefs.value !== (data.preferences ?? '');
    panel.toggleAttribute('data-dirty', dirty);
    draft = dirty ? { panel, sessionGeneration } : undefined;
    status.textContent = dirty ? '尚未儲存 · '+count+' 列'+(prefs.value !== (data.preferences ?? '') ? '、家庭偏好' : '') : '';
    status.className = '';
    find('[type=submit]').disabled = !dirty;
    find('#b-enable').disabled = find('#b-disable').disabled = !selected;
  }
  form.oninput = update;
  all.oninput = () => { body.querySelectorAll('.b-pick').forEach(box => box.checked = all.checked); };
  function batch(enabled) {
    for (const box of body.querySelectorAll('.b-pick:checked')) {
      box.closest('tr').querySelector('[name=auto]').checked = enabled;
    }
    update();
  }
  find('#b-enable').onclick = () => batch(true);
  find('#b-disable').onclick = () => batch(false);
  find('#b-new').onclick = () => { add({ category:'supplies', quantity:0, min_quantity:0, unit:'個' }); update(); };
  find('#b-reset').onclick = () => {
    if (!panel.hasAttribute('data-dirty') || confirm('放棄這次尚未儲存的修改？')) {
      draft = undefined;
      panel.removeAttribute('data-dirty');
      refresh();
    }
  };
  form.onsubmit = async event => {
    event.preventDefault();
    const fields = find('fieldset');
    if (fields.disabled || !panel.hasAttribute('data-dirty')) return;
    const rows = Array.from(body.rows).filter(row => row.classList.contains('b-edited')).map(read);
    fields.disabled = true;
    status.textContent = '正在儲存…';
    try {
      await request(endpoint, { version:data.version, rows, share_preferences:find("#b-share").checked, preferences:prefs.value }, 'POST');
    } catch (error) {
      fields.disabled = false;
      status.className = 'form-error';
      status.textContent = error.message;
      return;
    }
    if (draft?.panel === panel) draft = undefined;
    panel.removeAttribute('data-dirty');
    status.textContent = '已儲存';
    if (panel.isConnected) await refresh();
  };
  update();
};

window.mountCommands = ({request,refresh}) => {
  const anchor = document.querySelector('#butler') || document.querySelector('.chat-workspace');
  if (!anchor || document.querySelector('#local-command')) return;
  const panel = document.createElement('details');
  panel.id = 'local-command';
  panel.className = 'card';
  panel.innerHTML = `<summary>用一句話管理庫存 · 本機處理</summary>
    <form><label class="field"><span>每次一項，使用完整品名。變更前會先預覽。</span>
    <input required maxlength="500" placeholder="牙膏最低1條，目標3條，開啟自動補貨"></label>
    <div class="b-hints"></div><button class="button small">查詢或預覽</button>
    <p role="status"></p><button type="button" class="button" hidden>確認套用</button></form>`;
  anchor.before(panel);
  const form=panel.querySelector('form'), input=form.querySelector('input');
  const status=form.querySelector('p'), apply=form.querySelector('[type=button]');
  let preview;
  input.oninput=()=>{preview=null;apply.hidden=true;status.textContent='';};
  for (const hint of ['新增牙膏 2 條，放在浴室','牙膏剩多少？','把牙膏改成三條','刪除牙膏','記住我們偏好無香洗衣精','家庭偏好','這週買什麼']) {
    const b=document.createElement('button');
    b.type='button';b.className='text-button';b.textContent=hint;
    b.onclick=()=>{input.value=hint;input.oninput();input.focus();};
    form.querySelector('.b-hints').append(b);
  }
  form.onsubmit=async e=>{
    e.preventDefault();
    if (input.disabled) return;
    input.oninput(); input.disabled=true;
    const message=input.value;
    try {
      const result=await request(endpoint+'/preview',{message});
      if (input.value!==message) return;
      status.textContent=result.reply;
      if (result.version) {
        const {reply,...change}=result;
        preview=change;apply.hidden=false;
      }
    } catch(err){status.textContent=err.message;}
    finally {input.disabled=false;}
  };
  apply.onclick=async ()=>{
    if (!preview || apply.disabled) return;
    if (draft) {status.textContent='請回到「家裡有什麼」儲存或放棄庫存表草稿，再重新預覽。';return;}
    apply.disabled=true;input.disabled=true;
    try {
      await request(endpoint,preview);
      if(panel.isConnected) await refresh();
      if(panel.isConnected) input.oninput();
    } catch(err){status.textContent=err.message;apply.hidden=true;}
    finally {apply.disabled=false;input.disabled=false;}
  };
};
