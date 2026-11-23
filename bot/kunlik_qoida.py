"""Kunlik qoida: har kuni guruhning belgilangan mavzusiga xodimlar uchun 1 ta ichki qoida yuboriladi.

Qoidalar takrorlanmaydi: hammasi aylanib chiqqach, yangi davra boshlanadi.
Matn hujjatdagidek (so'zma-so'z) beriladi, AI ishlatilmaydi, Gemini limiti sarflanmaydi.
Holat data/kunlik_qoida_holat.json ichida saqlanadi (GitHub'ga o'zi commit qilinadi).
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(__file__))
from common import TelegramError, env, now_tashkent, send_message  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES_JSON = os.path.join(ROOT, "data", "kunlik_qoidalar.json")
STATE_JSON = os.path.join(ROOT, "data", "kunlik_qoida_holat.json")

DEFAULT_CHAT_ID = "-1002475433505"
DEFAULT_THREAD_ID = "679"
MESSAGE_LIMIT = 3800  # Telegram matn chegarasi 4096


def load_rules():
    with open(RULES_JSON, encoding="utf-8") as f:
        return json.load(f)


def load_state():
    try:
        with open(STATE_JSON, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    state.setdefault("used", [])
    state.setdefault("cycle", 1)
    state.setdefault("day", 0)
    state.setdefault("last_date", "")
    return state


def save_state(state):
    tmp = STATE_JSON + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_JSON)


def pick(state, rules, rng=random):
    ids = [r["id"] for r in rules]
    left = [i for i in ids if i not in state["used"]]
    if not left:  # hammasi aylanib chiqdi: yangi davra
        state["used"] = []
        state["cycle"] += 1
        left = ids
    rid = rng.choice(left)
    return next(r for r in rules if r["id"] == rid)


def format_post(rule, n, total, bot_username=""):
    band = f", {rule['raqam']}-band" if rule.get("raqam") else ""
    lines = [f"📋 Kun qoidasi  ({n}/{total})", "", f"🏷 {rule['bolim']}{band}", "", rule["matn"].strip()]
    if rule.get("jarima"):
        lines += ["", f"⚠️ Jarima: {rule['jarima']}"]
    if rule.get("bonus"):
        lines += ["", f"🎁 Bonus: {rule['bonus']}"]
    if rule.get("izoh"):
        lines += ["", f"💬 Izoh: {rule['izoh']}"]
    lines += ["", "✅ Qoidaga amal qilish hammamiz uchun qulay ish muhitini yaratadi."]
    if bot_username:
        lines += [f"❓ Savolingiz bormi? @{bot_username} ga yozing."]
    return "\n".join(lines)


def split_message(text, limit=MESSAGE_LIMIT):
    """Uzun matnni gap oxirida bir necha xabarga bo'ladi (hech narsa kesilmaydi)."""
    parts = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind(". ", 0, limit) + 1, text.rfind("; ", 0, limit) + 1)
        if cut < limit * 0.5:
            cut = text.rfind(" ", 0, limit)
        if cut < limit * 0.5:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    parts.append(text)
    return parts


def main():
    dry_run = env("DRY_RUN", "0") == "1"
    force = env("FORCE", "0") == "1"
    chat_id = env("KUNLIK_CHAT_ID", DEFAULT_CHAT_ID)
    thread_id = env("KUNLIK_THREAD_ID", DEFAULT_THREAD_ID)
    bot_username = env("BOT_USERNAME")

    rules = load_rules()
    state = load_state()
    today = now_tashkent().strftime("%Y-%m-%d")

    if not dry_run and not force and state["last_date"] == today:
        print(f"Bugun ({today}) qoida allaqachon yuborilgan, ikkinchi marta yuborilmaydi.")
        return

    # Sinov rejimida holat o'zgarmasligi uchun nusxa bilan ishlaymiz
    work = json.loads(json.dumps(state)) if dry_run else state
    rule = pick(work, rules)
    n = len(work["used"]) + 1
    parts = split_message(format_post(rule, n, len(rules), bot_username))
    print(f"Tanlandi: {rule['bolim']} #{rule['raqam']} ({n}/{len(rules)}, davra {work['cycle']}), xabarlar soni: {len(parts)}")
    for i, p in enumerate(parts, 1):
        print(f"--- xabar {i}/{len(parts)} ({len(p)} belgi) ---\n{p}")
    if dry_run:
        print("\nSINOV REJIMI: Telegramga yuborilmadi, holat o'zgarmadi.")
        return

    sent = 0
    try:
        for p in parts:
            send_message(chat_id, thread_id, p)
            sent += 1
    finally:
        if sent:  # hech bo'lmasa bir qismi ketgan bo'lsa, qoida qayta yuborilmasin
            state["used"].append(rule["id"])
            state["day"] += 1
            state["last_date"] = today
            save_state(state)
            print("Yuborildi va holat saqlandi.")


if __name__ == "__main__":
    try:
        main()
    except TelegramError as e:
        raise SystemExit(str(e))
