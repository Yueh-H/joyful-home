from server.commands import parse

ITEM = dict(id=2, name="牙膏", category="supplies", quantity=1, unit="條", location="原位", min_quantity=0)


def ask(message):
    return parse(message, [ITEM], {"2": {"target": 4, "auto": False}}, "原偏好")


def test_add():
    for phrase in ("新增毛巾 2 條，放在浴室", "新增兩條毛巾放在浴室"):
        assert ask(phrase)["rows"] == [dict(name="毛巾", category="supplies", quantity=2,
                                            unit="條", location="浴室", min_quantity=0, target=None, auto=False)]
    for phrase in ("新增牙膏 2 條", "新增牛奶", "新增牛奶-2瓶"):
        assert not ask(phrase)["rows"]


def test_edit():
    assert ask("請幫我把牙膏改成三條")["rows"][0]["quantity"] == 3
    assert ask("牙膏放在浴室")["rows"][0]["location"] == "浴室"
    assert ask("牙膏最低1條，目標十二條，開啟自動補貨")["rows"] == [dict(ITEM, min_quantity=1, target=12, auto=True)]
    assert not ask("牙膏改為3箱")["rows"]
    assert not ask("牙膏目標1條，最低2條")["rows"]
    assert ITEM["location"] == "原位"


def test_preview_only():
    assert ask("刪除牙膏")["delete"] is None
    assert parse("刪除牙膏", [dict(ITEM, quantity=0)], {}, "")["delete"] == 2
    assert not parse("牙膏改成1條", [ITEM, ITEM], {}, "")["rows"]
    assert ask("家庭偏好")["reply"] == "原偏好"
    assert ask("記住我們喜歡綠茶")["preferences"] == "原偏好\n我們喜歡綠茶"
    assert "原位" in ask("牙膏剩多少？")["reply"]
    assert ask("今天吃什麼？") is None


def test_query_orders():
    for phrase in ("家裡還有幾條牙膏？", "家裡有牙膏嗎", "牙膏放在哪裡", "查詢牙膏"):
        assert "原位" in ask(phrase)["reply"]
    assert ask("開啟牙膏的自動補貨")["rows"][0]["auto"] is True
