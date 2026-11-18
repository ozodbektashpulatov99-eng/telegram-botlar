"""Kunlik yo'l belgisi posti.

Jadvaldan (data/yol_belgilari.csv) keyingi 'kutilmoqda' belgini oladi,
YHQ matniga tayanib Gemini bilan qisqa o'quv post yozdiradi,
Wikimedia'dan belgi rasmini yuklaydi va rasm+matnni bitta postda yuboradi.
Yuborilgach, belgining holati 'yuborildi' bo'ladi.
"""
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(__file__))
from common import (HttpError, env, gemini_generate, http_request, read_csv,  # noqa: E402
                    send_photo, trim_caption, write_csv)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIGNS_CSV = os.path.join(ROOT, "data", "yol_belgilari.csv")
YHQ_CSV = os.path.join(ROOT, "data", "yhq_matn.csv")

DEFAULT_CHAT_ID = "-1002475433505"
DEFAULT_THREAD_ID = "4"
MAX_SKIPPED = 10  # rasmi topilmagan belgilarni ko'pi bilan shuncha o'tkazib yuboradi

SYSTEM_PROMPT = """Sen O'zbekiston yo'l harakati qoidalari (YHQ) bo'yicha Telegram uchun qisqa o'quv post yozasan. Faqat o'zbek tilida (lotin yozuvi) yoz.

Faqat berilgan YHQ matniga tayan, o'zingdan ma'lumot uydirma. Jarima, modda raqami va javobgarlik haqida yozma.

Post tuzilishi:
1-qator: 🚦 belgi raqami va nomi.
"Nimani anglatadi:" 1-2 gap.
"Qayerda qo'llanadi:" 1-2 gap (qayerga o'rnatilishi, ta'sir doirasi, qaysi hollarda).
"Haydovchi uchun:" 1 gap (nima qilish kerak yoki nima mumkin emas).

Format: oddiy matn, Markdown yoki HTML ishlatma, ozgina emoji bo'lsin. Post 700 belgidan oshmasin. Faqat tayyor post matnini qaytar, boshqa hech narsa yozma."""


def download_sign_image(raqam):
    """Belgi rasmini Wikimedia Commons'dan oladi. Topilmasa None qaytaradi."""
    name = urllib.parse.quote(f"RU_road_sign_{raqam}.svg")
    url = f"https://commons.wikimedia.org/wiki/Special:FilePath/{name}?width=640"
    try:
        _, ctype, body = http_request(url, timeout=45, retries=2)
    except HttpError as e:
        if e.status == 404:
            return None
        raise
    if not ctype.startswith("image/") or not body or len(body) > 9_000_000:
        return None
    return body, ctype


def load_yhq():
    if not os.path.exists(YHQ_CSV):
        raise SystemExit("data/yhq_matn.csv topilmadi. Uni data/ papkasiga qo'ying (README ga qarang).")
    rows, _ = read_csv(YHQ_CSV)
    return {r["guruh"].strip(): r["matn"].strip() for r in rows if r.get("guruh")}


def build_post(row, yhq):
    guruh = row["guruh"].strip()
    matn = yhq.get(guruh)
    if not matn:
        raise SystemExit(f"YHQ matni topilmadi: guruh '{guruh}' (data/yhq_matn.csv).")
    prompt = (f"Bugungi yo'l belgisi: {row['raqam']} - {row['nomi']} (guruhi: {guruh}).\n\n"
              f"Yo'l harakati qoidalaridan tegishli bo'lim matni:\n{matn}")
    return trim_caption(gemini_generate(SYSTEM_PROMPT, prompt))


def main():
    dry_run = env("DRY_RUN", "0") == "1"
    chat_id = env("SIGN_CHAT_ID", DEFAULT_CHAT_ID)
    thread_id = env("SIGN_THREAD_ID", DEFAULT_THREAD_ID)

    rows, fields = read_csv(SIGNS_CSV)
    yhq = load_yhq()

    row, image = None, None
    for _ in range(MAX_SKIPPED + 1):
        row = next((r for r in rows if r["holat"].strip() == "kutilmoqda"), None)
        if row is None:
            print("Yuboriladigan belgi qolmadi (hammasi yuborilgan).")
            return
        image = download_sign_image(row["raqam"].strip())
        if image:
            break
        print(f"{row['raqam']}: rasm topilmadi, 'rasm_yoq' deb belgilanadi va keyingisiga o'tiladi.")
        row["holat"] = "rasm_yoq"
        if not dry_run:
            write_csv(SIGNS_CSV, rows, fields)
        row = None
    if row is None:
        raise SystemExit("Ketma-ket bir nechta belgining rasmi topilmadi, to'xtatildi.")

    post = build_post(row, yhq)
    print(f"Belgi: {row['raqam']} {row['nomi']}\n---\n{post}\n---")
    if dry_run:
        print("SINOV REJIMI: Telegramga yuborilmadi, jadval o'zgarmadi.")
        return

    body, ctype = image
    send_photo(chat_id, thread_id, body, post, filename=f"belgi_{row['raqam']}.png", ctype=ctype)
    row["holat"] = "yuborildi"
    write_csv(SIGNS_CSV, rows, fields)
    print("Yuborildi va jadvalga yozildi.")


if __name__ == "__main__":
    main()
