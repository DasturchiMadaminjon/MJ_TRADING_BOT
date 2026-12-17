# Titan bilim bazasi: tayyor fayllar (sun'iy intellekt o'qishi uchun)

Bu paket `bilim_bazasi/` papkasiga qo'yiladigan 4 ta matn faylidan iborat. Hammasi UTF-8 `.txt`, har bir sahifa `[Manba nomi, N-bet]` belgisi bilan boshlanadi (RAG bo'laklari shu belgini olib yuradi).

## Tarkib

| Fayl | Nima | Hajm | Bo'lak (taxminan) | To'liqligi |
|---|---|---|---|---|
| `00_SMC_atamalar_xaritasi.txt` | Lug'at: kitobdagi mashina-tarjima atamalari va ingliz atamalari (OB, FVG, BOS, CHoCH, liquidity sweep, premium/discount, killzone) | 4.6 ming belgi | 5 | Claude tuzgan; kitob mazmuni va 4-bet terminologiyasiga tayanadi |
| `01_SMC_darslik_Marcos_Leitao.txt` | SMC darsligi (13 bo'lim), o'zbekcha mashina tarjima | 286 ming belgi | 321 | 317/344 bet matnli; 27 bet sof chizma |
| `02_Simple_Trading_Book_kripto_asoslar.txt` | Kripto savdo bo'yicha umumiy qo'llanma (inglizcha) | 21 ming belgi | 23 | 62/62 bet belgilangan; figuralar bo'limida faqat nomlar |
| `03_Fibo_Engulfing_strategiyasi.txt` | Fibo + engulf sotuv strategiyasi | 3.3 ming belgi | 4 | 5/5 bet, rasmdan qo'lda o'tkazilgan |

Jami: 4 fayl, 315 ming belgi, taxminan 353 bo'lak (`chunk_size=1200`, `overlap=300`).

## Qo'yish tartibi

1. Zip ichidagi `bilim_bazasi/` fayllarini botning `bilim_bazasi/` papkasiga ko'chiring.
2. Bazadan 3 ta rasm-PDF ni (`SMC_TRADING_DARSLIKLAR.pdf`, `Simple-Trading-Book-2.pdf`, `FIBO_STRATEGY_TEXO_TRADE.pdf`) va ularning `_OCR.txt` fayllarini olib tashlang: aks holda bir xil matn indeksga ikki marta kiradi.
3. `python3 build_vectors.py` bilan indeksni qayta quring (Gemini embedding kvotasi sarflanadi).

## Nima qilingan

- OCR: tesseract, til `eng`, 200 dpi. Tuzatish: `q` harfi `g` deb o'qilgan so'zlar (`yugori`, `vagt`, `fagat`) kitobning o'z lug'ati bo'yicha topilib tuzatildi. 536 ta almashtirish `tuzatishlar_jurnali.csv` da (bet, OCR o'qigani, tuzatilgani). Noto'g'ri tuzatish topsangiz, shu jurnaldan qaytarish mumkin.
- Diagramma shovqini (bir-ikki harfli axlat qatorlar) olib tashlandi; uzilgan qatorlar abzasga birlashtirildi; bo'lim sarlavhalari saqlandi.
- Simple Trading Book: bob sarlavhali sahifalar (rasm) matnga qo'shildi.

## Cheklovlar

- Darslik portugalchadan o'zbekchaga mashina tarjimasi: ma'no asosan tushunarli, lekin atamalar noaniq ("Buyurtma bloki", "Nomutanosiblik"). Shuning uchun lug'at fayli bor.
- Chizma ostidagi qisqa izohlar ba'zi betlarda tushib qolgan (27 bet); chizmaning o'zi matnga aylanmaydi.
- OCR xatosiz emas: noyob (bir marta uchragan) so'zlar ulushi taxminan 15% (haqiqiy noyob so'zlar ham shu ichida).
- Kitobning 5-betida mualliflik huquqi eslatmasi bor (ruxsatsiz ko'paytirish va uzatish mumkin emas). Fayllar faqat o'zingizning shaxsiy botingiz uchun; bazani yoki botni boshqalarga tarqatmang va sotmang.
- Bilim bazasi AI ga ma'lumot beradi, qaror qabul qilmaydi. Bu moliyaviy maslahat emas va foyda kafolati emas.

## Ataylab kiritilmagan

| Hujjat | Sabab |
|---|---|
| `Strategiya_5_-_100k_11.pdf` | $5 dan $100k gacha, stop-lossiz o'sish jadvali; botning xavf modeliga zid va AI ni noto'g'ri yo'naltirishi mumkin |
| `legal_broker_soliq_2026.txt` | Savdo signalini baholashga aloqasi yo'q; huquq, soliq va diniy da'volar tekshirilmagan; ichida ko'p qidiruv havolalari bor |
| `smc_asoslari.txt`, `wincalgo_killzone.txt` | Sizning o'z fayllaringiz, o'zgartirilmadi; bazada qoldiring |
