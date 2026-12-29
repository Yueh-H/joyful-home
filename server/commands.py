"""Local Traditional Chinese command previews. Never writes or calls an AI provider."""
import re

_DIGITS = "零一二三四五六七八九"
_NUM = r"(?:[0-9]{1,10}(?:\.[0-9]{1,6})?|[一二三四五六七八九兩]?十[一二三四五六七八九]?|[零一二三四五六七八九兩])"
_UNIT = r"[^\s,，。、!?？0-9]{1,12}"
_FIELDS = ("id", "name", "category", "quantity", "unit", "location", "min_quantity")
_CHANGE = {
    "quantity": r"(?:庫存|目前數量|數量)(?:改成|改為|設成|設為|是|為)?|改成|改為|設成|設為",
    "min_quantity": r"(?:最低保有量|最低庫存|最低|補貨點|門檻|剩下|剩)(?:改成|改為|設為|為)?",
    "target": r"(?:目標庫存|目標|維持)(?:改成|改為|設為|為)?",
}


def _number(text):
    if text[0].isascii():
        return float(text)
    text = text.replace("兩", "二")
    if "十" in text:
        a, b = text.split("十")
        return 10 * _DIGITS.index(a or "一") + _DIGITS.index(b or "零")
    return _DIGITS.index(text)


def parse(message, items, rules, preferences):
    """Return a proposed change or answer, or None for unrecognized conversation."""
    def result(reply, rows=(), memory=preferences, delete=None):
        return dict(reply=reply, rows=list(rows), preferences=memory, delete=delete)

    text = message.strip().rstrip("。？！?!").strip()
    text = re.sub(r"^(?:請問|請幫我|幫我|請|替我)\s*", "", text)
    if not text or len(text) > 512:
        return None
    if text in {"家庭偏好", "查詢家庭偏好", "我們的偏好", "你記得什麼"}:
        return result(preferences or "還沒有家庭偏好。")
    if text in {"忘記家庭偏好", "清空家庭偏好"}:
        return result("待確認：清空共用家庭偏好。", memory="")
    if text.startswith(("記住", "記得", "記下偏好")):
        fact = re.sub(r"^(?:記住|記得|記下偏好)[：:，, ]*", "", text)
        if not fact:
            return result("希望我記住什麼偏好？")
        if fact in preferences.splitlines():
            return result("已經記得這項偏好。")
        return result(f"待確認：加入家庭偏好「{fact}」。", memory=(preferences + "\n" + fact).strip())

    def matches(name):
        return [x for x in items if x["name"].strip().casefold() == name.strip().casefold()]

    if text.startswith(("新增", "建立")):
        spec = text[2:].strip()
        # Two orders: 牙膏 2 條 / 2 條牙膏. Require a count and unit.
        parts = re.split(r"[，,]?\s*(?:放在|放到)", spec)
        hint = "請一次新增一項並說明數量與單位，例如「新增牙膏 2 條，放在浴室」。"
        if len(parts) > 2 or (len(parts) == 2 and not parts[1].strip()) or re.search(r"[,，、。\n]", "".join(parts)):
            return result(hint)
        spec = parts[0].strip()
        location = parts[1].strip() if len(parts) > 1 else "未分類"
        m = re.fullmatch(fr"({_NUM})\s*([瓶包袋條盒個捲罐顆件組支張箱台本把雙塊片隻])\s*(.+)", spec)
        if m:
            amount, unit, name = m.groups()
        else:
            m = re.fullmatch(fr"(.+?)\s*({_NUM})\s*({_UNIT})", spec)
            if not m:
                return result(hint)
            name, amount, unit = m.groups()
        name = name.strip()
        if not name or name.endswith(("-", ".", "和", "及")) or re.search(r"[和及]|改成|目標|最低", unit):
            return result(hint)
        if matches(name):
            return result(f"已有「{name}」，請改用修改或購入。")
        qty = _number(amount)
        row = dict(name=name, category="supplies", quantity=qty, unit=unit,
                   location=location, min_quantity=0, target=None, auto=False)
        return result(f"待確認：新增家用消耗品「{name}」{qty:g} {unit}，位置「{location}」，自動補貨關閉。", [row])

    deletion = re.fullmatch(r"(?:刪除|移除|刪掉)\s*(.+)|把(.+?)(?:刪掉|刪除|移除)", text)
    query = re.fullmatch(r"(?:查詢|查一下|查)\s*(.+)|(?:家裡)?(.+?)(?:還剩多少|還有多少|剩多少|有多少|在哪裡|在哪|放在哪裡|放哪裡|放在哪|放哪|的庫存|剩幾.|還有幾.)", text)
    query = query or re.fullmatch(r"(?:家裡)?(?:還有|有)(?:多少|幾.)(.+)|(?:家裡)?(?:還有|有)(.+)嗎", text)
    if deletion or query:
        name = next(g for g in (deletion or query).groups() if g)
        found = matches(name)
        if not found:
            return result(f"查無完全符合「{name}」的品名，請確認完整名稱。")
        if len(found) != 1:
            return result("有同名物品，請在庫存頁依位置選擇。")
        item = found[0]
        if deletion:
            if item["quantity"] != 0:
                return result("仍有庫存，無法移除。")
            return result(f"待確認：移除「{name}」。仍在採買清單的物品不能移除。", delete=item["id"])
        return result(f"{name}登記庫存 {item['quantity']:g} {item['unit']}，位置「{item['location']}」。")

    text = re.sub(r"^(?:把|將|修改|更新|以後)\s*", "", text)
    if m := re.fullmatch(r"(開啟|啟用|停用|關閉)(.+?)的自動補貨", text):
        text = m[2] + m[1] + "自動補貨"
    candidates = [x for x in items if text.casefold().startswith(x["name"].casefold())]
    if not candidates:
        return None
    item = max(candidates, key=lambda x: len(x["name"]))
    name = item["name"]
    rest = text[len(name):].lstrip(" ，,的")
    if not re.match(r"放在|移到|改放|位置|開啟|啟用|停用|關閉|庫存|數量|目前數量|最低|補貨點|門檻|目標|維持|改成|改為|設成|設為|剩", rest):
        return None
    if len(matches(name)) != 1:
        return result("有同名物品，請在庫存頁依位置選擇。")
    rule = rules.get(str(item["id"]), {})
    row = {key: item[key] for key in _FIELDS}
    row.update(target=rule.get("target"), auto=rule.get("auto", False))
    changes = {}
    hint = "請確認品名、數量和單位，例如「牙膏最低1條，目標3條，開啟自動補貨」。"
    for part in re.split(r"[，,、]", rest):
        part = part.strip()
        if m := re.fullmatch(r"(放在|移到|改放在?|位置改成|位置改為)\s*(.+)", part):
            key, value = "location", m[2].strip()
            if value.endswith(("嗎", "呢", "哪裡")) or re.search(r"然後|並且|還是|或是", value):
                return result("請確認唯一的存放位置。")
        elif m := re.fullmatch(r"(開啟|啟用|停用|關閉)自動補貨", part):
            key, value = "auto", m[1] in ("開啟", "啟用")
        else:
            for key, pattern in _CHANGE.items():
                m = re.fullmatch(fr"(?:{pattern})\s*({_NUM})\s*(?:{re.escape(item['unit'])})?(?:就提醒我|就要提醒我)?", part)
                if m:
                    value = _number(m[1])
                    break
            else:
                return result(hint)
        if key in changes:
            return result("同一欄位指定了多個值，請再確認。")
        changes[key] = value
    row.update(changes)
    if row["auto"] and row["target"] is None:
        return result("開啟自動補貨前，請指定目標庫存。")
    if row["target"] is not None and row["target"] <= row["min_quantity"]:
        return result("目標庫存需大於補貨門檻，請再確認。")
    target = row["target"] if row["target"] is not None else "未設定"
    auto = "開啟" if row["auto"] else "關閉"
    return result(f"待確認：{name} {row['quantity']:g} {row['unit']}，位置「{row['location']}」，"
                  f"最低 {row['min_quantity']:g}，目標 {target}，自動補貨{auto}。", [row])
