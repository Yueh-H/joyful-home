# 家庭管家與 Home Assistant Green

這是讀取庫存摘要的 Home Assistant package。家庭管家及 MongoDB 維持原本的部署位置。Green 每 15 分鐘透過 REST 取得待買數、低庫存數、品名及上次巡查時間，每天 18:00 有需求時在 HA 顯示一則通知。兩種數量可重疊，不要相加。通知不會修改庫存、發送手機推播或下單。

## 安裝

1. 先備份 HA 設定。家庭管家主機以密碼管理器產生一組獨立、高強度隨機值，存進私人 `.env` 的 `BUTLER_HA_TOKEN`，重新建立 app 容器讓環境變數生效。這組值只供讀取摘要，不能替代登入密碼或 HA 存取權杖。
2. 使用 Green 能連線且信任憑證的 HTTPS 網域，後端可透過既有反向代理提供。範例的 `home.example.invalid` 必須替換。不要把權杖放進網址或 Git。若服務在 Mac，Green 上的 localhost 指向 Green 自己，Mac 關閉時無法取得摘要。
3. 在 HA 的 `/config/secrets.yaml` 新增下列兩個鍵。Authorization 值要保留 Bearer 與一個空格，後面貼同一組隨機值。

```yaml
joyful_home_summary_url: "https://home.example.invalid/api/butler/summary"
joyful_home_authorization: "Bearer REPLACE_WITH_THE_PRIVATE_TOKEN"
```

4. 若尚未使用 packages，在 `/config/configuration.yaml` 既有的 `homeassistant` 區塊合併以下設定。已有 packages 時沿用原有載入方式，避免重複鍵或重複載入。

```yaml
homeassistant:
  packages: !include_dir_named packages
```

5. 將同目錄的 `joyful_home.yaml` 複製到 `/config/packages/joyful_home.yaml`。在 HA「開發工具 → YAML」檢查設定，通過後再重啟。若檢查失敗，撤回新增檔與這次設定變更，保留其他既有設定。

## 驗收

- 在開發工具的狀態頁比對 `sensor.joyful_home_pending` 和 `sensor.joyful_home_low` 與家庭管家。若實體名稱已被占用，依實際 ID 修改 package 中的引用。確認品名與巡查時間屬性。這些資料會顯示在 HA，請只在家人能存取的環境使用。
- 在開發工具的事件頁發送 `joyful_home_check`，事件資料填 `{}`。應收到一則家庭管家摘要，即使兩項都是零。重送應更新同一則通知。這是讀取上次結果，沒有觸發資料庫寫入。若連線失效，檢查服務、憑證和權杖，不要把 unavailable 當成零。
- 可選用真正能判斷空櫃的二元感測器。將示範實體替換為實際 ID，確認 off 代表有物、on 代表空櫃，再移除 `initial_state: false` 並在自動化介面啟用。持續空櫃兩分鐘後會提醒人工確認，並查詢採買摘要。僅有開門訊號時無法判斷取走的品項，不要直接用它扣庫存。
- 復原時移除這個 package 與兩個專用 secret，檢查設定再重啟。清空後端的專用權杖並重建 app，停用讀取端點。

## 測試範圍

執行 `ruby integrations/test_package.rb` 可檢查 YAML 結構、敏感設定引用、讀取方法、實體欄位及事件連接。這項檢查不含 HA 實機載入、Jinja 執行或感測器測試。

官方參考：[REST](https://www.home-assistant.io/integrations/rest/)、[Packages](https://www.home-assistant.io/docs/configuration/packages/)、[Persistent Notification](https://www.home-assistant.io/integrations/persistent_notification/)。
