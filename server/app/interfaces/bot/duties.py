"""/duties in the team bot: team jobs that go round a list of members on a repeating schedule.

Everyone sees the duties and who has the next dates. Managers add one (name → schedule → people, tapped in turn
order), swap a date to someone else, mark a date off (the turns move to the next one), change the people and their order, the schedule or the name, or delete it."""
import re
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from ..deps import S
from .fmt import esc
from .i18n import t
from .matches import _chat, _d, _iso, ask, day_label, schedule_line
from .render import edit, is_private, kb, say
from .run import call
from .state import del_state, get_state, set_state
from .team import allow, broadcast, group_lang, input_key, open_picker, tid

router = Router()
SKIP_REASONS = ("holiday", "rain", "pitch")  # why a date is off, one tap; worded like a cancelled match's


def new_key(ev) -> str:
    """The duty being set up (name, then schedule, then people), or the one whose schedule is being changed."""
    return f"dun:{ev.bot.id}:{_chat(ev)}"


async def put(ev, text: str, markup=None) -> None:
    """Change the menu a button is on; after a typed reply, send it as a new message."""
    await (edit(ev, text, markup) if isinstance(ev, CallbackQuery) else say(ev, text, reply_markup=markup))


def when_text(lang: str, x: dict) -> str:
    return t(lang, "du.ongoing") if x["every"] == "ongoing" else "🔁 " + schedule_line(lang, x)[2:]


def duty_block(lang: str, x: dict) -> str:
    lines = [f"<b>{esc(x['name'])}</b> · {when_text(lang, x)}",
             t(lang, "du.order") + " → ".join(f"{i}. {esc(m['name'])}" for i, m in enumerate(x["members"], 1))]
    dated = []  # (date, line): the turn still running, the dates off and the coming turns
    if x.get("current"):
        c = x["current"]
        dated.append((c["day"], f"• {day_label(lang, date.fromisoformat(c['day']))}: <b>{esc(c['name'])}</b>"
                     + (" 🔁" if c["swapped"] else "") + " " + t(lang, "du.current")))
    dated += [(o["day"], f"• {day_label(lang, date.fromisoformat(o['day']))}: {off_text(lang, o['note'])}") for o in x.get("off") or []]
    dated += [(n["day"], f"• {day_label(lang, date.fromisoformat(n['day']))}: <b>{esc(n['name'])}</b>"
               + (" 🔁" if n["swapped"] else "")) for n in x["next"]]
    lines += [line for _, line in sorted(dated, key=lambda d: d[0])]
    if x["every"] == "ongoing":  # no turns: everyone on it holds it at once
        hs = x.get("holders") or []
        lines[1:] = [t(lang, "du.holders")] + [f"• <b>{esc(h['name'])}</b> ({t(lang, 'du.since', d=_dm(h['since']))})" for h in hs] \
            if hs else [t(lang, "du.no_holder")]
    return "\n".join(lines)


def off_text(lang: str, note: str | None) -> str:
    """'⏸ off (Holiday)': a date nobody does the duty."""
    return t(lang, "du.off") + (f" ({esc(note)})" if note else "")


def _dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def list_view(lang: str, v: dict):
    blocks = [duty_block(lang, x) for x in v["duties"]] or [t(lang, "du.empty")]
    text = t(lang, "du.title") + "\n\n" + "\n\n".join(blocks)
    if not v["can_edit"]:
        return text, None
    rows = [[(f"⚙️ {x['name']}"[:60], f"du:v:{x['id']}")] for x in v["duties"]]
    return text + "\n\n" + t(lang, "du.help"), kb(*rows, [(t(lang, "du.btn_add"), "du:n")])


def card(lang: str, x: dict):
    i = x["id"]
    cur = [x["current"]] if x.get("current") else []
    swaps = [[((f"🔁 {day_label(lang, date.fromisoformat(n['day']))} · {n['name']}" + (" ⏳" if n in cur else ""))[:60],
                f"du:t:{i}:{n['id']}")] for n in cur + x["next"]]
    if x["every"] == "ongoing":
        swaps = [[(t(lang, "du.btn_release", name=h["name"])[:60], f"du:rl:{i}:{h['member_id']}")] for h in x.get("holders") or []]
        sched = []
    else:
        sched = [(t(lang, "du.btn_sched"), f"du:s:{i}")]
        swaps += [[(t(lang, "du.btn_unskip", day=day_label(lang, date.fromisoformat(o["day"])))[:60],
                    f"du:u:{i}:{_iso(date.fromisoformat(o['day']))}")] for o in x.get("off") or []]
        swaps.append([(t(lang, "du.btn_start"), f"du:sp:{i}")])
    return t(lang, "du.card") + "\n\n" + duty_block(lang, x), kb(
        *swaps, [(t(lang, "du.btn_people"), f"du:m:{i}"), *sched],
        [(t(lang, "du.btn_rename"), f"du:r:{i}"), (t(lang, "du.btn_delete"), f"du:d:{i}")],
        [(t(lang, "btn.back"), "du:l")])


async def show_list(ev, entry, lang, edit_in_place: bool = False) -> None:
    text, markup = list_view(lang, await call(S.duties.show, tid(entry), ev.from_user.id))
    await (edit(ev, text, markup) if edit_in_place else say(ev, text, reply_markup=markup))


@router.message(Command("duties"))
async def cmd_duties(message: Message, entry, lang):
    if not is_private(message):
        return
    await show_list(message, entry, lang)


def weekday_kb(lang: str, prefix: str):
    b = [(t(lang, f"mt.wd{i}"), f"{prefix}{i}") for i in range(7)]
    return kb(b[:4], b[4:], [(t(lang, "btn.cancel"), "du:x")])


async def people_picker(ev, entry, lang, data: dict, selected: list[int]) -> None:
    """Who does the duty: tap people in turn order (the number shows each one's place)."""
    members = [m for m in await call(S.members.list_members, tid(entry), ev.from_user.id) if m["status"] == "active"]
    if not members:
        await say(ev, t(lang, "err.no_members"))
        return
    have = {m["id"] for m in members}
    await open_picker(ev, lang, {"kind": "duty", "title": t(lang, "du.pick", name=esc(data["name"])),
                                 "options": [{"id": m["id"], "label": m["name"]} for m in members],
                                 "selected": [i for i in selected if i in have], "data": data})


async def schedule_done(ev, entry, lang, sched: dict) -> None:
    """The schedule is chosen: a new duty goes on to its people; an existing one gets the new schedule."""
    st = get_state(new_key(ev)) or {}
    del_state(new_key(ev))
    if st.get("id"):
        x = await call(S.duties.update, tid(entry), ev.from_user.id, st["id"], schedule=sched)
        text, markup = card(lang, x)
        await put(ev, t(lang, "du.saved") + "\n\n" + text, markup)
        return
    if not st.get("name"):
        await put(ev, t(lang, "err.menu_expired"))
        return
    await put(ev, t(lang, "du.sched_chosen", name=esc(st["name"]), when=when_text(lang, sched)))
    await people_picker(ev, entry, lang, {"name": st["name"], "schedule": sched}, [])


async def skip_done(ev, entry, lang, turn_id: int, note: str | None) -> None:
    """The date is off: show the card with the turns moved on, and tell the followers."""
    r = await call(S.duties.skip, tid(entry), ev.from_user.id, turn_id, note)
    def said(lg):
        return t(lg, "du.skipped", name=esc(r["name"]), day=day_label(lg, date.fromisoformat(r["day"])),
                 note=f" ({esc(r['note'])})" if r["note"] else "", who=esc(r["who"]),
                 to_day=day_label(lg, date.fromisoformat(r["to_day"])))
    text, markup = card(lang, r["duty"])
    await put(ev, said(lang) + "\n\n" + text, markup)
    await broadcast(entry, said(group_lang(entry)))


async def ask_every(ev, lang, ongoing: bool = True) -> None:
    """How it repeats; a new duty may also be long-term (no dates: everyone on it holds it until taken off)."""
    rows = [[(t(lang, "mt.btn_weekly"), "du:e:weekly"), (t(lang, "mt.btn_biweekly"), "du:e:biweekly")],
            [(t(lang, "mt.btn_monthly"), "du:e:monthly")]]
    if ongoing:
        rows.append([(t(lang, "du.btn_ongoing"), "du:e:ongoing")])
    await put(ev, t(lang, "du.ask_every_new" if ongoing else "du.ask_every"), kb(*rows, [(t(lang, "btn.cancel"), "du:x")]))


@router.callback_query(F.data.regexp(r"^du:(\w+)(?::(\w+))?(?::(\w+))?$").as_("m"))
async def on_duties(cq: CallbackQuery, m: re.Match, entry, lang):
    action, a, b = m.group(1), m.group(2), m.group(3)
    team, user = tid(entry), cq.from_user.id
    if action == "l":
        await cq.answer()
        await show_list(cq, entry, lang, edit_in_place=True)
        return
    if not await allow(cq, entry, lang, "manager"):
        return
    await cq.answer()
    if action == "x":
        del_state(new_key(cq))
        await edit(cq, t(lang, "cancelled"))
    elif action == "v" and a:
        await edit(cq, *card(lang, await call(S.duties.get, team, user, int(a))))
    elif action == "n":
        del_state(new_key(cq))
        await ask(cq, lang, {"type": "du_name"}, t(lang, "du.ask_name"), "Tìm đối")
    # swapping one date: pick who does it instead
    elif action == "t" and a and b:
        x = await call(S.duties.get, team, user, int(a))
        n = next((n for n in ([x["current"]] if x.get("current") else []) + x["next"] if n["id"] == int(b)), None)
        if not n:
            await edit(cq, t(lang, "err.menu_expired"))
            return
        members = [p for p in await call(S.members.list_members, team, user)
                   if p["status"] == "active" and p["id"] != n["member_id"]]
        order = {p["id"]: i for i, p in enumerate(x["members"])}
        members.sort(key=lambda p: (order.get(p["id"], 999), p["name"].casefold()))  # the duty's people first
        btn = [(p["name"][:30], f"du:w:{b}:{p['id']}") for p in members]
        await edit(cq, t(lang, "du.ask_swap", name=esc(x["name"]), day=day_label(lang, date.fromisoformat(n["day"])),
                         who=esc(n["name"])),
                   kb([(t(lang, "du.btn_skip"), f"du:k:{a}:{b}")],
                      *[btn[i:i + 2] for i in range(0, len(btn), 2)], [(t(lang, "btn.back"), f"du:v:{a}")]))
    # the date is off (a holiday…): pick or type why, then this turn and the later ones move to the next date
    elif action == "k" and a and b:
        x = await call(S.duties.get, team, user, int(a))
        n = next((n for n in ([x["current"]] if x.get("current") else []) + x["next"] if n["id"] == int(b)), None)
        if not n:
            await edit(cq, t(lang, "err.menu_expired"))
            return
        why = [(t(lang, f"mt.reason_{r}"), f"du:kr:{b}:{r}") for r in SKIP_REASONS]
        await edit(cq, t(lang, "du.ask_skip", name=esc(x["name"]), day=day_label(lang, date.fromisoformat(n["day"])),
                         who=esc(n["name"])),
                   kb(why[:2], [why[2], (t(lang, "mt.reason_other"), f"du:kr:{b}:other")],
                      [(t(lang, "du.skip_none"), f"du:kr:{b}:none")], [(t(lang, "btn.back"), f"du:v:{a}")]))
    elif action == "kr" and a and b == "other":
        await ask(cq, lang, {"type": "du_skip", "id": int(a)}, t(lang, "du.ask_skip_why"), "Nghỉ lễ")
    elif action == "kr" and a and (b == "none" or b in SKIP_REASONS):
        note = None if b == "none" else t(group_lang(entry), f"mt.reason_{b}").split(" ", 1)[1]  # without its emoji
        await skip_done(cq, entry, lang, int(a), note)
    elif action == "u" and a and b:
        r = await call(S.duties.unskip, team, user, int(a), _d(b))
        def said(lg):
            return t(lg, "du.unskipped", name=esc(r["name"]), day=day_label(lg, date.fromisoformat(r["day"])), who=esc(r["who"] or "—"))
        text, markup = card(lang, r["duty"])
        await edit(cq, said(lang) + "\n\n" + text, markup)
        await broadcast(entry, said(group_lang(entry)))
    elif action == "w" and a and b:
        r = await call(S.duties.swap, team, user, int(a), int(b))
        day = day_label(lang, date.fromisoformat(r["day"]))
        said = t(lang, "du.swapped", day=day, to=esc(r["to"]), frm=esc(r["from"]))
        if r["other_day"]:
            said += "\n" + t(lang, "du.swapped_back", frm=esc(r["from"]), to=esc(r["to"]),
                             day=day_label(lang, date.fromisoformat(r["other_day"])))
        text, markup = card(lang, r["duty"])
        await edit(cq, said + "\n\n" + text, markup)
    # the rotation starts again from someone (e.g. the first did it early): pick who
    elif action == "sp" and a:
        x = await call(S.duties.get, team, user, int(a))
        btn = [(f"{n}. {p['name']}"[:30], f"du:sf:{a}:{p['id']}") for n, p in enumerate(x["members"], 1)]
        await edit(cq, t(lang, "du.ask_start", name=esc(x["name"])),
                   kb(*[btn[i:i + 2] for i in range(0, len(btn), 2)], [(t(lang, "btn.back"), f"du:v:{a}")]))
    elif action == "sf" and a and b:
        r = await call(S.duties.start_from, team, user, int(a), int(b))
        text, markup = card(lang, r["duty"])
        await edit(cq, t(lang, "du.started", who=esc(r["who"])) + "\n\n" + text, markup)
    # someone no longer holds a long-term duty
    elif action == "rl" and a and b:
        r = await call(S.duties.release, team, user, int(a), int(b))
        text, markup = card(lang, r["duty"])
        await edit(cq, t(lang, "du.released", name=esc(r["name"]), who=esc(r["who"])) + "\n\n" + text, markup)
        G = group_lang(entry)
        left = ", ".join(esc(h["name"]) for h in r["duty"].get("holders") or []) or "—"
        await broadcast(entry, t(G, "du.released", name=esc(r["name"]), who=esc(r["who"])) + "\n" + t(G, "du.now_held", who=left))
    # people and their order: the picker opens with the current order ticked
    elif action == "m" and a:
        x = await call(S.duties.get, team, user, int(a))
        await people_picker(cq, entry, lang, {"name": x["name"], "id": x["id"]}, [p["id"] for p in x["members"]])
    elif action == "s" and a:
        set_state(new_key(cq), {"id": int(a)}, 900)
        await ask_every(cq, lang, ongoing=False)
    elif action == "r" and a:
        await ask(cq, lang, {"type": "du_rename", "id": int(a)}, t(lang, "du.ask_name"), "Tìm đối")
    elif action == "d" and a:
        x = await call(S.duties.get, team, user, int(a))
        await edit(cq, t(lang, "du.confirm_delete", name=esc(x["name"])),
                   kb([(t(lang, "btn.yes_delete"), f"du:dy:{a}"), (t(lang, "btn.cancel"), f"du:v:{a}")]))
    elif action == "dy" and a:
        r = await call(S.duties.delete, team, user, int(a))
        await edit(cq, t(lang, "du.deleted", name=esc(r["name"])))
        await show_list(cq, entry, lang)
    # the schedule, like a match calendar's; or long-term, no dates
    elif action == "e" and a == "ongoing":
        await schedule_done(cq, entry, lang, {"every": "ongoing"})
    elif action == "e" and a in ("weekly", "biweekly"):
        await edit(cq, t(lang, "mt.ask_weekday"), weekday_kb(lang, f"du:wd:{a}:"))
    elif action == "e" and a == "monthly":
        nth = [(t(lang, "mt.nth", n=k), f"du:nt:{k}") for k in (1, 2, 3, 4)]
        await edit(cq, t(lang, "mt.ask_nth"), kb(nth[:2], nth[2:], [(t(lang, "mt.nth_last"), "du:nt:9")],
                                                 [(t(lang, "mt.btn_mday"), "du:md")], [(t(lang, "btn.cancel"), "du:x")]))
    elif action == "nt" and a:
        await edit(cq, t(lang, "mt.ask_weekday"), weekday_kb(lang, f"du:mw:{a}:"))
    elif action == "mw" and a and b is not None:
        await schedule_done(cq, entry, lang, {"every": "monthly", "nth": -1 if a == "9" else int(a), "weekday": int(b)})
    elif action == "md":
        await ask(cq, lang, {"type": "du_mday"}, t(lang, "mt.ask_mday"), "15")
    elif action == "wd" and a == "weekly" and b is not None:
        await schedule_done(cq, entry, lang, {"every": "weekly", "weekday": int(b)})
    elif action == "wd" and a == "biweekly" and b is not None:
        today = date.today()
        first = today + timedelta(days=(int(b) - today.weekday()) % 7)
        await edit(cq, t(lang, "mt.ask_anchor"), kb([(day_label(lang, d), f"du:an:{_iso(d)}") for d in (first, first + timedelta(days=7))],
                                                    [(t(lang, "btn.cancel"), "du:x")]))
    elif action == "an" and a:
        await schedule_done(cq, entry, lang, {"every": "biweekly", "anchor": _d(a), "weekday": _d(a).weekday()})


async def duty_picked(cq: CallbackQuery, entry, lang, st: dict) -> None:
    """The picker's ✅: a new duty is saved, or an existing one gets its new people and order."""
    dt, ids = st["data"], st["selected"]
    if dt.get("id"):
        x = await call(S.duties.update, tid(entry), cq.from_user.id, dt["id"], member_ids=ids)
    else:
        x = await call(S.duties.add, tid(entry), cq.from_user.id, dt["name"], ids, **dt["schedule"])
    text, markup = card(lang, x)
    await edit(cq, t(lang, "du.saved") + "\n\n" + text, markup)


def _mine(message: Message) -> bool:
    if not message.text or message.text.startswith("/"):
        return False
    st = get_state(input_key(message.bot.id, message.chat.id))
    return bool(st) and str(st.get("type", "")).startswith("du_")


@router.message(F.text, _mine)
async def on_reply(message: Message, entry, lang):
    key = input_key(message.bot.id, message.chat.id)
    st = get_state(key)
    del_state(key)
    if not await allow(message, entry, lang, "manager"):
        return
    text, kind = message.text.strip(), st["type"]
    if kind == "du_name":
        name = " ".join(text.split())
        if not 1 <= len(name) <= 60:
            await ask(message, lang, st, t(lang, "err.duty_name") + "\n\n" + t(lang, "du.ask_name"), "Tìm đối")
            return
        set_state(new_key(message), {"name": name}, 900)
        await ask_every(message, lang)
    elif kind == "du_rename":
        x = await call(S.duties.update, tid(entry), message.from_user.id, st["id"], name=text)
        text_, markup = card(lang, x)
        await message.answer(t(lang, "du.saved") + "\n\n" + text_, reply_markup=markup)
    elif kind == "du_skip":
        await skip_done(message, entry, lang, st["id"], text)
    elif kind == "du_mday":
        if not text.isdigit() or not 1 <= int(text) <= 31:
            await ask(message, lang, st, t(lang, "err.invalid") + "\n\n" + t(lang, "mt.ask_mday"), "15")
            return
        await schedule_done(message, entry, lang, {"every": "monthly", "mday": int(text)})
