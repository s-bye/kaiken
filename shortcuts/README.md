# iOS Shortcuts — build spec

Contract: v1 at `https://<domain>/api/v1` (the same as `/shortcut/v1`, D-020). The shortcuts are built by hand in
the Shortcuts app from this spec (D-001). Action names are given in English with the Russian iOS name in
parentheses. Trigger property names can differ between iOS versions — pick what the variable menu offers; places to
verify on the device are marked **verify**.

## Layout

```
Automation "bank notification"  ─┐
                                 ├─ builds an event dictionary ─→ shortcut "Tracker" ─→ POST <domain>/api/v1/events
Automation "Wallet transaction" ─┘                                   reads iCloud Drive/Shortcuts/token.txt
```

One shortcut, "Tracker". The first run by hand asks for the device token (prefilled from the clipboard), saves it to
`iCloud Drive/Shortcuts/token.txt` and checks it with the server; later runs read the file. The token is
never inside the shortcut, so "Tracker" holds no secret and can be shared as an iCloud link; the two automations are
built by hand on every phone (iOS cannot share them). A rejected token deletes the file, so the next run by hand
asks again.

## Before you start

1. **Domain**: the server's, e.g. `tracker.example.org`; it is typed into the shortcut's two URLs.
2. **Token**: Mini App → «Ещё» → «Добавить устройство» (or 🔑 next to an existing device) → «Скопировать». It is shown
   once; one token serves both automations.
3. **Never share `token.txt` or a screenshot of the token.** If it leaks, 🔑 next to the device issues a new one;
   the old one stops working, the data stays — the next event deletes the file and asks to run "Tracker" by hand.

## 0. Dump — collect real texts, no server needed

Two temporary automations append everything the triggers give to one file in iCloud Drive. Goals: confirm the
trigger properties marked **verify** below, and collect notification texts for the parsing rules (R-003).
Keep them until the bank texts are covered, then turn them off.

The file holds real data (names, card digits, balances). It never goes into the repo as is (invariant 9):
anonymize before sharing, keeping the format — digit count, spaces/NBSP, punctuation, line breaks.

Notation: plain text (`### `, `title: `) is typed as is; `[…]` is a variable token inserted from the bar above
the keyboard, never typed. The automation input may show up as **Shortcut Input** or under the trigger's name
(**Notification**, **Transaction**); property names follow the iPhone's system language.

Each record is a block, so a multi-line body stays intact:

```
### <date> push
title: …
subtitle: …
body: …
app: …
```

### 0.1 Automation "dump · notification"

Automation → **+** → trigger **Notification** (Уведомление) → select every bank app → **Run Immediately**,
**Notify When Run** off → **New Blank Automation**.

iOS 27.2 (confirmed on the device): the trigger reads "When I receive a notification from <apps>", with filter rows
below it and the toggles **Automation** (on) and **Notify** (off). A new trigger comes with a **Title contains …**
filter row; remove it (⊖) so every notification from the selected apps is dumped. Actions are added through
**Search** at the bottom of the editor.

1. **Text**, one field per line:
   ```
   ### [Current Date] push
   title: [Shortcut Input → Title]
   subtitle: [Shortcut Input → Subtitle]
   body: [Shortcut Input → Body]
   app: [Shortcut Input → App]
   ```
   `[Current Date]`: tap the variable → Date Format **ISO 8601**, include time. For each Shortcut Input line, tap
   the variable and pick the property. **Verify**: write down the full property list the menu offers; add a line
   for any property not listed here.
2. **Append to Text File** (Добавить в текстовый файл): the Text from step 1, folder **Shortcuts**, File Path `bank_dump.txt` (relative to the folder),
   **Make New Line** (Создать новую строку) on.

### 0.2 Automation "dump · Wallet"

Automation → **+** → trigger **Transaction** (Транзакция) → all cards / categories / merchants →
**Run Immediately**, **Notify When Run** off → **New Blank Automation**.

1. **Text**:
   ```
   ### [Current Date] wallet
   amount: [Shortcut Input → Amount]
   merchant: [Shortcut Input → Merchant]
   card: [Shortcut Input → Card or Pass]
   name: [Shortcut Input → Name]
   ```
   Same as 0.1: ISO 8601 date, write down the property list and add lines for the extra properties.
   iOS 27.2: the trigger reads "When Any Card is tapped"; the run options (**Automation** on, **Notify** off)
   are behind **›** next to it. It fires on the tap, before the bank confirms, so a declined payment is dumped too.
2. **Append to Text File**: the same folder **Shortcuts** and File Path `bank_dump.txt`, **Make New Line** on.

Check: pay once with Apple Pay. `Files → iCloud Drive → Shortcuts → bank_dump.txt` should get a `wallet` block,
then a `push` block from the bank.

## 1. Shortcut "Tracker" — the token on the first run, then one event per run

Input: a dictionary from an automation (`source` + `push` or `wallet`), or nothing when run by hand. If the
shortcut shows a "Receive … input" row at the top, allow any input type (or Dictionary).
`<domain>` below is the server's domain, without `https://` and without a trailing slash.

**A. The token: from the file, or asked once**

1. **Get File** (Получить файл): folder **Shortcuts**, Subpath `token.txt`, **Show Document Picker**
   (Показать окно выбора документа) off, **Error If Not Found** (Ошибка, если не найдено) **off**.
2. **If** (Если) the File **does not have any value** (не имеет значения):
   1. **If** `Shortcut Input` **has any value** (имеет любое значение) — an automation, nobody to ask:
      **Show Notification** (Показать уведомление) "Tracker не подключён: откройте команду Tracker вручную" →
      **Stop This Shortcut** (Остановить эту команду). **End If**.
   2. **Get Clipboard** (Получить буфер обмена).
   3. **Ask for Input** (Запросить ввод): Text, prompt "Токен из Mini App", Default Answer `[Clipboard]`,
      **Allow Multiple Lines** off.
   4. **Save File** (Сохранить файл): `[Provided Input]`, **Ask Where to Save** off, folder **Shortcuts**,
      Subpath `token.txt` (no leading slash, not `/Shortcuts/…`), **Overwrite If File Exists** (Перезаписывать, если файл существует) on.
   5. **Text** (Текст): `[Provided Input]`.
3. **Otherwise** (Иначе): **Text**: `[File]` — the file's contents.
4. **End If** → **Set Variable** (Задать переменную) `Token` = `[If Result]`.

**B. Send: the event, or a check when run by hand**

5. **If** `Shortcut Input` **does not have any value** — run by hand:
   1. **Get Contents of URL** (Получить содержимое URL): `https://<domain>/api/v1/ping`, Method `GET`,
      Headers: `Authorization` = `Bearer [Token]` (a space after `Bearer`).
6. **Otherwise** — an event from an automation:
   1. **Current Date** (Текущая дата) → **Format Date** (Форматировать дату): ISO 8601, include time →
      **Set Variable** `Now`.
   2. **Random Number** (Случайное число) from 1 to 999999999 → **Set Variable** `Rand`.
   3. **Set Dictionary Value** (Задать значение словаря) in `Shortcut Input`: key `event_id`, value `[Now]-[Rand]`.
   4. **Set Dictionary Value** in the result: key `occurred_at`, value `[Now]`.
   5. **Set Dictionary Value** in the result: key `shortcut_version`, value `1`.
   6. **Get Contents of URL**: `https://<domain>/api/v1/events`, Method `POST`, Headers: `Authorization` =
      `Bearer [Token]`, Request Body: **File** = the dictionary from step 5 (sent as JSON; the server does not
      depend on Content-Type).
7. **End If** → **Set Variable** `Answer` = `[If Result]`.

**C. The answer**

8. **Get Dictionary Value** (Получить значение из словаря) `ok` in `Answer` → **If** it **does not have any value**:
   **Show Notification** "Tracker: сервер не ответил" → **Stop This Shortcut**. **End If**.
9. **Get Dictionary Value** `error` in `Answer` → **Text** (Текст) with that `[Dictionary Value]` — the If
   condition "is" is offered only for text. **If** the Text **is** (является) `unauthorized`:
   **Get File** `token.txt` (as in step 1) → **Delete Files** (Удалить файлы), **Delete Immediately** on, **Confirm
   Before Deleting** (Подтверждать удаление) off if shown → **Show Notification** "Tracker: токен не подходит. В Mini
   App нажмите 🔑, скопируйте токен и запустите Tracker вручную" → **Stop This Shortcut**. **End If**.
   **Verify** that iOS did not put the Text variable into the folder slot of this Get File: it must read
   "Get file from Shortcuts".
10. **If** the Text **has any value**: **Show Notification** "Tracker: [Text]" → **Stop This Shortcut**. **End If**.
11. **If** `Shortcut Input` **does not have any value**: **Get Dictionary Value** `device` in `Answer` →
    **Show Notification** "Tracker подключён: [Dictionary Value]" — the value from this step, not the Text. **End If**.

`event_id` is created once per run: a resend of the same body does not create a second transaction.
Without a network step 6.6 fails and the event is lost — Shortcuts has no try/catch (R-008).

Check by hand, before the automations exist: copy the token in the Mini App, run "Tracker" → it asks for the token
with the clipboard prefilled → **Done** → "Tracker подключён: iPhone"; the device's "last seen" time updates in the
Mini App. **Verify** `Files → iCloud Drive → Shortcuts → token.txt`; if iOS named it otherwise, write the
real name down — steps 1, 2.4 and 9 must match it. Run it again: no question this time, the same notification.

## 2. Automation "bank notification"

Automation (Автоматизация) → **+** → trigger **Notification** (Уведомление) → select the bank apps →
**Run Immediately** (Запускать сразу), **Notify When Run** (Уведомлять при запуске) off → **New Blank Automation**.

1. **Dictionary** (Словарь):
   - `source` (Text): `push`
   - `push` (Dictionary):
     - `title` (Text): Shortcut Input → Title
     - `subtitle` (Text): Shortcut Input → Subtitle
     - `body` (Text): Shortcut Input → Body
     - `app` (Text): Shortcut Input → App (offered on iOS 27.2 together with Title, Subtitle, Body;
       the input shows up as **Notification**). If it is ever empty, the server detects the bank from the text (D-006)
     - `bank` (Text): empty
2. **Run Shortcut** (Запустить команду) "Tracker", input: the Dictionary from step 1.

## 3. Automation "Wallet transaction"

Automation → **+** → trigger **Transaction** (Транзакция) → all cards / categories / merchants →
**Run Immediately**, **Notify When Run** off → **New Blank Automation**.

1. **Dictionary**:
   - `source` (Text): `wallet`
   - `wallet` (Dictionary) — properties confirmed on iOS 27.2 (trigger "When Any Card is tapped"):
     - `amount` (Text): Shortcut Input → Amount
     - `merchant` (Text): Shortcut Input → Merchant
     - `card` (Text): Shortcut Input → Card or Pass
     - `name` (Text): Shortcut Input → Name
2. **Run Shortcut** "Tracker", input: the Dictionary from step 1.

## Check

1. "Tracker" run by hand shows "Tracker подключён: iPhone" (§ 1).
2. Pay with Apple Pay or wait for a bank notification — the operation shows up in the Mini App and the bot posts it;
   an Apple Pay purchase and its bank push are merged into one row (D-005).
3. Something does not parse — it lands in «Разобрать», the raw text is kept (D-002).
4. The dump automations (§ 0) may stay on alongside these until R-003 has the bank texts.
