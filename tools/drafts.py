"""Captions from code: a true, varied draft for every slot, and checks on what a caption claims.

{n} is the name (marked with **), {a} its artist, {o} the previous #1, and the rest are numbers from the
slot's facts. A line is used only if every blank has a value and the caption passes moments.py."""
import re
import zlib
from collections import Counter

import moments

FACTS = {
    "o": r"^took #1 from (.+)$",
    "held": r" had been #1 for (\d+ days?)$",
    "rise": r"^reached #1 (\d+ (?:days?|hours?)) after entering$",
    "gain": r"^gained (\d+ plays) in 1 day$",
    "climb": r"^up (\d+ places) in 1 day",
    "stay": r"^(?:just reached )?(\d+ days) in the top 12",
    "top": r"^(\d+ days) at #1 so far$",
    "away": r"^back in the top 12 after (\d+ days?)",
    "off": r"^back at #1 after (\d+ days?)",
    "many": r"^(\d+) new \w+ by ",
}
LINES = {
    "new_1": [
        "{n} kicks {o} off the throne.", "Move over, {o}: {n} is driving now.", "{n} needed {rise} to rule.",
        "{o} blinked. {n} did not.", "{rise} from newcomer to ruler: {n}.", "{n} jumps {climb} and grabs the crown.",
        "{gain} in a day, and {n} owns the room.", "{o} had {held} up there. {n} ends it.", "New boss in town: {n}.",
        "The crown changes heads: {n}.", "{n} crashes the throne room.", "{a} takes the wheel with {n}.",
        "{n} steps over {o} and into the light.", "Knock knock, {o}. It's {n}.", "All rise for {n}.",
        "{n} cuts the line. Sorry, {o}.", "It took {rise}, and {n} runs the place.", "{o} loses the crown to {n}.",
        "One day, {gain}: {n} meant business.", "{n} has the aux now."],
    "return_1": [
        "{n} wants the crown back, and gets it.", "Miss me? {n} is on top again.", "{off} off, and {n} reclaims the throne.",
        "{o} was keeping the seat warm for {n}.", "{n} is back in charge.", "The throne remembers {n}.",
        "{n} returns to collect the crown.", "Round two goes to {n}.", "{o} only borrowed it. {n} is back.",
        "Back on top after {off}: {n}.", "{n} takes back the keys.", "Guess who's back: {n}.",
        "{n} and the crown, together again.", "{off} off the throne was plenty for {n}."],
    "long_stay": [
        "{stay} in, and {n} still has a seat.", "{n} has basically moved in: {stay}.", "{stay} and counting for {n}.",
        "Someone should charge {n} rent after {stay}.", "{n} is still here. That's {stay}.", "{stay} deep, {n} won't budge.",
        "Part of the furniture: {n}, {stay}.", "{stay} on the chart. {n} has stamina."],
    "entry": [
        "{n} walks in for the first time.", "Fresh face at the table: {n}.", "Say hello to {n}.", "{n} pulls up a chair.",
        "{a} sends in {n}.", "New in the race: {n}.", "{n} squeezes through the door.", "First lap for {n}.",
        "{n} has entered the chat.", "Make some room for {n}."],
    "exit": [
        "{n} slips out after {stay}.", "Lights out for {n}.", "{n} leaves the party.", "{stay}, then the door: {n}.",
        "{n} bows out.", "No seat left for {n}.", "{n} drops off the board.", "So long, {n}. {stay} was a good run."],
    "comeback": [
        "{n} is back after {away}.", "{away} away didn't stop {n}.", "Look who's back: {n}.", "{n} finds its way back in.",
        "{n} wasn't finished.", "Second wind for {n}.", "{n} sneaks back in after {away}.", "Gone {away}, now {n} is back."],
    "arrivals": ["{n} brought friends: {many} new ones.", "{many} new arrivals at once from {n}."],
    "opening": ["{n} starts out in front.", "First in the lead: {n}."],
}
ANY = ["All eyes on {n}.", "Keep an eye on {n}.", "{n}, everyone.", "Eyes on {n}.", "{n}!", "Look: {n}.", "Now showing: {n}.", "{a}: {n}.", "{n} by {a}."]


SMALL = {"the", "a", "an", "of", "for", "in", "and", "so", "to", "with", "is", "my", "on", "&", "-"}   # no shortened title ends here


def blanks(option, name):
    found = {"n": f"**{name}**", "a": option["artist"]}
    for fact in option["facts"]:
        for key, pattern in FACTS.items():
            if (m := re.search(pattern, fact)) and key not in found:
                found[key] = moments.short(m[1]) if key == "o" else m[1]
    return {k: v for k, v in found.items() if v}


def start(line):
    """The opening words, counted the way moments.py does."""
    return " ".join(re.sub(r"\*\*.+?\*\*", "_", line).lower().split()[:3])


def write(slots, earlier={}):
    """One caption per slot, the earlier one if it still passes. The same input always gives the same captions."""
    used, starts, featured, made = Counter(), Counter(), Counter(), []
    for s in slots:
        line = earlier.get(str(s["frame"]), "").strip()
        if line and starts[start(line)] < 3 and not moments.problems_in(line, s) and not claims(line, s):
            name = re.search(r"\*\*(.+?)\*\*", line)[1]
            name = next((o["name"] for o in s["options"] if name in o["name"]), name)
            if s["lead"] or featured[name] < 3:
                starts[start(line)] += 1
                featured[name] += not s["lead"]
                made.append((s["frame"], line))
                continue
        options = sorted(s["options"], key=lambda o: featured[o["name"]] >= 3)
        choices = []
        for rank, o in enumerate(options):
            full = moments.short(o["name"])
            words = full.split()
            for name in dict.fromkeys([full] + [" ".join(words[:n]).rstrip(":,-(") for n in range(len(words) - 1, 0, -1)
                                                if words[n - 1].lower() not in SMALL]):
                values = blanks(o, name)
                for text in LINES.get(o["kind"], []) + ANY:
                    if any(b not in values for b in re.findall(r"{(\w+)}", text)):
                        continue
                    line = re.sub(r"([.!?])\*\*[.!?]", r"\1**", text.format(**values))     # a title with its own full stop
                    if starts[start(line)] < 3 and not moments.problems_in(line, s) and not claims(line, s):
                        order = (rank, used[text] + 9 * (text in ANY), zlib.crc32(f"{s['frame']}{text}".encode()))
                        choices.append((order, text, line, o["name"]))
                if choices:
                    break
            if choices:
                break
        if not choices:
            made.append((s["frame"], ""))
            continue
        _, text, line, name = min(choices)
        used[text] += 1
        starts[start(line)] += 1
        featured[name] += not s["lead"]
        made.append((s["frame"], line))
    return made


# What a caption says, and the fact it needs. Only facts about the marked name count.
CLAIMS = [
    (r"\b(first[- ]tim\w+|for the first time|debuts?|newcomer|brand[- ]new|fresh[- ]faced?)\b",
     r"first time|first entered .* hours? ago|first (song|album|new)|after entering|\d+ new", "a first appearance"),
    (r"\b(returns?|reclaims?|comeback|is back|back (in|at|on)|again)\b", r"\bback\b|return", "a return"),
    (r"\b(bows? out|drops? out|slips? out|(?<!no )exits?|leaves|says? goodbye|farewell)\b", r"dropped out", "an exit"),
    (r"\b(neck and neck|photo finish|breathing down|on the heels|inches from|a whisker)\b", r"ahead|behind|\btied?\b|level", "a close race"),
]
MEANINGS = [
    (r"(\d+) (days?|hours?) (?:at #1|on top|on the throne|in charge)", r"{0} {1}s? at #1|#1 for {0} {1}", "time at #1"),
    (r"(\d+) (days?) (?:in the top|into (?:a|the|its|their) (?:stay|run))", r"{0} {1}s? in the top 12", "days in the top 12"),
    (r"(\d+) (days?|hours?) (?:away|off|gone)\b", r"after {0} {1}|first new .* in {0} {1}", "time away"),
]


def claims(sentence, slot):
    """Claims that the facts for the marked name do not support."""
    marked = re.search(r"\*\*(.+?)\*\*", sentence)
    if not marked:
        return []
    name = marked[1]
    # The closest match only, so "Love" is not judged by the facts of "Love Me".
    options = next((found for test in (lambda o: name in (o["name"], moments.short(o["name"])),
                                       lambda o: o["name"].startswith(name), lambda o: name in o["name"],
                                       lambda o: name in o["artist"])
                    if (found := [o for o in slot["options"] if test(o)])), [])
    facts = [f for o in options for f in o["facts"]]
    text = sentence
    for o in slot["options"]:
        for name in (marked[0], o["name"], moments.short(o["name"])):
            text = text.replace(name, "_")
    found = [f"'{m[0]}' claims {what}, and no fact says so" for said, needs, what in CLAIMS
             if (m := re.search(said, text, re.I)) and not any(re.search(needs, f, re.I) for f in facts)]
    for said, needs, what in MEANINGS:
        for m in re.finditer(said, text, re.I):
            need = needs.format(m[1], m[2].rstrip("s"))
            if not any(re.search(rf"\b{need}|(?<!\d){need}", f) for f in facts):
                found.append(f"'{m[0]}' gives {what}, but that number means something else in the facts")
    return found
