"""Household rules live in the same versioned inventory as the shopping list."""
import copy
import hashlib
import hmac
import json
import os
import threading
import logging
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import Depends, HTTPException, Request
from pydantic import Field, StrictBool
from . import contracts as c
from .firestore_inventory import conflict
from .mongo_inventory import MongoInventory

def now():
    return datetime.now(ZoneInfo("Asia/Taipei"))

from datetime import date

class Rule(c.StrictModel):
    target: c.Nonnegative | None = None
    auto: StrictBool = False

class Backup(c.StrictModel):
    rules: dict[str,Rule] = Field(default_factory=dict)
    preferences: str = Field("",max_length=4000)
    usage: dict[str,dict[date,float]] = Field(default_factory=dict)
    automatic: dict[str,int] = Field(default_factory=dict)
    last_check: str = ""
    share_preferences: StrictBool = False

class Row(c.StrictModel):
    id: int | None = Field(None, gt=0)
    name: c.Text
    location: str = Field(default="未分類", max_length=200)
    unit: c.Text
    category: c.Category
    quantity: c.Nonnegative
    min_quantity: c.Nonnegative
    target: c.Nonnegative | None = None
    auto: StrictBool = False

class Change(c.StrictModel):
    version: str
    rows: list[Row] = Field(default_factory=list, max_length=100)
    preferences: str | None = Field(None, max_length=4000)
    share_preferences: StrictBool | None = None
    delete: int | None = Field(None, gt=0)

class Message(c.StrictModel):
    message: str = Field(min_length=1, max_length=500)

def version(data):
    # House layout and hourly heartbeat changes do not invalidate a draft.
    obj = dict(data, butler={k:v for k,v in data.get("butler",{}).items() if k != "last_check"})
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def record(data, item_id, amount, stamp):
    meta = data.setdefault("butler", {})
    counts = meta.setdefault("usage", {}).setdefault(str(item_id), {})
    key = stamp.date().isoformat()
    counts[key] = round(counts.get(key, 0) + amount, 8)
    cutoff = (stamp.date() - timedelta(days=27)).isoformat()
    for day in list(counts):
        if day < cutoff:
            del counts[day]

def forecast(data, stamp):
    meta = data.get("butler", {})
    cutoff = (stamp.date() - timedelta(days=27)).isoformat()
    pending = {}
    for row in data["shopping"].values():
        key = str(row["item_id"])
        pending[key] = pending.get(key, Decimal(0)) + Decimal(str(row["amount"]))
    for key,item in data["items"].items():
        usage = meta.get("usage",{}).get(key,{})
        dates = sorted(d for d in usage if cutoff <= d <= stamp.date().isoformat())
        daily = days = None
        if len(dates) >= 2:
            span = (stamp.date() - datetime.fromisoformat(dates[0]).date()).days + 1
            speed = sum(usage[d] for d in dates) / span
            if speed > 0:
                daily, days = round(speed,4), round(item["quantity"]/speed,1)
        rule = meta.get("rules",{}).get(key,{})
        goal = rule.get("target")
        low = item["quantity"] <= item["min_quantity"] if goal is not None else item["quantity"] < item["min_quantity"]
        ahead = days is not None and days <= 7
        gap = Decimal(str(goal if goal is not None else item["min_quantity"])) - Decimal(str(item["quantity"])) - pending.get(key,0)
        yield dict(item_id=item["id"], daily=daily, days=days, low=low,
                   buy=float(max(0,gap)) if low or ahead else 0)

def snapshot(data):
    meta = data.get("butler",{})
    return dict(share_preferences=meta.get("share_preferences",False),version=version(data), rules=meta.get("rules",{}),
                preferences=meta.get("preferences",""), last_check=meta.get("last_check"),
                forecast=list(forecast(data,now())))

def reconcile(data, stamp=None):
    meta = data.get("butler")
    if not meta:
        return
    stamp = stamp or now()
    for field in ("rules","usage"):
        for key in list(meta.get(field,{})):
            if key not in data["items"]:
                del meta[field][key]
    automatic = meta.setdefault("automatic", {})
    for key,sid in list(automatic.items()):
        row = data["shopping"].get(str(sid))
        rule = meta.get("rules",{}).get(key,{})
        item = data["items"].get(key)
        if not row or not item or str(row["item_id"]) != key:
            automatic.pop(key)
            continue
        if not rule.get("auto"):
            automatic.pop(key)
            continue  # retain as a manual shopping request
        gap = Decimal(str(rule["target"])) - Decimal(str(item["quantity"]))
        if gap <= 0 or gap != Decimal(str(row["amount"])):
            del data["shopping"][str(sid)]
            automatic.pop(key)
            if gap > 0:
                new_id = MongoInventory._allocate(data, "shopping")
                data["shopping"][str(new_id)] = dict(id=new_id,item_id=item["id"],amount=float(gap))
                automatic[key] = new_id
    for f in forecast(data, stamp):
        key = str(f["item_id"])
        rule = meta.get("rules",{}).get(key,{})
        if not rule.get("auto") or not f["low"] or not f["buy"]:
            continue
        # Never change a manually requested quantity.
        if any(r["item_id"] == f["item_id"] for r in data["shopping"].values()):
            continue
        sid = MongoInventory._allocate(data,"shopping")
        data["shopping"][str(sid)] = dict(id=sid,item_id=f["item_id"],amount=f["buy"])
        automatic[key] = sid
    meta["last_check"] = stamp.isoformat(timespec="seconds")

def apply(store, change):
    def write(data):
        if version(data) != change.version:
            conflict("家庭資料已更新，請重新整理後再確認。")
        # Reuse batch, location and deletion checks, staging everything under one CAS.
        staged = copy.copy(store)
        staged._run = lambda operation,write=False: operation(data)
        meta = data.setdefault("butler", {})
        rules = meta.setdefault("rules", {})
        if change.share_preferences is not None:
            meta["share_preferences"] = change.share_preferences
        if change.preferences is not None:
            meta["preferences"] = change.preferences
        if change.delete is not None:
            if change.rows:
                conflict("移除請單獨操作。")
            staged.delete_item(change.delete,require_empty=True)
        seen = set()
        for row in change.rows:
            if row.auto and row.target is None or row.target is not None and row.target <= row.min_quantity:
                conflict("目標庫存須大於補貨門檻，自動補貨需要目標。")
            fields = row.model_dump(exclude={"id","target","auto"})
            fields["location"] = fields["location"] or "未分類"
            if row.id is None:
                if any(i["name"].casefold()==row.name.casefold() and i["unit"]==row.unit and
                       data["locations"][str(i["location_id"])]["name"]==fields["location"] for i in data["items"].values()):
                    conflict("同名同單位物品已在此位置，請編輯原有項目。")
                key = str(staged.create(fields))
            else:
                key = str(row.id)
                if key in seen:
                    conflict("同一物品請只填一列。")
                current = staged._item(data,row.id)
                if current["unit"] != row.unit:
                    if any(r["item_id"]==row.id for r in data["shopping"].values()):
                        conflict("請先處理待買項目再修改單位。")
                    meta.get("usage",{}).pop(key,None)
                rules[key] = dict(target=row.target,auto=row.auto)
                staged.patch(row.id,fields,current)
            seen.add(key)
            rules[key] = dict(target=row.target,auto=row.auto)
        return {"ok":True}
    return store._run(write,write=True)

def register(app, authenticated):
    store = app.state.grocy
    if not isinstance(store,MongoInventory):
        return

    @app.get("/api/butler")
    def read(sid=Depends(authenticated)):
        return store._run(snapshot)

    @app.post("/api/butler")
    def update(body: Change,sid=Depends(authenticated)):
        return apply(store,body)

    @app.post("/api/butler/preview")
    def preview(body: Message,sid=Depends(authenticated)):
        from .commands import parse
        data = store.document()["inventory"]
        info = snapshot(data)
        items = store._state_from(copy.deepcopy(data))["items"]
        if body.message in ("這週買什麼","這週買什麼？","採買建議"):
            plan = [f"{r['name']} {r['amount']:g} {r['unit']}（已列單）" for r in store._state_from(copy.deepcopy(data))["shopping"]]
            lookup = {i["id"]: i for i in items}
            for f in info["forecast"]:
                i = lookup[f["item_id"]]
                if f["buy"]:
                    plan.append(f"{i['name']} 建議再補 {f['buy']:g} {i['unit']}")
            if info["preferences"]:
                plan.append("家庭偏好：" + info["preferences"])
            return {"reply": "\n".join(plan) or "目前沒有待買或可推算的需求。"}
        result = parse(body.message,items,info["rules"],info["preferences"])
        if not result:
            return {"reply":"無法確定品項或操作，請輸入完整品名與數量，或使用問管家。"}
        if result.get("rows") or result.get("delete") or result.get("preferences") != info["preferences"]:
            result["version"] = info["version"]
        return result

    @app.get("/api/butler/summary")
    def summary(request: Request):
        token = os.getenv("BUTLER_HA_TOKEN","")
        if len(token)<32 or not hmac.compare_digest(request.headers.get("authorization","").encode(),("Bearer "+token).encode()):
            raise HTTPException(403,"未授權")
        data = store.document()["inventory"]
        info = snapshot(data)
        names = [data["items"][str(r["item_id"])]["name"] for r in data["shopping"].values()]
        return dict(pending=len(names),low=sum(f["low"] for f in info["forecast"]),
                    names=names,last_check=info["last_check"])

    stop = threading.Event()
    def periodic():
        while not stop.is_set():
            try:
                if store._run(lambda data: bool(data.get("butler"))):
                    store._run(lambda data: None,write=True)
            except Exception:
                logging.getLogger(__name__).warning("家庭巡查未完成，下一輪重試")
            stop.wait(3600)

    @app.on_event("startup")
    def start():
        stop.clear()
        threading.Thread(target=periodic,daemon=True).start()

    @app.on_event("shutdown")
    def end():
        stop.set()
