# Telegram botlar (GitHub Actions)

Server va pulsiz ishlaydi. Har kuni (Toshkent vaqti):

| Vaqt | Nima |
|---|---|
| ~08:05 | Yo'l belgisi posti (rasm + ma'lumot) |
| ~09:00 | Kun hikmati (sana + tarixda bugun) — 93-mavzuga |
| ~10:05 | Kunlik qoida: xodimlar uchun 1 ta ichki qoida (AI siz, hujjatdagidek) |
| ~20:05 | Yo'l belgisi posti (rasm + ma'lumot) |

GitHub jadvali bir necha daqiqa kechikishi mumkin.

## Fayllar

- `bot/` — Python skriptlar (tashqi kutubxona kerak emas).
- `data/yol_belgilari.csv` — 261 ta belgi va ularning holati (`kutilmoqda` / `yuborildi` / `rasm_yoq`). Bot har safar keyingi `kutilmoqda` ni oladi va yuborgach `yuborildi` qiladi (o'zi saqlaydi).
- `data/yhq_matn.csv` — YHQ matnlari (8 bo'lim). AI postni faqat shu matnga tayanib yozadi.
- `.github/workflows/` — ishga tushirish jadvali.

## Sozlash (bir marta, ~15 daqiqa)

1. **github.com** da bepul hisob oching va **New repository** bosing. Nomi: `telegram-botlar`. **Private** (yopiq) ni tanlang.
2. **Fayllarni yuklang:** repozitoriyda **Add file → Upload files**. Zipni ochib, ichidagi hamma narsani (`.github`, `bot`, `data`, `README.md`) sudrab tashlang. Agar `.github` papkasi yuklanmasa: **Add file → Create new file**, nom maydoniga `.github/workflows/yol-belgisi.yml` deb yozing, faylning ichini nusxalab qo'ying; `kun-hikmati.yml` uchun ham shunday.
3. **Maxfiy kalitlar:** Settings → Secrets and variables → Actions → **Secrets** → New repository secret:
   - `TELEGRAM_BOT_TOKEN` — bot tokeni (BotFather'da eskisini **Revoke** qilib, yangisini oling).
   - `GEMINI_API_KEY` — https://aistudio.google.com/apikey dan bepul kalit.
4. **Sozlamalar:** o'sha joyda **Variables** → New repository variable:
   - `SIGN_CHAT_ID` = `-1002475433505`
   - `SIGN_THREAD_ID` = `4`
   - `HIKMAT_CHAT_ID` = kun hikmati guruhining ID si (kiritilmaguncha kun hikmati ishlamaydi)
   - `HIKMAT_THREAD_ID` = (ixtiyoriy) agar guruhda mavzular bo'lsa, mavzu raqami
5. **Saqlash ruxsati:** Settings → Actions → General → Workflow permissions → **Read and write permissions** → Save. (Bot belgi holatini shu yerga yozadi.)

## Sinash

Actions → **Yo'l belgisi posti** → Run workflow → "Sinov" katagini **belgilab** ishga tushiring. Telegramga hech narsa yuborilmaydi, faqat tayyor post matni jurnalda ko'rinadi. Yaxshi chiqsa, katakni belgilamasdan yana ishga tushirsangiz, haqiqiy post ketadi va keyingi belgi `yuborildi` bo'ladi.

Kun hikmati ham xuddi shunday sinaladi (guruh ID kiritilmagan bo'lsa ham, sinov rejimida ishlaydi).

## n8n'dan o'tishda

- GitHub'dan birinchi haqiqiy post chiqishidan oldin n8n Cloud'dagi yo'l belgisi workflowini **o'chiring**, aks holda ikkita post chiqadi.
- n8n'dagi `yol_belgilari` jadvalida `yuborildi` bo'lgan belgilar soni bu CSV bilan bir xil bo'lishi kerak. n8n o'chirilguncha yuborgan postlar CSV'da yo'q bo'lsa, ularni `holat` ustunida `yuborildi` ga o'zgartiring (yoki menga ayting).

## Muammo bo'lsa

- Ishga tushish xato bersa, GitHub repozitoriy egasiga email yuboradi.
- Gemini bepul limiti tugasa, skript ikkinchi modelga o'tadi (`GEMINI_MODELS` o'zgaruvchisi orqali o'zgartiriladi).
- Belgi rasmi Wikimedia'da topilmasa, o'sha belgi `rasm_yoq` bo'ladi va keyingisi yuboriladi.


## Kunlik qoida (xodimlar uchun ichki qoidalar)

- Har kuni ~10:05 da guruhning **679-mavzusiga** 1 ta qoida yuboriladi (`data/kunlik_qoidalar.json`, 99 ta noyob qoida).
- Qoidalar takrorlanmaydi; 99 kundan keyin yangi davra boshlanadi. Holat `data/kunlik_qoida_holat.json` da saqlanadi (bot o'zi commit qiladi).
- Matn hujjatdagidek beriladi, AI ishlatilmaydi.
- Uzun qoida (3500 belgidan ortiq) bir nechta xabarga bo'linadi, kesilmaydi.
- Bir kunda ikkinchi marta yuborilmaydi (qo'lda "Run workflow" bosilsa ham). Majburan yuborish: "Bugun yuborilgan bo'lsa ham yana yuborish" katagi.
- Sozlamalar (ixtiyoriy, GitHub Variables): `KUNLIK_CHAT_ID` (standart `-1002475433505`), `KUNLIK_THREAD_ID` (standart `679`), `BOT_USERNAME` (postga "Savolingiz bormi? @bot" qatorini qo'shadi).
- Sinash: Actions -> Kunlik qoida -> Run workflow -> "Sinov" katagi belgilangan.


## Kun hikmati

- Har kuni ~09:00 da guruhning **93-mavzusiga** (t.me/c/2475433505/93) yuboriladi.
- Matn `data/kun_tarixi.json` ro'yxatidan olinadi (hozir 15-dekabrdan 15-yanvargacha): "sana - nom" va izoh, AI siz. Yangi kunlar qo'shish uchun shu faylga `"OY-KUN": {"nom": ..., "izoh": ...}` yozuvini qo'shing.
- Ro'yxatda bugun uchun yozuv bo'lmasa, bot Vikipediya va Gemini orqali post tayyorlaydi.
- Sinash: Actions -> Kun hikmati -> Run workflow. "Sinov" katagi: faqat jurnalda ko'rsatadi. "Sinov guruhiga" katagi: bot sinov guruhiga yuboradi.
- Sozlamalar (ixtiyoriy, GitHub Variables): `HIKMAT_CHAT_ID` (standart `-1002475433505`), `HIKMAT_THREAD_ID` (standart `93`), `SINOV_CHAT_ID` (standart `-1004476943709`).
