"""/matches (the team's match calendar) and /contacts (opposing teams), in the team bot.

Everyone can see the matches; managers add, change and cancel them, set repeating calendars and keep the
contacts. Nothing here touches money."""
import re
from datetime import date, timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, ForceReply, Message

from ..deps import S
from ...domain.errors import DomainError
from .fmt import amount_and_title, esc, money, parse_amount, parse_contact, parse_match, parse_phone, show_phone
from .i18n import t
from .render import edit, is_private, kb, say
from .run import call
from .state import del_state, get_state, set_state
from .team import FORCE, allow, broadcast, group_lang, input_key, role, tid

router = Router()
WD = {"vi": ["T2", "T3", "T4", "T5", "T6", "T7", "CN"], "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]}
REASONS = ("rain", "opp", "short", "holiday", "pitch")
PASTE_KEY = "mtp:{}:{}"


def _wd(lang: str, i: int) -> str:
    return WD.get(lang, WD["en"])[i]


def _iso(d: date) -> str:
    return d.strftime("%Y%m%d")


def _d(s: str) -> date:
    return date(int(s[:4]), int(s[4:6]), int(s[6:8]))


def day_label(lang: str, d: date) -> str:
    return f"{_wd(lang, d.weekday())} {d:%d/%m}"


def match_line(lang: str, x: dict) -> str:
    """"CN 30/11 19:00 · FC Moreh · @Sân A · 📝 áo trắng", struck through with the reason if cancelled."""
    d = date.fromisoformat(x["day"]) if isinstance(x["day"], str) else x["day"]
    parts = [day_label(lang, d) + (f" {x['at']}" if x.get("at") else ""),
             esc(x["opponent"]) if x.get("opponent") else t(lang, "mt.no_opp")]
    if x.get("place"):
        parts.append("@" + esc(x["place"]))
    if x.get("note"):
        parts.append("📝 " + esc(x["note"]))
    line = " · ".join(parts)
    if x.get("status") == "cancelled":
        line = f"<s>{line}</s> 🚫" + (f" {esc(x['reason'])}" if x.get("reason") else "")
    return line


def money_tags(lang: str, x: dict) -> str:
    """" · 💸 300.000đ · 💰 200.000đ" for a match whose money was recorded."""
    return "".join([f" · 💸 {money(x['paid'], lang)}" if x.get("paid") else "",
                    f" · 💰 {money(x['received'], lang)}" if x.get("received") else ""])


def schedule_line(lang: str, s: dict) -> str:
    if s["every"] == "monthly" and s.get("mday"):
        when = t(lang, "mt.every_mday", day=s["mday"])
    elif s["every"] == "monthly":
        nth = t(lang, "mt.nth_last") if s["nth"] == -1 else t(lang, "mt.nth", n=s["nth"])
        when = t(lang, "mt.every_month", nth=nth, wd=t(lang, f"mt.wd{s['weekday']}"))
    else:
        when = t(lang, f"mt.every_{s['every']}", wd=t(lang, f"mt.wd{s['weekday']}"))
    extra = "".join([f", {s['at']}" if s.get("at") else "", f" @{esc(s['place'])}" if s.get("place") else "",
                     f" · vs {esc(s['opponent'])}" if s.get("opponent") else ""])
    return f"🔁 {when}{extra}"


def sched_label(lang: str, s: dict) -> str:
    """The calendar line as plain text for a button, the opponent first so a long line doesn't cut it off."""
    line = re.sub(r"<[^>]+>", "", schedule_line(lang, {**s, "opponent": None})).replace("&amp;", "&")
    return (f"⚔️ {s['opponent']} · {line[2:]}" if s.get("opponent") else line)[:60]


def sched_card(lang: str, s: dict):
    lines = [t(lang, "mt.sched_card"), schedule_line(lang, s)]
    if s.get("next"):
        lines.append(t(lang, "mt.sched_next") + ", ".join(day_label(lang, date.fromisoformat(x["day"])) for x in s["next"]))
    i = s["id"]
    return "\n".join(lines), kb([(t(lang, "mt.btn_opp"), f"mt:seo:{i}"), (t(lang, "mt.btn_sched_time"), f"mt:set:{i}")],
                                [(t(lang, "mt.btn_stop_sched"), f"mt:sx:{i}"), (t(lang, "btn.back"), "mt:s")])


def sopp_key(ev) -> str:
    """The opponent a new calendar is for, when it was started from a contact's card."""
    return f"sopp:{ev.bot.id}:{_chat(ev)}"


def list_view(lang: str, v: dict):
    lines = [t(lang, "mt.title", n=v["limit"])]
    lines += [schedule_line(lang, s) for s in v["schedules"]]
    lines += ["• " + match_line(lang, x) for x in v["matches"]] or [t(lang, "mt.empty")]
    n = v["limit"]
    more = [(t(lang, "mt.show", n=k), f"mt:l:{k}") for k in (n + 5, n + 10)] + [(t(lang, "mt.show_all"), "mt:l:200")] \
        if v["more"] else []
    rows = []
    if v["can_edit"]:  # one button per match opens it (edit, cancel, ➖ Chi / ➕ Thu), like the played list
        rows = [[(re.sub(r"<[^>]+>", "", match_line(lang, x))[:60], f"mt:v:{x['id']}")] for x in v["matches"]]
    rows.append(more)
    if v["can_edit"]:
        rows += [[(t(lang, "mt.btn_add"), "mt:a"), (t(lang, "mt.btn_sched"), "mt:s")],
                 [(t(lang, "mt.btn_past"), "mt:p")]]
    else:
        rows.append([(t(lang, "mt.btn_past"), "mt:p")])
    if v["can_edit"]:
        lines.append("\n" + t(lang, "mt.help"))
    return "\n".join(lines), kb(*rows)


async def show_list(ev, entry, lang, limit: int = 5, edit_in_place: bool = False) -> None:
    v = await call(S.matches.show, tid(entry), ev.from_user.id, limit)
    text, markup = list_view(lang, v)
    await (edit(ev, text, markup) if edit_in_place else say(ev, text, reply_markup=markup))


def match_view(lang: str, x: dict):
    lines = [t(lang, "mt.view"), match_line(lang, x)]
    if x.get("contact_phone") and x.get("opponent"):
        lines.append(f"📞 {esc(x['opponent'])}: {show_phone(x['contact_phone'])}")
    if x.get("schedule_id"):
        lines.append(t(lang, "mt.from_sched"))
    if x.get("paid"):
        lines.append(t(lang, "mt.paid_line", amount=money(x["paid"], lang)))
    if x.get("received"):
        lines.append(t(lang, "mt.received_line", amount=money(x["received"], lang)))
    if x.get("players"):
        ps = x["players"]
        done = sum(1 for p in ps if p["paid"])
        lines.append(t(lang, "mt.fee_line", n=len(ps), paid=done)
                     + (" · " + t(lang, "mt.fee_split", total=money(x["fee_total"], lang)) if x.get("fee_total") else ""))
        lines.append(", ".join(("✅ " if p["paid"] else "⏳ ") + esc(p["name"]) + (
            f" ({money(p['amount'], lang)})" if p["amount"] != ps[0]["amount"] else "") for p in ps))
        if all(p["amount"] == ps[0]["amount"] for p in ps):
            lines[-2] += " · " + t(lang, "mt.fee_each", amount=money(ps[0]["amount"], lang))
    i = x["id"]
    cancel = (t(lang, "mt.btn_restore"), f"mt:r:{i}") if x["status"] == "cancelled" else (t(lang, "mt.btn_cancel"), f"mt:c:{i}")
    contact = [(t(lang, "mt.btn_contact"), f"ct:v:{x['contact_id']}")] if x.get("contact_id") else (
        [(t(lang, "mt.btn_save_contact"), f"mt:sc:{i}")] if x.get("opponent") else [])
    settle = [(t(lang, "mt.btn_paid"), f"mt:mp:{i}"), (t(lang, "mt.btn_received"), f"mt:mr:{i}")]
    fee = (t(lang, "mt.btn_fee_edit", n=len(x["players"])), f"mt:fv:{i}") if x.get("players") else (t(lang, "mt.btn_fee"), f"mt:f:{i}")
    return "\n".join(lines), kb([fee], settle,
                                [(t(lang, "mt.btn_when"), f"mt:ed:{i}"), (t(lang, "mt.btn_opp"), f"mt:eo:{i}")],
                                [(t(lang, "mt.btn_note"), f"mt:en:{i}"), cancel], contact,
                                [(t(lang, "mt.btn_delete"), f"mt:d:{i}"), (t(lang, "btn.back"), "mt:l:5")])


def fee_view(lang: str, x: dict):
    """A match's fee: how much, who plays, who paid; add or drop players, change the amount, or drop it all."""
    ps, i = x.get("players") or [], x["id"]
    owed = sum(p["amount"] for p in ps if not p["paid"])
    head = t(lang, "mt.fee_split_each", total=money(x["fee_total"], lang), n=len(ps), each=money(x["fee"], lang)) \
        if x.get("fee_total") else t(lang, "mt.fee_each", amount=money(x["fee"] or 0, lang))
    lines = [t(lang, "mt.fee_title", match=match_line(lang, x)), head,
             t(lang, "mt.fee_counts", n=len(ps), paid=sum(1 for p in ps if p["paid"]), owed=money(owed, lang))]
    lines += [("✅ " if p["paid"] else "⏳ ") + esc(p["name"]) + f" · {money(p['amount'], lang)}" for p in ps]
    if any(p["paid"] for p in ps):
        lines.append(t(lang, "mt.fee_paid_note"))
    return "\n".join(lines), kb([(t(lang, "mt.btn_players"), f"mt:fp:{i}"), (t(lang, "mt.btn_fee_amount"), f"mt:fm:{i}")],
                               [(t(lang, "mt.btn_fee_clear"), f"mt:fc:{i}"), (t(lang, "btn.back"), f"mt:v:{i}")])


async def show_fee(ev, entry, lang, match_id: int, prefix: str = "", edit_in_place: bool = True) -> None:
    x = await call(S.matches.get, tid(entry), ev.from_user.id, match_id)
    if not x.get("players"):
        await show_match(ev, entry, lang, match_id, prefix, edit_in_place)
        return
    text, markup = fee_view(lang, x)
    await (edit(ev, prefix + text, markup) if edit_in_place else say(ev, prefix + text, reply_markup=markup))


async def fee_changed(ev, entry, lang, r: dict, edit_in_place: bool = True) -> None:
    """After players or the amount changed: the fee screen, and the team told who now owes what."""
    G, m = group_lang(entry), r["match"]
    said = []
    if r.get("added"):
        said.append(t(lang, "mt.fee_added", names=esc(", ".join(r["added"]))))
    if r.get("removed"):
        said.append(t(lang, "mt.fee_removed", names=esc(", ".join(r["removed"]))))
    if r.get("changed"):
        said.append(t(lang, "mt.fee_now", amount=money(r["amount"], lang)))
    await show_fee(ev, entry, lang, m["id"], ("\n".join(said) + "\n\n") if said else "", edit_in_place)
    owing = [p["name"] for p in m["players"] if not p["paid"]]
    from .team import pay_keyboard
    if r.get("removed"):
        await broadcast(entry, t(G, "group.match_fee_removed", title=esc(r["title"]), names=esc(", ".join(r["removed"]))))
    if owing and (r.get("added") or r.get("changed")):
        await broadcast(entry, t(G, "group.match_fee", title=esc(r["title"]), amount=money(r["amount"], G),
                                 names=esc(", ".join(owing))), reply_markup=pay_keyboard(G, entry.username))


async def show_match(ev, entry, lang, match_id: int, prefix: str = "", edit_in_place: bool = True) -> None:
    x = await call(S.matches.get, tid(entry), ev.from_user.id, match_id)
    text, markup = match_view(lang, x)
    text = prefix + text
    await (edit(ev, text, markup) if edit_in_place else say(ev, text, reply_markup=markup))


def _chat(ev) -> int:
    return ev.message.chat.id if isinstance(ev, CallbackQuery) else ev.chat.id


def ikey(ev) -> str:
    return input_key(ev.bot.id, _chat(ev))


def ask(ev, lang, st: dict, text: str, placeholder: str | None = None):
    set_state(ikey(ev), st, 900)
    return say(ev, text, reply_markup=ForceReply(force_reply=True, input_field_placeholder=placeholder)
               if placeholder else FORCE)


# ---- /matches ---------------------------------------------------------------------------------------

@router.message(Command("matches"))
async def cmd_matches(message: Message, command: CommandObject, entry, lang):
    """The next 5 matches; `/matches 10`; managers paste lines to add or `/matches cancel 30/11 mưa`."""
    if not is_private(message):
        return
    args = (command.args or "").strip()
    if not args or args.isdigit():
        await show_list(message, entry, lang, int(args) if args else 5)
        return
    if not await allow(message, entry, lang, "manager"):
        return
    today = date.today()
    m = re.match(r"(?is)^(cancel|huỷ|huy|hủy)\s+(.+)$", args)
    if m:
        p = parse_match(m.group(2), today)
        if not p:
            await message.answer(t(lang, "mt.usage"))
            return
        reason = " ".join(x for x in (p["opponent"], p["note"]) if x) or None
        x = await call(S.matches.cancel_on, tid(entry), message.from_user.id, p["day"], reason)
        await announce_cancel(entry, x)
        await show_match(message, entry, lang, x["id"], t(lang, "mt.cancelled") + "\n\n", edit_in_place=False)
        return
    await paste_preview(message, entry, lang, args)


async def paste_preview(message: Message, entry, lang, text: str) -> None:
    today = date.today()
    good, bad = [], []
    for line in [x.strip().lstrip("-–•* ") for x in text.splitlines()]:
        if not line:
            continue
        p = parse_match(line, today)
        (good if p else bad).append(p or line)
    if not good:
        await message.answer(t(lang, "mt.usage"))
        return
    set_state(PASTE_KEY.format(message.bot.id, message.chat.id),
              [{**p, "day": p["day"].isoformat()} for p in good], 900)
    lines = [t(lang, "mt.read", n=len(good))] + ["• " + match_line(lang, p) for p in good]
    if bad:
        lines.append(t(lang, "mt.skipped", lines="\n".join("  " + esc(b) for b in bad[:10])))
    await message.answer("\n".join(lines), reply_markup=kb([(t(lang, "mt.btn_save"), "mt:ok"),
                                                            (t(lang, "btn.cancel"), "mt:x")]))


async def announce_cancel(entry, x: dict, restored: bool = False) -> None:
    G = group_lang(entry)
    line = match_line(G, {**x, "status": "scheduled"})
    if restored:
        await broadcast(entry, t(G, "mt.ann_restored", match=line))
    else:
        why = t(G, "mt.ann_reason", reason=esc(x["reason"])) if x.get("reason") else ""
        await broadcast(entry, t(G, "mt.ann_cancelled", match=line) + why)


def reasons_kb(lang: str, i: int):
    r = [(t(lang, f"mt.reason_{k}"), f"mt:cr:{i}:{k}") for k in REASONS]
    return kb(r[:3], r[3:], [(t(lang, "mt.reason_other"), f"mt:co:{i}"), (t(lang, "mt.reason_none"), f"mt:cr:{i}:none")],
              [(t(lang, "btn.back"), f"mt:v:{i}")])


async def opponent_kb(ev, entry, lang, prefix: str, back: str):
    contacts = await call(S.contacts.search, tid(entry), ev.from_user.id)
    btn = [(c["name"][:30], f"{prefix}{c['id']}") for c in contacts[:12]]
    rows = [btn[i:i + 2] for i in range(0, len(btn), 2)]
    return kb(*rows, [(t(lang, "mt.btn_new_opp"), f"{prefix}n")], [(t(lang, "mt.btn_no_opp"), f"{prefix}0")],
              [(t(lang, "btn.cancel"), back)])


async def new_opponent(ev, entry, lang, text: str) -> str | None:
    """A new opponent typed with its details ("FC Moreh (0912 345 678, anh Dũng)"): saved to the contacts too.
    Returns the name for the match, or None if nothing usable was typed."""
    p = parse_contact(text)
    if not p:
        return None
    await call(S.contacts.save_many, tid(entry), ev.from_user.id, [p])
    return p["name"]


@router.callback_query(F.data.regexp(r"^mt:(\w+)(?::(\w+))?(?::(\w+))?$").as_("m"))
async def on_matches(cq: CallbackQuery, m: re.Match, entry, lang):
    action, a, b = m.group(1), m.group(2), m.group(3)
    team, user = tid(entry), cq.from_user.id
    if action == "l":
        await cq.answer()
        await show_list(cq, entry, lang, int(a or 5), edit_in_place=True)
        return
    if action == "p":  # played matches: the last 5, then 10, 15 or all, like the upcoming list
        await cq.answer()
        n = int(a or 5)
        got = await call(S.matches.past, team, user, n + 1)
        past, more = got[:n], len(got) > n
        lines = [t(lang, "mt.past", n=n)] + ["• " + match_line(lang, x) + money_tags(lang, x) for x in past] \
            if past else [t(lang, "mt.past_empty")]
        rows = []
        if past and await role(entry, cq.from_user) in ("owner", "manager"):
            rows = [[(re.sub(r"<[^>]+>", "", match_line(lang, x))[:60], f"mt:v:{x['id']}")] for x in past]
        if more:
            rows.append([(t(lang, "mt.show", n=k), f"mt:p:{k}") for k in (n + 5, n + 10)]
                        + [(t(lang, "mt.show_all"), "mt:p:100")])
        await edit(cq, "\n".join(lines), kb(*rows, [(t(lang, "btn.back"), "mt:l:5")]))
        return
    if not await allow(cq, entry, lang, "manager"):
        return
    await cq.answer()
    pk = PASTE_KEY.format(cq.bot.id, cq.message.chat.id)

    if action == "ok":
        items = get_state(pk)
        del_state(pk)
        if not items:
            await edit(cq, t(lang, "err.menu_expired"))
            return
        made = await call(S.matches.add, team, user, [{**x, "day": date.fromisoformat(x["day"])} for x in items])
        await edit(cq, t(lang, "mt.saved", n=len(made)))
        await show_list(cq, entry, lang)
    elif action == "x":
        del_state(pk)
        del_state(ikey(cq))
        await edit(cq, t(lang, "cancelled"))

    # add one match: day -> time and pitch -> opponent
    elif action == "a":
        days = await call(S.matches.suggest_days, team, user, 4)
        btn = [(day_label(lang, date.fromisoformat(d)), f"mt:ad:{d.replace('-', '')}") for d in days]
        set_state(ikey(cq), {"type": "mt_add_day"}, 900)
        await say(cq, t(lang, "mt.ask_day"), reply_markup=kb(btn[:2], btn[2:], [(t(lang, "btn.cancel"), "mt:x")]))
        await ask(cq, lang, {"type": "mt_add_day"}, t(lang, "mt.type_day"), "7/12")
    elif action == "ad" and a:
        await add_day(cq, entry, lang, _d(a))
    elif action == "at" and a:
        st = get_state(ikey(cq)) or {}
        if st.get("type") != "mt_add_time":
            await edit(cq, t(lang, "err.menu_expired"))
            return
        if a == "d":
            st.update(st.get("defaults") or {})
        await add_opponent(cq, entry, lang, st)
    elif action == "ao" and a is not None:
        st = get_state(ikey(cq)) or {}
        if st.get("type") != "mt_add_opp":
            await edit(cq, t(lang, "err.menu_expired"))
            return
        if a == "n":  # a new team: name and phone at once, saved to the contacts with the match
            await ask(cq, lang, {**st, "type": "mt_add_opp_new"}, t(lang, "mt.ask_new_opp"), "FC Moreh 0912 345 678")
            return
        name = None
        if a != "0":
            c = next((c for c in await call(S.contacts.search, team, user) if c["id"] == int(a)), None)
            name = c["name"] if c else None
        await add_save(cq, entry, lang, st, name)

    # edit a match
    elif action == "e":
        v = await call(S.matches.show, team, user, int(a or 5))
        btn = [[(re.sub(r"<[^>]+>", "", match_line(lang, x))[:60], f"mt:v:{x['id']}")] for x in v["matches"]]
        await edit(cq, t(lang, "mt.pick_edit"), kb(*btn, [(t(lang, "btn.back"), "mt:l:5")]))
    elif action == "v" and a:
        await show_match(cq, entry, lang, int(a))
    elif action == "ed" and a:
        await ask(cq, lang, {"type": "mt_when", "id": int(a)}, t(lang, "mt.ask_when"), "7/12 19h @Sân A")
    elif action == "eo" and a:
        await edit(cq, t(lang, "mt.ask_opp"), await opponent_kb(cq, entry, lang, f"mt:eop:{a}:", f"mt:v:{a}"))
        await ask(cq, lang, {"type": "mt_opp", "id": int(a)}, t(lang, "mt.type_opp"), "FC Moreh")
    elif action == "eop" and a and b == "n":
        await ask(cq, lang, {"type": "mt_opp_new", "id": int(a)}, t(lang, "mt.ask_new_opp"), "FC Moreh 0912 345 678")
    elif action == "eop" and a and b is not None:
        del_state(ikey(cq))
        name = None
        if b != "0":
            c = next((c for c in await call(S.contacts.search, team, user) if c["id"] == int(b)), None)
            name = c["name"] if c else None
        await call(S.matches.update, team, user, int(a), {"opponent": name})
        await show_match(cq, entry, lang, int(a), t(lang, "mt.updated") + "\n\n")
    elif action == "en" and a:
        await ask(cq, lang, {"type": "mt_note", "id": int(a)}, t(lang, "mt.ask_note"), "áo trắng")
    elif action == "f" and a:  # a fee for the people who play it: how much each, or a total split among them
        x = await call(S.matches.get, team, user, int(a))
        if x.get("players"):  # already has one: open it
            text, markup = fee_view(lang, x)
            await edit(cq, text, markup)
            return
        quick = [(t(lang, "mt.fee_again", amount=money(x["fee"], lang)), f"mt:fa:{a}:{x['fee']}")] if x.get("fee") else []
        set_state(ikey(cq), {"type": "mt_fee", "id": int(a)}, 600)
        await say(cq, t(lang, "mt.ask_fee", match=match_line(lang, x)),
                  reply_markup=kb(quick, [(t(lang, "mt.btn_split"), f"mt:ft:{a}")], [(t(lang, "btn.cancel"), f"mt:v:{a}")]))
    elif action == "fa" and a and b:
        del_state(ikey(cq))
        await fee_picker(cq, entry, lang, int(a), int(b))
    elif action in ("ft", "fn") and a:  # the total to split: typed, or what was paid for the match
        x = await call(S.matches.get, team, user, int(a))
        set_state(ikey(cq), {"type": "mt_fee_total" if action == "ft" else "mt_fee_newtotal", "id": int(a)}, 600)
        cost = x.get("fee_total") or x.get("paid")
        quick = [(t(lang, "mt.split_quick", amount=money(cost, lang)), f"mt:{'fs' if action == 'ft' else 'fns'}:{a}:{cost}")] \
            if cost and cost % 1000 == 0 else []
        await say(cq, t(lang, "mt.ask_total", match=match_line(lang, x)),
                  reply_markup=kb(quick, [(t(lang, "btn.cancel"), f"mt:v:{a}")]) if quick else FORCE)
    elif action == "fs" and a and b:
        del_state(ikey(cq))
        await fee_picker(cq, entry, lang, int(a), None, int(b))
    elif action == "fns" and a and b:
        del_state(ikey(cq))
        await fee_changed(cq, entry, lang, await call(S.matches.set_fee, team, user, int(a), total=int(b)))
    elif action == "fv" and a:
        await show_fee(cq, entry, lang, int(a))
    elif action == "fp" and a:  # who plays: the picker with the players ticked, the ones who paid locked
        x = await call(S.matches.get, team, user, int(a))
        ps = x.get("players") or []
        paid = [p["member_id"] for p in ps if p["paid"]]
        listed = {p["member_id"] for p in ps}
        members = [{"id": p["member_id"], "label": p["name"] + (" 💰" if p["paid"] else "")} for p in ps] + [
            {"id": m["id"], "label": m["name"]} for m in await call(S.members.list_members, team, user)
            if m["status"] == "active" and m["id"] not in listed]
        from .team import open_picker
        title = t(lang, "mt.players_pick", match=match_line(lang, x), how=(
            t(lang, "mt.fee_split", total=money(x["fee_total"], lang)) if x.get("fee_total")
            else t(lang, "mt.fee_each", amount=money(x["fee"], lang))))
        await open_picker(cq, lang, {"kind": "match_players", "title": title, "options": members,
                                     "selected": [p["member_id"] for p in ps], "locked": paid,
                                     "data": {"match_id": int(a), "amount": x["fee"], "total": x.get("fee_total")}})
    elif action == "fm" and a:  # a new amount: each, or a total split
        x = await call(S.matches.get, team, user, int(a))
        set_state(ikey(cq), {"type": "mt_fee_amount", "id": int(a)}, 600)
        await say(cq, t(lang, "mt.ask_fee_amount", match=match_line(lang, x)),
                  reply_markup=kb([(t(lang, "mt.btn_split"), f"mt:fn:{a}")], [(t(lang, "btn.cancel"), f"mt:fv:{a}")]))
    elif action == "fc" and a:
        x = await call(S.matches.get, team, user, int(a))
        await edit(cq, t(lang, "mt.ask_fee_clear", match=match_line(lang, x)),
                   kb([(t(lang, "btn.yes_delete"), f"mt:fcy:{a}"), (t(lang, "btn.cancel"), f"mt:fv:{a}")]))
    elif action == "fcy" and a:
        r = await call(S.matches.clear_fee, team, user, int(a))
        await show_match(cq, entry, lang, int(a), t(lang, "mt.fee_cleared") + "\n\n")
        if r["removed"]:
            G = group_lang(entry)
            await broadcast(entry, t(G, "group.match_fee_removed", title=esc(r["title"]), names=esc(", ".join(r["removed"]))))
    elif action in ("mp", "mr") and a:  # money after the match: we paid / they paid
        x = await call(S.matches.get, team, user, int(a))
        kind = "paid" if action == "mp" else "received"
        await ask(cq, lang, {"type": "mt_money", "id": int(a), "kind": kind},
                  t(lang, f"mt.ask_{kind}", match=match_line(lang, x)), "300k tiền sân" if kind == "paid" else "300k đối trả")
    elif action == "c" and a:
        x = await call(S.matches.get, team, user, int(a))
        await edit(cq, t(lang, "mt.ask_cancel", match=match_line(lang, x)), reasons_kb(lang, int(a)))
    elif action == "cr" and a and b:
        reason = None if b == "none" else t(group_lang(entry), f"mt.reason_{b}").split(" ", 1)[-1]
        x = await call(S.matches.cancel, team, user, int(a), reason)
        await announce_cancel(entry, x)
        await show_match(cq, entry, lang, int(a), t(lang, "mt.cancelled") + "\n\n")
    elif action == "co" and a:
        await ask(cq, lang, {"type": "mt_reason", "id": int(a)}, t(lang, "mt.ask_reason"), "Sân sửa mặt cỏ")
    elif action == "r" and a:
        x = await call(S.matches.restore, team, user, int(a))
        await announce_cancel(entry, x, restored=True)
        await show_match(cq, entry, lang, int(a), t(lang, "mt.restored") + "\n\n")
    elif action == "d" and a:
        x = await call(S.matches.get, team, user, int(a))
        await edit(cq, t(lang, "mt.confirm_delete", match=match_line(lang, x)),
                   kb([(t(lang, "btn.yes_delete"), f"mt:dy:{a}"), (t(lang, "btn.cancel"), f"mt:v:{a}")]))
    elif action == "dy" and a:
        await call(S.matches.delete, team, user, int(a))
        await edit(cq, t(lang, "mt.deleted"))
        await show_list(cq, entry, lang)
    elif action == "sc" and a:
        x = await call(S.matches.get, team, user, int(a))
        await call(S.contacts.save_many, team, user, [{"name": x["opponent"]}])
        await show_match(cq, entry, lang, int(a), t(lang, "ct.saved_one") + "\n\n")

    # repeating calendars
    elif action == "s":
        v = await call(S.matches.show, team, user, 5)
        lines = [t(lang, "mt.sched_title")] + ([schedule_line(lang, s) for s in v["schedules"]] or [t(lang, "mt.sched_none")])
        rows = [[(sched_label(lang, s), f"mt:sv:{s['id']}")] for s in v["schedules"]]
        await edit(cq, "\n".join(lines), kb(*rows, [(t(lang, "mt.btn_sched_new"), "mt:sn")], [(t(lang, "btn.back"), "mt:l:5")]))
    elif action == "sv" and a:
        await edit(cq, *sched_card(lang, await call(S.matches.get_schedule, team, user, int(a))))
    elif action == "seo" and a:  # the calendar's opponent: a contact, ➕ a new team, none, or typed
        await edit(cq, t(lang, "mt.ask_sched_opp"), await opponent_kb(cq, entry, lang, f"mt:sop:{a}:", f"mt:sv:{a}"))
        await ask(cq, lang, {"type": "mt_sched_opp", "id": int(a)}, t(lang, "mt.type_opp"), "FC Moreh")
    elif action == "sop" and a and b == "n":
        await ask(cq, lang, {"type": "mt_sched_opp_new", "id": int(a)}, t(lang, "mt.ask_new_opp"), "FC Moreh 0912 345 678")
    elif action == "sop" and a and b is not None:
        del_state(ikey(cq))
        name = await contact_name(cq, entry, b)
        r = await call(S.matches.update_schedule, team, user, int(a), {"opponent": name})
        await edit(cq, t(lang, "mt.sched_updated", n=r["moved"]) + "\n\n" + sched_card(lang, await call(S.matches.get_schedule, team, user, int(a)))[0],
                   sched_card(lang, r)[1])
    elif action == "set" and a:
        await ask(cq, lang, {"type": "mt_sched_at", "id": int(a)}, t(lang, "mt.ask_sched_edit_time"), "19h @Sân Mỹ Đình")
    elif action == "sx" and a:
        await edit(cq, t(lang, "mt.confirm_stop"), kb([(t(lang, "mt.btn_stop_yes"), f"mt:sxy:{a}"), (t(lang, "btn.cancel"), "mt:s")]))
    elif action == "sxy" and a:
        r = await call(S.matches.stop_schedule, team, user, int(a))
        await edit(cq, t(lang, "mt.stopped", n=r["dropped"]), kb([(t(lang, "btn.back"), "mt:s")]))
    elif action in ("sn", "sno"):  # sno:<contact>: a calendar against that team, from its contact card
        del_state(sopp_key(cq))
        if action == "sno" and a:
            set_state(sopp_key(cq), await contact_name(cq, entry, a), 900)
        await edit(cq, t(lang, "mt.ask_every"), kb([(t(lang, "mt.btn_weekly"), "mt:sf:weekly"),
                                                    (t(lang, "mt.btn_biweekly"), "mt:sf:biweekly")],
                                                   [(t(lang, "mt.btn_monthly"), "mt:sf:monthly")],
                                                   [(t(lang, "btn.cancel"), "mt:s")]))
    elif action == "sf" and a in ("weekly", "biweekly"):
        await edit(cq, t(lang, "mt.ask_weekday"), weekday_kb(lang, f"mt:sw:{a}:"))
    elif action == "sf" and a == "monthly":
        nth = [(t(lang, "mt.nth", n=k), f"mt:sm:{k}") for k in (1, 2, 3, 4)]
        await edit(cq, t(lang, "mt.ask_nth"), kb(nth[:2], nth[2:], [(t(lang, "mt.nth_last"), "mt:sm:9")],
                                                 [(t(lang, "mt.btn_mday"), "mt:smd")], [(t(lang, "btn.cancel"), "mt:s")]))
    elif action == "sm" and a:
        await edit(cq, t(lang, "mt.ask_weekday"), weekday_kb(lang, f"mt:smw:{a}:"))
    elif action == "smd":
        await ask(cq, lang, {"type": "mt_mday"}, t(lang, "mt.ask_mday"), "15")
    elif action == "smw" and a and b is not None:
        await sched_time(cq, lang, {"every": "monthly", "nth": -1 if a == "9" else int(a), "weekday": int(b)})
    elif action == "sw" and a == "weekly" and b is not None:
        await sched_time(cq, lang, {"every": "weekly", "weekday": int(b)})
    elif action == "sw" and a == "biweekly" and b is not None:
        today = date.today()
        first = today + timedelta(days=(int(b) - today.weekday()) % 7)
        opts = [first, first + timedelta(days=7)]
        await edit(cq, t(lang, "mt.ask_anchor"), kb([(day_label(lang, d), f"mt:sa:{_iso(d)}") for d in opts],
                                                    [(t(lang, "btn.cancel"), "mt:s")]))
    elif action == "sa" and a:
        await sched_time(cq, lang, {"every": "biweekly", "anchor": a})
    elif action == "sk":
        st = get_state(ikey(cq)) or {}
        if st.get("type") != "mt_sched":
            await edit(cq, t(lang, "err.menu_expired"))
            return
        await sched_opponent(cq, entry, lang, st, None, None)
    elif action == "sp" and a is not None:  # the new calendar's opponent
        st = get_state(ikey(cq)) or {}
        if st.get("type") != "mt_sched_new_opp":
            await edit(cq, t(lang, "err.menu_expired"))
            return
        if a == "n":
            await ask(cq, lang, {**st, "type": "mt_sched_new_opp_c"}, t(lang, "mt.ask_new_opp"), "FC Moreh 0912 345 678")
            return
        await sched_save(cq, entry, lang, st, st.get("at"), st.get("place"), await contact_name(cq, entry, a))


def weekday_kb(lang: str, prefix: str):
    b = [(t(lang, f"mt.wd{i}"), f"{prefix}{i}") for i in range(7)]
    return kb(b[:4], b[4:], [(t(lang, "btn.cancel"), "mt:s")])


async def sched_time(ev, lang, spec: dict) -> None:
    st = {"type": "mt_sched", **spec}
    if isinstance(ev, CallbackQuery):
        await edit(ev, t(lang, "mt.sched_time_q"), kb([(t(lang, "mt.btn_skip"), "mt:sk")], [(t(lang, "btn.cancel"), "mt:x")]))
    await ask(ev, lang, st, t(lang, "mt.ask_sched_time"), "19h @Sân Mỹ Đình")


async def contact_name(ev, entry, cid: str) -> str | None:
    """A contact's name from its id in a button ("0": no opponent)."""
    if cid in ("0", None):
        return None
    c = next((c for c in await call(S.contacts.search, tid(entry), ev.from_user.id) if c["id"] == int(cid)), None)
    return c["name"] if c else None


async def sched_opponent(ev, entry, lang, st: dict, at, place) -> None:
    """After the time and pitch: against whom? Skipped when the calendar was started from a contact."""
    opp = get_state(sopp_key(ev))
    if opp:
        await sched_save(ev, entry, lang, st, at, place, opp)
        return
    st = {**st, "type": "mt_sched_new_opp", "at": at, "place": place}
    await say(ev, t(lang, "mt.ask_sched_opp"), reply_markup=await opponent_kb(ev, entry, lang, "mt:sp:", "mt:x"))
    await ask(ev, lang, st, t(lang, "mt.type_opp"), "FC Moreh")


async def sched_save(ev, entry, lang, st: dict, at, place, opponent: str | None = None) -> None:
    del_state(ikey(ev))
    del_state(sopp_key(ev))
    kw = {k: st.get(k) for k in ("weekday", "nth", "mday")}
    if st.get("anchor"):
        kw["anchor"] = _d(st["anchor"])
    try:
        r = await call(S.matches.add_schedule, tid(entry), ev.from_user.id, st["every"], at=at, place=place,
                       opponent=opponent, **kw)
    except DomainError as e:
        if e.code != "schedule_overlap":
            raise
        x = e.extra
        days = ", ".join(day_label(lang, date.fromisoformat(d)) for d in x["days"])
        await say(ev, t(lang, "mt.sched_overlap", other=schedule_line(lang, x["schedule"]), days=days, n=x["count"])
                  + "\n" + t(lang, f"mt.sched_overlap_{x.get('why', 'time')}"),
                  reply_markup=kb([(t(lang, "mt.btn_open_sched"), f"mt:sv:{x['schedule']['id']}")],
                                  [(t(lang, "mt.btn_sched_new"), "mt:sn")]))
        return
    if r["updated"]:
        await say(ev, t(lang, "mt.sched_merged", what=schedule_line(lang, r), n=r["moved"]))
    else:
        lines = [t(lang, "mt.sched_saved")]
        for sh in r.get("shared", []):  # days shared with a calendar at the same time: the fixed opponent's
            key = "mt.sched_shared_ours" if sh["ours"] else "mt.sched_shared_theirs"
            lines.append(t(lang, key, n=sh["count"], other=schedule_line(lang, sh["schedule"]),
                           opp=esc(r["opponent"] if sh["ours"] else sh["schedule"].get("opponent") or "")))
        if r.get("took"):
            lines.append(t(lang, "mt.sched_took", n=r["took"]))
        if r["skipped"]:
            lines.append(t(lang, "mt.sched_skipped", n=r["skipped"], days=", ".join(
                day_label(lang, date.fromisoformat(d)) for d in r["skipped_days"][:3])))
        await say(ev, "\n".join(lines))
    await show_list(ev, entry, lang)


async def add_day(ev, entry, lang, day: date) -> None:
    d = await call(S.matches.defaults, tid(entry), ev.from_user.id)
    st = {"type": "mt_add_time", "day": day.isoformat(), "defaults": d}
    rows = []
    if d.get("at") or d.get("place"):
        usual = " ".join(x for x in (d.get("at"), f"@{d['place']}" if d.get("place") else None) if x)
        rows.append([(t(lang, "mt.btn_usual", usual=usual), "mt:at:d")])
    rows += [[(t(lang, "mt.btn_skip"), "mt:at:0")], [(t(lang, "btn.cancel"), "mt:x")]]
    await say(ev, t(lang, "mt.ask_time", day=day_label(lang, day)), reply_markup=kb(*rows))
    await ask(ev, lang, st, t(lang, "mt.type_time"), "19h @Sân A")


async def add_opponent(ev, entry, lang, st: dict) -> None:
    st = {**st, "type": "mt_add_opp"}
    await say(ev, t(lang, "mt.ask_opp"), reply_markup=await opponent_kb(ev, entry, lang, "mt:ao:", "mt:x"))
    await ask(ev, lang, st, t(lang, "mt.type_opp"), "FC Moreh")


async def add_save(ev, entry, lang, st: dict, opponent: str | None, head: str = "mt.added") -> None:
    del_state(ikey(ev))
    item = {"day": date.fromisoformat(st["day"]), "at": st.get("at"), "place": st.get("place"), "opponent": opponent}
    x = (await call(S.matches.add, tid(entry), ev.from_user.id, [item]))[0]
    await show_match(ev, entry, lang, x["id"], t(lang, head) + "\n\n", edit_in_place=False)


# ---- /contacts --------------------------------------------------------------------------------------

async def is_manager(ev, entry) -> bool:
    return await role(entry, ev.from_user) in ("owner", "manager")


def contact_list(lang: str, items: list, query: str | None, can_edit: bool = True):
    head = t(lang, "ct.found", q=esc(query), n=len(items)) if query else t(lang, "ct.title", n=len(items))
    btn = [(c["name"][:30], f"ct:v:{c['id']}") for c in items[:40]]
    rows = [btn[i:i + 2] for i in range(0, len(btn), 2)]
    lines = [f"• <b>{esc(c['name'])}</b>" + (f" · 📞 {show_phone(c['phone'])}" if c.get("phone") else "")
             for c in items[:40]]
    text = head + "\n" + ("\n".join(lines) if items else t(lang, "ct.empty")) + "\n\n" + \
        t(lang, "ct.help" if can_edit else "ct.help_view")
    return text, kb(*rows, [(t(lang, "ct.btn_add"), "ct:a")] if can_edit else [])


@router.message(Command("contacts"))
async def cmd_contacts(message: Message, command: CommandObject, entry, lang):
    """Contacts of opposing teams, for everyone: list, `/contacts moreh` to search. Managers paste lines to add."""
    if not is_private(message):
        return
    args = (command.args or "").strip()
    if args and ("\n" in args or "(" in args or re.search(r"\d{4}", args)):
        if await allow(message, entry, lang, "manager"):
            await contacts_preview(message, entry, lang, args)
        return
    items = await call(S.contacts.search, tid(entry), message.from_user.id, args or None)
    text, markup = contact_list(lang, items, args or None, await is_manager(message, entry))
    await message.answer(text, reply_markup=markup)


async def contacts_preview(message: Message, entry, lang, text: str) -> None:
    items = [p for p in (parse_contact(x) for x in text.splitlines()) if p]
    if not items:
        await message.answer(t(lang, "ct.usage"))
        return
    marked = await call(S.contacts.preview, tid(entry), message.from_user.id, items)
    set_state(f"ctp:{message.bot.id}:{message.chat.id}", items, 900)
    lines = [t(lang, "ct.read", n=len(items))]
    for c in marked:
        tag = t(lang, "ct.tag_update") if c["update"] else t(lang, "ct.tag_new")
        lines.append(f"• {tag} <b>{esc(c['name'])}</b>" + (f" · 📞 {show_phone(c['phone'])}" if c["phone"] else "")
                     + (f" · {esc(c['note'])}" if c["note"] else ""))
    await message.answer("\n".join(lines), reply_markup=kb([(t(lang, "mt.btn_save"), "ct:ok"), (t(lang, "btn.cancel"), "ct:x")]))


def added_view(lang: str, c: dict, head: str):
    """Right after adding a team: the card with just two optional buttons (phone, note) and Xong."""
    text, _ = contact_view(lang, c)
    i = c["id"]
    return f"{head}\n\n{text}", kb([(t(lang, "ct.btn_add_phone" if not c.get("phone") else "ct.btn_phone"), f"ct:aph:{i}"),
                                    (t(lang, "ct.btn_add_note" if not c.get("note") else "ct.btn_note"), f"ct:ant:{i}")],
                                   [(t(lang, "ct.btn_done"), f"ct:ok1:{i}")])


async def contact_next(ev, entry, lang, item: dict) -> None:
    """Adding one team: save it at once; phone and note are a tap away if wanted, otherwise Xong."""
    team, user = tid(entry), ev.from_user.id
    r = await call(S.contacts.save_many, team, user, [item])
    c = next(c for c in await call(S.contacts.search, team, user, item["name"]) if c["name"] == item["name"])
    text, markup = added_view(lang, await call(S.contacts.get, team, user, c["id"]),
                              t(lang, "ct.saved_one") if r["added"] else t(lang, "ct.updated"))
    await say(ev, text, reply_markup=markup)


def contact_view(lang: str, c: dict, can_edit: bool = True):
    lines = [f"📇 <b>{esc(c['name'])}</b>", f"📞 {show_phone(c['phone'])}" if c.get("phone") else t(lang, "ct.no_phone")]
    if c.get("note"):
        lines.append(f"📝 {esc(c['note'])}")
    hist = t(lang, "ct.history", played=c["played"], cancelled=c["cancelled"])
    if c.get("last"):
        hist += t(lang, "ct.last", day=day_label(lang, date.fromisoformat(c["last"])))
    if c.get("next"):
        hist += t(lang, "ct.next", day=day_label(lang, date.fromisoformat(c["next"])))
    lines.append("⚽ " + hist)
    i = c["id"]
    if not can_edit:
        return "\n".join(lines), kb([(t(lang, "ct.btn_list"), "ct:l")])
    return "\n".join(lines), kb([(t(lang, "ct.btn_name"), f"ct:en:{i}"), (t(lang, "ct.btn_phone"), f"ct:ph:{i}"),
                                 (t(lang, "ct.btn_note"), f"ct:nt:{i}")],
                                [(t(lang, "ct.btn_sched"), f"ct:sc:{i}")],
                                [(t(lang, "mt.btn_delete"), f"ct:d:{i}"), (t(lang, "ct.btn_list"), "ct:l")])


@router.callback_query(F.data.regexp(r"^ct:(\w+)(?::(\d+))?$").as_("m"))
async def on_contacts(cq: CallbackQuery, m: re.Match, entry, lang):
    action, a = m.group(1), m.group(2)
    team, user = tid(entry), cq.from_user.id
    if action in ("l", "v"):  # looking up is for everyone
        await cq.answer()
        can = await is_manager(cq, entry)
        if action == "l":
            text, markup = contact_list(lang, await call(S.contacts.search, team, user), None, can)
        else:
            text, markup = contact_view(lang, await call(S.contacts.get, team, user, int(a)), can)
        await edit(cq, text, markup)
        return
    if not await allow(cq, entry, lang, "manager"):
        return
    await cq.answer()
    pk = f"ctp:{cq.bot.id}:{cq.message.chat.id}"
    if action == "a":
        await ask(cq, lang, {"type": "ct_add"}, t(lang, "ct.ask_add"), "FC Moreh")
    elif action in ("aph", "ant") and a:  # from the just-added card: add a phone / a note
        phone = action == "aph"
        await ask(cq, lang, {"type": "ct_phone" if phone else "ct_note", "id": int(a), "fresh": True},
                  t(lang, "ct.ask_phone" if phone else "ct.ask_note"), "0912 345 678" if phone else "fb: Dũng, zalo…")
    elif action == "sc" and a:  # this team's fixed calendars: open one, or ➕ a new one against them
        c = await call(S.contacts.get, team, user, int(a))
        ss = await call(S.matches.schedules_with, team, user, c["name"])
        lines = [t(lang, "ct.sched_title", name=esc(c["name"]))] + ([schedule_line(lang, s) for s in ss] or [t(lang, "ct.sched_none")])
        await edit(cq, "\n".join(lines), kb(*[[(sched_label(lang, s), f"mt:sv:{s['id']}")] for s in ss],
                                             [(t(lang, "ct.btn_sched_new"), f"mt:sno:{a}")],
                                             [(t(lang, "btn.back"), f"ct:v:{a}")]))
    elif action == "ok1" and a:
        c = await call(S.contacts.get, team, user, int(a))
        await edit(cq, t(lang, "ct.done", name=esc(c["name"])))
    elif action == "en" and a:
        await ask(cq, lang, {"type": "ct_name", "id": int(a)}, t(lang, "ct.ask_name"), "FC Moreh")
    elif action == "ph" and a:
        await ask(cq, lang, {"type": "ct_phone", "id": int(a)}, t(lang, "ct.ask_phone"), "0912 345 678")
    elif action == "nt" and a:
        await ask(cq, lang, {"type": "ct_note", "id": int(a)}, t(lang, "ct.ask_note"), "0912 345 678, fb: Dũng")
    elif action == "d" and a:
        c = await call(S.contacts.get, team, user, int(a))
        await edit(cq, t(lang, "ct.confirm_delete", name=esc(c["name"])),
                   kb([(t(lang, "btn.yes_delete"), f"ct:dy:{a}"), (t(lang, "btn.cancel"), f"ct:v:{a}")]))
    elif action == "dy" and a:
        c = await call(S.contacts.delete, team, user, int(a))
        await edit(cq, t(lang, "ct.deleted", name=esc(c["name"])), kb([(t(lang, "ct.btn_list"), "ct:l")]))
    elif action == "ok":
        items = get_state(pk)
        del_state(pk)
        if not items:
            await edit(cq, t(lang, "err.menu_expired"))
            return
        r = await call(S.contacts.save_many, team, user, items)
        await edit(cq, t(lang, "ct.saved", added=r["added"], updated=r["updated"]), kb([(t(lang, "ct.btn_list"), "ct:l")]))
    elif action == "x":
        del_state(pk)
        await edit(cq, t(lang, "cancelled"))


async def fee_picker(ev, entry, lang, match_id: int, amount: int | None, total: int | None = None) -> None:
    """Who pays the match fee (`amount` each, or `total` split): members not charged for it yet, nobody ticked."""
    from .team import open_picker
    x = await call(S.matches.get, tid(entry), ev.from_user.id, match_id)
    done = {p["member_id"] for p in x.get("players") or []}
    members = [m for m in await call(S.members.list_members, tid(entry), ev.from_user.id)
               if m["status"] == "active" and m["id"] not in done]
    if not members:
        await say(ev, t(lang, "mt.fee_nobody"))
        return
    await open_picker(ev, lang, {
        "kind": "match_fee",
        "title": t(lang, "mt.fee_pick_split", match=match_line(lang, x), total=money(total, lang)) if total
        else t(lang, "mt.fee_pick", match=match_line(lang, x), amount=money(amount, lang)),
        "options": [{"id": m["id"], "label": m["name"]} for m in members], "selected": [],
        "data": {"match_id": match_id, "amount": amount, "total": total}})


# ---- typed replies for the prompts above ------------------------------------------------------------

def _mine(message: Message) -> bool:
    if not message.text or message.text.startswith("/"):
        return False
    st = get_state(input_key(message.bot.id, message.chat.id))
    return bool(st) and str(st.get("type", "")).startswith(("mt_", "ct_"))


@router.message(F.text, _mine)
async def on_reply(message: Message, entry, lang):
    key = input_key(message.bot.id, message.chat.id)
    st = get_state(key)
    del_state(key)
    if not await allow(message, entry, lang, "manager"):
        return
    text, kind, team, user = message.text.strip(), st["type"], tid(entry), message.from_user.id
    today = date.today()

    def again(prompt_key: str, placeholder: str):
        return ask(message, lang, st, t(lang, "err.invalid") + "\n\n" + t(lang, prompt_key), placeholder)

    if kind == "mt_add_day":
        p = parse_match(text, today)
        if not p:
            await again("mt.type_day", "7/12")
            return
        await add_day(message, entry, lang, p["day"])
    elif kind == "mt_add_time":
        p = parse_match(f"{date.fromisoformat(st['day']):%d/%m/%Y} {text}", today)
        st.update({"at": p["at"], "place": p["place"]})
        await add_opponent(message, entry, lang, st)
    elif kind == "mt_add_opp" and not parse_phone(text):
        await add_save(message, entry, lang, st, text)
    elif kind in ("mt_add_opp", "mt_add_opp_new"):  # with a phone, or after ➕: saved to the contacts too
        name = await new_opponent(message, entry, lang, text)
        if not name:
            await again("mt.ask_new_opp", "FC Moreh 0912 345 678")
            return
        await add_save(message, entry, lang, st, name, "mt.added_contact")
    elif kind == "mt_when":
        x = await call(S.matches.get, team, user, st["id"])
        p = parse_match(text, today) or parse_match(f"{date.fromisoformat(x['day']):%d/%m/%Y} {text}", today)
        if not p:
            await again("mt.ask_when", "7/12 19h @Sân A")
            return
        changes = {"day": p["day"]}
        if p["at"]:
            changes["at"] = p["at"]
        if p["place"]:
            changes["place"] = p["place"]
        await call(S.matches.update, team, user, st["id"], changes)
        await show_match(message, entry, lang, st["id"], t(lang, "mt.updated") + "\n\n", edit_in_place=False)
    elif kind in ("mt_opp", "mt_opp_new") and (kind == "mt_opp_new" or parse_phone(text)) and text != "-":
        name = await new_opponent(message, entry, lang, text)
        if not name:
            await again("mt.ask_new_opp", "FC Moreh 0912 345 678")
            return
        await call(S.matches.update, team, user, st["id"], {"opponent": name})
        await show_match(message, entry, lang, st["id"], t(lang, "mt.updated_contact") + "\n\n", edit_in_place=False)
    elif kind in ("mt_opp", "mt_opp_new"):
        await call(S.matches.update, team, user, st["id"], {"opponent": None if text == "-" else text})
        await show_match(message, entry, lang, st["id"], t(lang, "mt.updated") + "\n\n", edit_in_place=False)
    elif kind == "mt_fee":
        amount = parse_amount(text)
        if not amount or amount % 1000:
            await again("mt.ask_fee_short", "50k")
            return
        await fee_picker(message, entry, lang, st["id"], amount)
    elif kind in ("mt_fee_total", "mt_fee_newtotal", "mt_fee_amount"):
        amount = parse_amount(text)
        if not amount or amount % 1000:
            await again("mt.ask_fee_short", "500k")
            return
        if kind == "mt_fee_total":
            await fee_picker(message, entry, lang, st["id"], None, amount)
        else:
            r = await call(S.matches.set_fee, team, user, st["id"],
                           **({"total": amount} if kind == "mt_fee_newtotal" else {"amount": amount}))
            await fee_changed(message, entry, lang, r, edit_in_place=False)
    elif kind == "mt_money":
        amount, note = amount_and_title(text)
        if " " not in text.strip():
            amount, note = parse_amount(text), None
        if not amount:
            await again("mt.ask_" + st["kind"], "300k tiền sân")
            return
        r = await call(S.matches.record_money, team, user, st["id"], st["kind"], amount, note)
        G = group_lang(entry)
        key = "expense" if st["kind"] == "paid" else "income"
        await show_match(message, entry, lang, st["id"],
                         t(lang, f"mt.recorded_{st['kind']}", amount=money(amount, lang), balance=money(r["balance"], lang))
                         + "\n\n", edit_in_place=False)
        await broadcast(entry, t(G, f"group.{key}", amount=money(amount, G), title=esc(r["title"]), by=esc(r["by"]),
                                 date=t(G, "group.on_date", date=r["at"][:10]) if r["backdated"] else "",
                                 balance=money(r["balance"], G)))
    elif kind == "mt_note":
        await call(S.matches.update, team, user, st["id"], {"note": None if text == "-" else text})
        await show_match(message, entry, lang, st["id"], t(lang, "mt.updated") + "\n\n", edit_in_place=False)
    elif kind == "mt_reason":
        x = await call(S.matches.cancel, team, user, st["id"], text)
        await announce_cancel(entry, x)
        await show_match(message, entry, lang, st["id"], t(lang, "mt.cancelled") + "\n\n", edit_in_place=False)
    elif kind == "mt_mday":
        if not text.isdigit() or not 1 <= int(text) <= 31:
            await again("mt.ask_mday", "15")
            return
        await sched_time(message, lang, {"every": "monthly", "mday": int(text)})
    elif kind == "mt_sched":
        p = parse_match(f"{today:%d/%m/%Y} {text}", today)
        await sched_opponent(message, entry, lang, st, p["at"], p["place"] or p["opponent"])
    elif kind in ("mt_sched_new_opp", "mt_sched_new_opp_c"):
        if kind == "mt_sched_new_opp" and not parse_phone(text):
            name = text
        else:
            name = await new_opponent(message, entry, lang, text)
        if not name:
            await again("mt.ask_new_opp", "FC Moreh 0912 345 678")
            return
        await sched_save(message, entry, lang, st, st.get("at"), st.get("place"), name)
    elif kind in ("mt_sched_opp", "mt_sched_opp_new"):
        if kind == "mt_sched_opp" and (text == "-" or not parse_phone(text)):
            name = None if text == "-" else text
        else:
            name = await new_opponent(message, entry, lang, text)
            if not name:
                await again("mt.ask_new_opp", "FC Moreh 0912 345 678")
                return
        r = await call(S.matches.update_schedule, team, user, st["id"], {"opponent": name})
        text_, markup = sched_card(lang, await call(S.matches.get_schedule, team, user, st["id"]))
        await message.answer(t(lang, "mt.sched_updated", n=r["moved"]) + "\n\n" + text_, reply_markup=markup)
    elif kind == "mt_sched_at":
        p = parse_match(f"{today:%d/%m/%Y} {text}", today)
        changes = {"at": p["at"], "place": p["place"] or p["opponent"]} if text != "-" else {"at": None, "place": None}
        changes = {k: v for k, v in changes.items() if v is not None or text == "-"}
        if not changes:
            await again("mt.ask_sched_edit_time", "19h @Sân Mỹ Đình")
            return
        r = await call(S.matches.update_schedule, team, user, st["id"], changes)
        text_, markup = sched_card(lang, await call(S.matches.get_schedule, team, user, st["id"]))
        await message.answer(t(lang, "mt.sched_updated", n=r["moved"]) + "\n\n" + text_, reply_markup=markup)
    elif kind == "ct_add":
        lines = [x for x in text.splitlines() if x.strip()]
        p = parse_contact(text) if len(lines) == 1 else None
        if not p:
            await contacts_preview(message, entry, lang, text)  # several teams: show them, then save
            return
        await contact_next(message, entry, lang, p)
    elif kind in ("ct_name", "ct_phone", "ct_note"):
        if kind == "ct_name":
            changes = {"name": text}
        elif kind == "ct_phone":
            phone = None if text == "-" else parse_phone(text)
            if text != "-" and not phone:
                await again("ct.ask_phone", "0912 345 678")
                return
            changes = {"phone": phone}
        else:
            changes = {"note": None if text == "-" else text}
        await call(S.contacts.update, team, user, st["id"], changes)
        c = await call(S.contacts.get, team, user, st["id"])
        if st.get("fresh"):  # still adding: keep the short card
            text_, markup = added_view(lang, c, t(lang, "ct.updated"))
            await message.answer(text_, reply_markup=markup)
            return
        text_, markup = contact_view(lang, c)
        await message.answer(t(lang, "ct.updated") + "\n\n" + text_, reply_markup=markup)
