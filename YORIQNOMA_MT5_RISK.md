# MT5 risk himoyasi va to'g'ri statistika: yo'riqnoma

Bu paket botdagi besh narsani to'g'irlaydi:

1. **Lot har hisobning o'z kapitaliga qarab hisoblanadi.** Avval bitta lot hamma hisobga bir xil berilardi.
2. **Lot hech qachon rejalashtirilgan riskdan oshmaydi.** Minimal lot ham riskka sig'masa, bitim ochilmaydi.
3. **Depozit va yechib olish hisobotni buzmaydi.** Win-Rate, Profit Factor, Max DD va kunlik P&L to'g'ri chiqadi.
4. **Avto-savdo bir juftlik va bir yo'nalishda ikkinchi pozitsiya ochmaydi** (har hisobning o'z pozitsiyalari bo'yicha).
5. **Avto-savdo Auto-Copy yoqilgan HAR hisobga ochiladi.** Har hisobga o'z balansidan lot va o'z limitlari qo'llanadi; hisob almashish qulf ostida bajariladi.

## 1. O'rnatish (PowerShell, 5 daqiqa)

```powershell
cd D:\Antigravity\temp_master_zip
git status
```
`git status` toza bo'lishi kerak. O'zgargan fayl bo'lsa, avval commit qiling, chunki zip fayllarni ustidan yozadi.

```powershell
Expand-Archive -Path "$env:USERPROFILE\Downloads\mj_mt5_fix_v3.zip" -DestinationPath . -Force
.\.venv_311\Scripts\python.exe -m pytest tests\test_mt5_stats.py tests\test_lot_sizing.py tests\test_mt5_client_guard.py tests\test_manager_risk_flow.py tests\test_telegram_multi_account.py -q
```
Natija `94 passed` bo'lishi kerak (v2 dan o'tgan bo'lsangiz, 72 edi, 22 ta yangi test qo'shildi). So'ng butun to'plamni ham yurgizing:
```powershell
.\.venv_311\Scripts\python.exe -m pytest tests -q
```
Eski testlardan biri `open_trade(..., 0.01, ...)` kabi eski chaqiruvni tekshirsa, u endi `lot=None, risk_perc=...` ga o'zgargan. Shu testni yangilang.

Botni qayta ishga tushiring (odatdagi usulingiz, masalan `bot_stop_bg.bat`, keyin `bot_start.bat`). Faqat kod o'zgargan, sozlamalar bazada qoladi.

Hammasi joyida bo'lsa, commit qiling:
```powershell
git add utils/mt5_client.py utils/mt5_stats.py utils/lot_sizing.py utils/telegram.py core/manager.py tests/test_mt5_stats.py tests/test_lot_sizing.py tests/test_mt5_client_guard.py tests/test_manager_risk_flow.py tests/test_telegram_multi_account.py YORIQNOMA_MT5_RISK.md
git commit -m "feat(mt5): avto-savdo Auto-Copy yoqilgan har hisobga, MT5 qulfi, hisob bo'yicha takroriy tekshiruv"
git push origin main
```
Push'dan oldin `config/settings.yaml` va `data/` `.gitignore` da ekanini tekshiring (ichida kalit bo'lishi mumkin).

**Orqaga qaytarish** (commit'dan oldin): `git checkout -- utils/mt5_client.py utils/telegram.py core/manager.py`

## 2. Sozlamalar

| Sozlama | Qayerda o'zgartiriladi | Standart |
|---------|------------------------|----------|
| Risk % (har bitimda) | Telegram: Sozlamalar, Risk % | 2.0 |
| Kunlik zarar limiti | Telegram: Hisobga Ulanish, Kunlik Limit | 3.0% |
| Maksimal spread | Telegram: Hisobga Ulanish, Spread Limiti | 3.5 pip |
| Avto-Savdo yoq/o'ch | Telegram: Hisobga Ulanish, Avto-Savdo | O'CH |
| Auto-Copy (qaysi hisoblarga savdo ochilsin) | Telegram: Hisobga Ulanish, hisobni tanlang, Auto-Copy | YOQ (yangi hisob) |
| `mt5_max_risk_pct`: bitta bitimda kapitalning eng ko'pi | buyruq bilan (pastda) | 3.0% |
| `mt5_max_pos_per_symbol`: bir juftlik + bir yo'nalishdagi pozitsiyalar soni (0 = cheklovsiz) | buyruq bilan (pastda) | 1 |

Oxirgi ikkitasini o'zgartirish (bot papkasida, qayta ishga tushirish shart emas):
```powershell
.\.venv_311\Scripts\python.exe -c "from utils.database import DatabaseManager as D; D().set_setting('mt5_max_risk_pct','3.0')"
.\.venv_311\Scripts\python.exe -c "from utils.database import DatabaseManager as D; D().set_setting('mt5_max_pos_per_symbol','1')"
```
Risk % menyuda tanlangan qiymat `mt5_max_risk_pct` dan katta bo'lsa, chegara shu tanlangan qiymatga teng bo'ladi. Qo'lda berilgan lot (masalan Test Signal) esa faqat `mt5_max_risk_pct` bilan tekshiriladi.

## 3. Lot qanday hisoblanadi

```
lot = (min(balans, equity) x risk%) / (SL masofasi x 1 lot uchun pip qiymati)
```
Natija **pastga** yaxlitlanadi. Minimal lotga yetmasa, bitim ochilmaydi va sababi xabarda chiqadi.

Misol: EUR/USD, SL 20 pip (1 lot da 20 pip = $200):

| Depozit | 1% risk | 2% risk | 5% risk |
|---------|---------|---------|---------|
| $70 | bitim yo'q | bitim yo'q | 0.01 |
| $150 | bitim yo'q | 0.01 | 0.03 |
| $600 | 0.03 | 0.06 | 0.15 |

Demak $70 da 2% risk bilan 20 pip SL li bitim ochilmaydi, chunki 0.01 lot ham $2 (2.9%) xavf tug'diradi. Oltin kabi keng SL li instrumentlarda minimal lot ham $70 uchun odatda juda katta bo'ladi. Bu xato emas, himoya ishlayapti. Chiqish yo'llari: SL tor instrumentni tanlash, depozitni oshirish yoki riskni oshirish (5% gacha, tavsiya etilmaydi).

## 4. $70 depozitdan keyingi birinchi tekshiruv

**A. Tayyorgarlik**
1. MT5 terminali **401594768** hisobiga kirgan bo'lsin (sarlavhada ko'rinadi).
2. Botda Hisobga Ulanish, hisob ro'yxatidan HISOB #2, Terminal Yo'li: `C:\Program Files\XM ZA MT5 Terminal\terminal64.exe`.
3. Avto-Savdo **O'CH** tursin.
4. Algotreyding tugmasi o'chiq bo'lsa, MT5 botdan kelgan buyruqlarni ham rad etadi (odatda kod 10027). Yoqishdan oldin grafiklardagi ekspertlarni olib tashlang yoki ularning algo-savdo ruxsatini o'chiring, aks holda ular ham real pulda savdo boshlaydi.

**B. Depozit tushgach, bitim ochmasdan**
Bot hisob panelida (HISOB #2) quyidagilar chiqishi kerak:
- Balans: depozit miqdori, Equity xuddi shuncha.
- 30 kun Sof P&L: **$+0.00**, Win-Rate **0%**, Max DD **$0.00 (0.0%)**.

Depozit foyda bo'lib ko'rinsa, nimadir noto'g'ri, menga yozing.

**C. Bitta qo'lda bitim**
MT5 da qo'lda **0.01 lot** bitim oching (SL va TP bilan), so'ng botda hisob panelini oching va yonma-yon solishtiring:

| Bot | MT5 (Asboblar paneli, Savdo) | Mos kelishi kerak |
|-----|------------------------------|-------------------|
| Balans | Balans | to'liq |
| Equity | Equity | to'liq |
| Margin va Free Margin | Marja va Erkin marja | to'liq |
| Margin Level | Marja darajasi | to'liq |
| Floating P&L ($) | Foyda | to'liq (narx harakatlanadi, bir lahza farq bo'lishi mumkin) |
| Ochiq bitimlar | pozitsiya soni, lot, SL, TP | to'liq |
| Kunlik P&L | yopilgan bitim bo'lmasa, Floating bilan bir xil | to'liq |

**D. Bitimni yoping va solishtiring**
- Bot: bitimlar **1** ta, Sof P&L = MT5 Tarix (History) dagi shu bitimning natijasi (foyda + swap + komissiya).
- Zarar bo'lsa: Win-Rate **0%**, Max DD = zarar miqdori va u depozitga nisbatan foizda (masalan $2 zarar / $70 = 2.9%).
- Foyda bo'lsa: Win-Rate **100%**, Profit Factor **99.99** (zarar hali yo'q degani).
- Kunlik satr: `(-2.86% / Limit -3.0%)` ko'rinishida. Limitga yetsa, yangi savdo bloklanadi.

**Farq qilishi normal bo'lgan joylar:** "Bugun" UTC bo'yicha (Toshkent vaqti bilan soat 05:00 da boshlanadi, XM server vaqti ham boshqa). Max DD yopilgan bitimlar va hozirgi suzuvchi zarar bo'yicha hisoblanadi.

**E. Avto-savdoni yoqish**
Faqat B-D o'tgandan keyin. Birinchi kunlarda signal xabaridagi "MT5 Real Lot" qatoriga qarang. Lot chiqmasa, sababi shu qatorda yoziladi.

Eslatma: Telegramdagi **Test Signal** tugmasi qotirilgan narxlardan (1.0500 / 1.0480) foydalanadi. EUR/USD hozir boshqa narxda bo'lsa, bu tugma bitimni risk himoyasi yoki MT5 tomonidan rad ettiradi. Bu normal. Real tekshiruv uchun C bandidagi qo'lda bitimdan foydalaning.

## 5. Xabarlar va nima qilish kerak

| Xabar | Ma'nosi | Chora |
|-------|---------|-------|
| `Lot hisoblanmadi: ... minimal lot ... sig'maydi` | Shu depozit va SL da 0.01 lot ham riskdan oshadi | 3-bo'limdagi chiqish yo'llari |
| `Risk limiti: 0.06 lot SL da $12.00 (17.1%) yo'qotadi, limit 3.0%` | Berilgan lot shu hisob uchun juda katta | Lotni kamaytiring yoki 1-click tugmasi bilan har hisobga o'z lotini hisoblating |
| `Kunlik zarar limiti (3.0%) ga yetildi` | Bugungi zarar limitga yetdi | Ertaga davom eting, yoki limitni Telegramdan o'zgartiring |
| `... bo'yicha ochiq pozitsiya bor (1/1), takroriy kirish bloklandi` | Shu juftlik va yo'nalishda pozitsiya bor (boshqa magic ham hisoblanadi) | `mt5_max_pos_per_symbol` ni o'zgartiring |
| `Avto-savdo ochilmadi (hisob N): ...` | Faqat shu hisobda ochilmadi, qolgan hisoblar mustaqil | Sababni o'qing (lot, limit, takroriy, spread) |
| `Kutilmagan xato: ...` | Shu hisobda kutilmagan istisno bo'ldi, qolganlari davom etdi | Logni (`logger.exception`) ko'ring |
| `MT5 rad etdi (10027)` | Algotreyding o'chiq | MT5 da Algotreyding tugmasini yoqing |
| `SL belgilanmagan` | SL siz bitim ochilmaydi | SL kiriting |

## 6. Ikki hisob bilan avto-savdo

Avto-Savdo yoqilgan va signal sifati chegaradan yuqori bo'lsa, bot **Auto-Copy yoqilgan har bir hisobga** ketma-ket savdo ochadi (faol hisob birinchi). Auto-Copy hisobning boshqaruv panelida (🤖 tugma) yoqiladi yoki o'chiriladi.

Har hisob alohida tekshiriladi, shuning uchun balanslar farq qilsa natija ham farq qiladi:

| Tekshiruv | Qaysi ma'lumot bilan | Misol ($70 va $600 hisob, EUR/USD, 20 pip SL, risk 2%) |
|-----------|----------------------|---------|
| Kunlik zarar limiti | shu hisobning kun boshidagi balansi | $70 hisob taxminan -$2.10 da, $600 hisob -$18 da bloklanadi |
| Takroriy kirish (`mt5_max_pos_per_symbol`) | shu hisobning o'z pozitsiyalari | BUY bor hisob o'tkaziladi, ikkinchisi ochiladi |
| Spread va simvol nomi | shu broker narxi | `XAUUSD` yoki `GOLD` |
| Lot | `min(balans, equity)` shu hisobdan | $600: 0.06 lot, $70: lot chiqmaydi (minimal 0.01 ham riskdan oshadi) |
| Risk himoyasi (`mt5_max_risk_pct`) | shu hisob kapitali | SL ishlaganda 3% dan ko'p yo'qotadigan hajm bloklanadi |

Telegramdagi natija (ikki hisob bo'lsa) hisob raqami bilan chiqadi:
```
🤖 AVTO-SAVDO OCHILDI (hisob 111111): #123 (0.06 Lot @ 1.1002)
⚠️ Avto-savdo ochilmadi (hisob 222222): Lot hisoblanmadi: minimal lot (0.01) ham sig'maydi ...
ℹ️ Auto-BU/Partial faqat faol hisobdagi bitimlar uchun ishlaydi.
```

**Muhim:**
- **Auto-BU / 50% Partial faqat faol hisobdagi bitimlarga ishlaydi.** Monitor faqat ulangan hisobning pozitsiyalarini ko'radi. Ikkinchi hisobdagi bitim SL/TP bilan ochiladi, lekin BU va qisman yopishni qo'lda bajarasiz (🛡 BU / ❌ Yopish tugmalari hisob panelida).
- **Hisoblar ketma-ket ishlanadi:** har almashish bir necha soniya oladi, shuning uchun ikkinchi hisob biroz boshqa narxdan kiradi. Lot shu narx bo'yicha qayta hisoblanadi, risk to'g'ri qoladi.
- **Qulf:** hisob almashayotgan paytda boshqa so'rovlar (monitor, Telegram tugmalari) navbat kutadi, shuning uchun noto'g'ri hisobga tegmaydi. Bu bir necha soniyalik kechikish bo'lishi mumkin.
- **Algotreyding** har terminalda alohida yoqilgan bo'lishi kerak; aks holda shu hisobda `10027` xatosi chiqadi.
- **BU / Yopish tugmalari** (hisob panelidagi) hisobga ulanolmasa, hech narsa bajarmaydi (avval ular ulanmay turib faol hisobning shu raqamli bitimiga tegishi mumkin edi).

**Birinchi tekshiruv.** Real hisobni ($70) avval Auto-Copy 🔴 qilib qo'ying va demo hisobda bitta signalni kuzating. Natijaga ishonch hosil qilgach, real hisobda Auto-Copy ni yoqing.

## 7. Hozircha o'zgartirilmagan joylar

- Kun chegarasi UTC yarim tuni; broker server vaqti boshqacha.
- Bitimlar jadvali (`add_mt5_trade`) hisob raqamini saqlamaydi, shuning uchun kuzatuvga faqat faol hisob bitimlari yoziladi.
- Bitta terminalda hisob almashtirish (`mt5.login`) vaqtincha hisobni o'zgartiradi. Parallel hisoblar uchun har biriga alohida terminal yo'li bering.
- MT5 parollari `mt5_accounts` jadvalida ochiq matn bo'lib saqlanadi.
- `position_sizer.py` dagi statik pip qiymatlari faqat signal matnidagi taxminiy lot uchun.
- Signal tugmasi eskirmaydi: bir necha soatlik signalni bossangiz ham, u hozirgi narxda ochiladi (risk himoyasi baribir ishlaydi).

## 8. ARCHITECTURE.md ga qo'shish uchun

```markdown
## MT5 risk va statistika
| Modul | Fayl | Vazifa |
|-------|------|--------|
| Statistika | utils/mt5_stats.py | Sof funksiyalar: deallar, Win-Rate/PF, Max DD, kunlik P&L |
| Lot va risk | utils/lot_sizing.py | Lotni pastga yaxlitlash, risk tekshiruvi |
| MT5 mijoz | utils/mt5_client.py | open_trade(risk_perc) har hisob kapitali bilan; kunlik limit; RLock; account_session; open_trade_all_accounts(check_duplicates) |
| Oqim | core/manager.py | Avto-savdo Auto-Copy yoqilgan har hisobga risk_perc bilan; natija hisob bo'yicha |

Invariantlar: depozit/yechish hech qachon P&L ga kirmaydi; lot riskdan oshmaydi;
minimal lot sig'masa savdo ochilmaydi; MT5 ga tegadigan hamma chaqiruv bitta RLock ostida
(hisob almashish atomik); har hisob o'z kapitali va o'z pozitsiyalari bo'yicha tekshiriladi.
```
