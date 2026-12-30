"""Editorial gate and Nigeria-impact engine.

The product promise is not "everything the feeds saw".  A story enters the
main briefing only when we can say, concretely, who in Nigeria is affected and
through what path.  Everything else is either a small World Watch item or is
left out.  Rules are transparent and deterministic: no paid AI, no invented
facts, and no generic "effect not clear yet" filler in the main briefing.
"""
from __future__ import annotations

import re
from functools import lru_cache

NIGERIAN_PUBLISHERS = {
    "Premium Times", "Punch", "Vanguard", "ThisDay", "TheCable", "Daily Post",
    "Sahara Reporters", "Channels TV", "BusinessDay", "Nairametrics",
    "Guardian Nigeria",
}
NIGERIA_PLACES = [
    "Nigeria", "Nigerian", "Lagos", "Abuja", "FCT", "Kaduna", "Kano", "Ibadan",
    "Enugu", "Port Harcourt", "Rivers", "Benue", "Jigawa", "Sokoto", "Nasarawa",
    "Owerri", "Imo", "Abia", "Anambra", "Delta", "Edo", "Ondo", "Osun", "Oyo",
    "Kwara", "Kogi", "Niger State", "Plateau", "Bauchi", "Borno", "Adamawa",
    "Taraba", "Yobe", "Zamfara", "Katsina", "Kebbi", "Gombe", "Cross River",
    "Akwa Ibom", "Bayelsa", "Ebonyi", "Ekiti", "Ogun", "Lokoja", "Maiduguri",
    "Jos", "Abeokuta", "Ilorin", "Calabar", "Uyo", "Asaba", "Akure", "Osogbo",
    "Ado Ekiti", "Awka", "Yenagoa", "Makurdi", "Minna", "Lafia", "Dutse",
    "Birnin Kebbi", "Gusau", "Damaturu", "Jalingo", "Yola", "Bauchi",
    "Lake Chad", "Niger Delta", "naira", "Dangote", "NNPC", "CBN", "INEC",
    "AEDC", "Boko Haram", "ISWAP", "Kafanchan", "Southern Kaduna", "Otukpo", "Ekpoma",
]
WEST_AFRICA = ["Cameroon", "Niger", "Chad", "Benin", "Ghana", "Mali",
               "Burkina Faso", "Togo", "Senegal", "Guinea", "Sierra Leone",
               "Liberia", "Côte d'Ivoire", "Ivory Coast", "Lake Chad"]
NOISE_PATTERNS = [
    r"\b(opinion|editorial|column|reflection|reflections|commentary)\b",
    r"\b(celebrity|entertainment|music video|album|movie|film premiere|fashion|beauty|lifestyle|grocery store|taste of home|second sleep|middle ages)\b",
    r"\b(quilox|nightclub|hugged (?:the )?man who slapped|slapped me|how i hugged|davido|wizkid|burna boy|tiwa savage|nollywood gossip|red carpet|baby mama|baby daddy)\b",
    r"\b(promoted|sponsored|advertorial)\b",
    r"\b(football|soccer|premier league|champions league|goalkeeper|striker|transfer window|match preview)\b",
    r"\b(promotes? \d+ academics|appoints? .*professor|convocation|matriculation)\b",
    r"\b(birthday|wedding|burial ceremony|thanksgiving service)\b",
    r"^video\b|\b(campaigns in|at .* rally|unveils .* blueprint|accuses .* of|condemns destruction|laments|hails|vows to secure|needs systems, not strongmen|best ways to convert|inside \d+ executives|grassroots mobilisation)\b",
    r"(, by [a-z]+ [a-z]+$|warns .* against recognising|was on my payroll|train \d+ volunteers|\blauds\b|confident of .* success|\bblasts lawmakers\b|\btrade words\b|demand new governance|peaceful 2027 poll|weaponisation of poverty|laid strong foundation|donating to movement|urges .* to review leadership|performance scorecard|nation at crossroads|collect your pvcs, participate|protesters clash during uk demonstrations)",
]
CONSEQUENCE_CATEGORIES = {"energy", "economy", "conflict", "disaster",
                          "health", "transport", "food"}
TRANSMISSION_PATTERNS = [
    (r"\b(oil|crude|opec|refiner|pipeline|gas export|lng|petrol|diesel)\b", "oil"),
    (r"\b(wheat|grain|rice imports?|fertili[sz]er|food prices?|grain corridor)\b", "food"),
    (r"\b(shipping|canal|suez|red sea|strait|port blockade|freight|vessel attack)\b", "shipping"),
    (r"\b(federal reserve|us interest rates?|dollar index|tariffs?|sanctions?)\b", "money"),
    (r"\b(ebola|lassa|cholera|mpox|pandemic|outbreak)\b", "health"),
]


@lru_cache(maxsize=1024)
def _compiled(pattern: str):
    # Editorial rules pass hundreds of distinct pattern strings; compiling
    # them per event thrashes the re cache.  Compile each once.
    return re.compile(pattern, re.I)


def _has(text: str, patterns) -> bool:
    return any(_compiled(p).search(text) for p in patterns)


_PLACE_PATTERNS = [(place, _compiled(r"\b" + re.escape(place) + r"\b"))
                   for place in NIGERIA_PLACES + WEST_AFRICA]
_NIGERIA_PLACE_RE = _compiled(
    r"\b(?:" + "|".join(re.escape(p) for p in NIGERIA_PLACES) + r")\b")
_WEST_AFRICA_RE = _compiled(
    r"\b(?:" + "|".join(re.escape(p) for p in WEST_AFRICA) + r")\b")


def _place(location: str, headline: str) -> str:
    loc = (location or "").split(",")[0].strip()
    if loc and loc.lower() not in {"nigeria", "location unclear", "location not specified"}:
        return loc
    for place, pattern in _PLACE_PATTERNS:
        if pattern.search(headline):
            return place
    return "Nigeria"


_TRUNCATED_ENDINGS = {
    "a", "an", "the", "to", "for", "with", "of", "in", "on", "at", "by",
    "from", "into", "over", "under", "against", "about", "after", "before",
    "and", "or", "but", "as", "than", "that", "who", "which", "while",
}
_TRUNCATED_VERBS = {
    "instruct", "instructed", "order", "ordered", "tell", "told", "ask",
    "asked", "urge", "urged", "warn", "warned", "direct", "directed",
}

def is_truncated_headline(headline: str = "") -> bool:
    """True when a headline visibly stops before completing its clause.

    Feed slugs and some RSS titles cut quoted speech mid-thought, e.g.
    "I didnt instruct endsars protesters to".  Such an item must be repaired
    from a complete title/description or kept out of the main briefing.
    """
    text = re.sub(r"\s+", " ", (headline or "")).strip(" \t\r\n\"'“”‘’")
    if not text:
        return True
    if text.endswith(("...", "…", ",", ":", ";", "-", "–", "—")):
        return True
    if re.search(r"(?:\d|%)[.!?]?$", text):
        return False
    words = re.findall(r"[A-Za-z][A-Za-z']*", text.lower())
    if not words:
        return True
    if words[-1] in _TRUNCATED_ENDINGS:
        return True
    # "didn't instruct protesters" still lacks the instructed action/object.
    if any(w in _TRUNCATED_VERBS for w in words[-4:]) and len(words) <= 7:
        return True
    # Unbalanced quote usually means the quoted clause was cut.
    if text.count('"') % 2 == 1 or text.count("“") != text.count("”"):
        return True
    return False


def repair_headline(headline: str = "", summary: str = "",
                    candidates: list[str] | None = None) -> str:
    """Return a complete headline, or '' when repair is not safe.

    Candidates are complete titles from a URL slug or article metadata.
    Otherwise the first complete summary sentence can stand in when it is
    clearly about the same subject.  We never invent the missing object.
    """
    headline = re.sub(r"\s+", " ", (headline or "")).strip()
    if headline and not is_truncated_headline(headline):
        return headline
    head_tokens = {w for w in re.findall(r"[a-z0-9]+", headline.lower())
                   if len(w) > 2 and w not in {"didnt", "didn", "the", "and"}}
    for candidate in candidates or []:
        cand = re.sub(r"\s+", " ", (candidate or "")).strip()
        if not cand or is_truncated_headline(cand) or len(cand) < 18:
            continue
        cand_tokens = set(re.findall(r"[a-z0-9]+", cand.lower()))
        if not head_tokens or len(head_tokens & cand_tokens) >= min(2, len(head_tokens)):
            return cand
    # RSS descriptions often contain the full sentence the title cut off.
    for sentence in re.split(r"(?<=[.!?])\s+", summary or ""):
        sent = re.sub(r"\s+", " ", sentence).strip(" \"“”")
        sent = re.sub(r"^(?:[A-Z][A-Za-z ]+ reports?:)\s*", "", sent)
        if not (30 <= len(sent) <= 170) or is_truncated_headline(sent):
            continue
        sent_tokens = set(re.findall(r"[a-z0-9]+", sent.lower()))
        if head_tokens and len(head_tokens & sent_tokens) >= min(3, len(head_tokens)):
            return sent.rstrip(".")
    return ""


def _specific_place(location: str, headline: str, summary: str = "") -> str:
    """Prefer a named town/community in the story over a broad state label."""
    text = f"{headline} {summary}"
    for place in ("Kafanchan", "Southern Kaduna", "Otukpo", "Ekpoma", "Lake Chad", "Maiduguri",
                  "Lokoja", "Owerri", "Jos", "Makurdi", "Port Harcourt"):
        if re.search(r"\b" + re.escape(place) + r"\b", text, re.I):
            if place == "Kafanchan" and re.search(r"\bKaduna\b", text, re.I):
                return "Kafanchan in Kaduna State"
            return place
    return _place(location, headline)


def _is_border_story(headline: str, summary: str, location: str) -> bool:
    """Border language requires explicit, non-contradictory border evidence.

    A contaminated/merged summary mentioning Lake Chad must not turn an
    inland Kaduna/Kafanchan ambush into a border story.
    """
    pattern = (r"\b(border|frontier|Lake Chad|Cameroon|Cameroonian|Chad|"
               r"Niger Republic|cross-border|border communities)\b")
    if re.search(pattern, f"{headline} {location}", re.I):
        return True
    inland = re.search(
        r"\b(Kaduna|Kafanchan|Kano|Abuja|Lagos|Benue|Plateau|Zamfara|Katsina|"
        r"Sokoto|Edo|Ondo|Osun|Oyo|Enugu|Anambra|Imo|Abia|Rivers|Delta)\b",
        f"{headline} {location}", re.I)
    if inland:
        return False
    return bool(re.search(pattern, summary or "", re.I))


def specific_why(*, headline: str, summary: str = "", category: str = "world",
                 country: str = "", location: str = "") -> str | None:
    """Concrete Nigeria consequence, or None if we cannot articulate one."""
    text = f"{headline} {summary}".lower()
    place = _specific_place(location, headline, summary)
    in_nigeria = country == "Nigeria" or bool(_NIGERIA_PLACE_RE.search(f"{headline} {location}"))

    if _has(text, [r"concert.*death|death.*concert|stampede|crowd crush|fatal concert|manhunt.*concert|concert.*manhunt"]):
        return (f"Families in {place} are dealing with deaths and injuries, while promoters, venues and "
                f"{place} safety officials face questions over crowd control, exits, medical cover and permits.")
    if _has(text, [r"pvc collection|voter registration|inec extends|collection deadline"]):
        return ("Voters who have not collected their PVCs gain time to secure the card they need to vote; "
                "INEC offices and collection centres will feel the queues, and parties will watch whether "
                "the extension changes turnout in 2027.")
    if _has(text, [r"appeal court|court.*candidacy|presidential candidacy|judgment in appeal"]):
        return ("The ruling will decide whose name can appear on the ballot and whether voters have that "
                "choice in 2027; parties also face campaign and legal costs while the case hangs over them.")
    if _has(text, [r"insurance.*claims|insurers.*settlement|claims from .* crash"]):
        return ("Crash victims’ families and injured passengers need prompt payment for treatment, funerals "
                "and lost income; insurers and the aviation regulator must show claims will not stall in paperwork.")
    if _has(text, [r"liquidity mop-up|omo allotment|open market operation"]):
        return ("When the Central Bank mops up liquidity, banks have less cash to lend and treasury "
                "yields can rise; that reaches business borrowing, government debt costs and, if it "
                "steadies the naira, the price of imported goods.")
    if _has(text, [r"external reserves|reserves to rise"]):
        return ("Stronger reserves can help the Central Bank defend the naira and pay for imports, while "
                "liquidity mop-ups affect bank lending, treasury yields and how much credit reaches businesses.")
    if _has(text, [r"e-10 petrol|petrol.*vehicle damage|fuel quality|adulterated fuel"]):
        return ("Motorists risk engine damage and repair bills if fuel quality or blending is wrong, while "
                "transporters pass higher maintenance and fuel costs into fares and food prices.")
    if _has(text, [r"natural gas.*fid|gas.*final investment|investment pipeline|investment.*billion"]):
        return ("Large energy investment can create construction and supplier jobs and future government "
                "revenue, but households benefit only if gas reaches power plants, factories and cooking-gas supply.")
    if _has(text, [r"budget.*into law|signs .*budget|budget of"]):
        return (f"The budget decides what {place} can spend on roads, hospitals, schools, security and salaries, "
                "and how much borrowing or tax pressure is needed to fund those promises.")

    # Political/legal accountability is not a village-attack template, even
    # when the story mentions police, soldiers or protesters.
    if _has(text, [r"endsars|end sars|police brutality|protesters?.*(?:court|inquiry|panel|compensation)|"
                   r"(?:court|tribunal|inquiry|panel).*(?:protest|police|soldiers?)"]):
        return ("For EndSARS victims’ families, protesters and the security services, the consequence is "
                "accountability and public trust: who gave orders, whether compensation and discipline "
                "follow, and whether Nigerians can protest without fearing a repeat.")
    if _has(text, [r"\b(court|tribunal|judge|judgment|appeal|prosecution|trial)\b"]) and \
            _has(text, [r"protest|police|soldier|security|rights|detain|arrest"]):
        return (f"The legal outcome in {place} will shape police and security conduct, victims’ access to "
                "compensation, and public confidence that abuses or unlawful orders carry consequences.")

    # Security: name the people and the local knock-on effects.  Border
    # consequences are used only when the story itself is a border story.
    border_story = _is_border_story(headline, summary, location)
    if border_story and _has(text, [r"boko haram|iswap|insurgent|militant|soldier|troops|ambush|attack|kill"]):
        return ("Border communities around Lake Chad and the Cameroon frontier face the immediate risk: "
                "families can be displaced, farms and cross-border trade routes disrupted, and Nigerian "
                "troops may be pulled into a stronger border posture.")
    if _has(text, [r"military.*rescu|rescu.*terrorists?|rescued many abductees"]):
        return (f"Families of the abductees freed around {place} need medical checks and a safe return home, "
                "while the operation’s value will be judged by whether camps, supply routes and remaining "
                "captives are accounted for, not only by terrorists killed.")
    if _has(text, [r"police rescue|rescue abducted|rescued abducted"]):
        return (f"The rescued person’s family in {place} gets relief first; neighbours will look for arrests, "
                "recovery of ransom or weapons, and visible patrols on the route the abductors used.")
    if _has(text, [r"rescu\w+.*(?:kidnap|abduct|hostage|victims?)|(?:kidnap|abduct).*rescu|freed from (?:kidnappers|abductors)|regain\w* freedom"]):
        return (f"For the rescued people and their families in {place}, the immediate questions are medical "
                "care, trauma support and whether arrests follow; neighbours will also judge whether the "
                "roads, farms and schools used by the kidnappers are now safer.")
    if _has(text, [r"kidnap|abduct|hostage"]):
        return (f"Families in {place} face ransom demands and fear of travel, while schools, farms and "
                "road transport can shut down until people are released and the route is secured.")
    if _has(text, [r"ambush"]) and _has(text, [r"security personnel|soldiers?|police|officers?|troops|patrol|escort"]):
        return (f"Families of the security personnel and communities around {place} bear the immediate cost. "
                "An ambush on a patrol can thin out local protection, slow movement on nearby roads, and "
                "make traders, farmers and schoolchildren avoid routes they depend on until patrols and "
                "investigations restore confidence.")
    if _has(text, [r"ambush"]):
        return (f"Travellers and communities around {place} face the immediate danger, while transport "
                "operators and traders may suspend the affected route until security agencies clear it.")
    if _has(text, [r"community attack|village attack|attack on (?:a )?(?:village|community|town)|massacre|gunmen attack|armed men attack"]):
        return (f"Households in {place} face deaths, injuries and flight from their homes; farming, markets "
                "and schooling can stop for weeks if residents do not feel safe returning.")
    if _has(text, [r"bomb|explosion|suicide attack|ied"]):
        return (f"People near the blast in {place}, nearby businesses and transport users face injury, damage "
                "and closures while investigators search for further devices and those responsible.")
    if _has(text, [r"clash|gun battle|shootout"]):
        return (f"Residents of {place} risk being caught in further fighting, while road closures and curfews "
                "can interrupt work, markets and access to hospitals.")
    if _has(text, [r"killing of|killed|murder|dead bodies|persons? (?:killed|dead)"]) and in_nigeria:
        return (f"Families in {place} are burying victims and waiting for arrests, while residents judge "
                "whether curfews, patrols or community policing actually make farms, markets and night "
                "travel safer after the killings.")
    if category == "conflict" and in_nigeria:
        return (f"People in {place} are directly exposed to this security incident: movement, markets and "
                "public services can be disrupted, and the response will show whether local protection is "
                "strong enough to prevent a repeat.")
    if category == "conflict" and border_story and bool(_WEST_AFRICA_RE.search(f"{headline} {location}")):
        return (f"Violence in {place} matters to Nigeria through border communities, displacement into "
                "northern states, smuggling and armed-group movement, and pressure on joint security operations.")

    # Health.
    if _has(text, [r"lassa|cholera|ebola|mpox|outbreak|epidemic"]) and _has(text, [r"death|fatal|case|spread|record"]):
        return ("Hospitals and state health teams must find and isolate cases quickly; households face "
                "the risk through close contact and, for Lassa, contaminated food or rat exposure. "
                "Late treatment is what turns a treatable illness into deaths.")
    if _has(text, [r"maternal mortality|under-five|child mortality|infant mortality"]):
        return (f"For mothers and young children in {place}, this is about whether clinics have staff, "
                "blood, transport and referral care when labour or childhood illness turns dangerous. "
                "It also tests whether state health spending is reaching rural facilities.")
    if _has(text, [r"health insurance|insurance enrolment|healthcare|hospital|clinic|vaccine|immunisation|immunization"]):
        return (f"Patients in {place} feel this at the clinic desk: who can afford care, which facilities "
                "are covered, and whether treatment is delayed until families can raise cash.")
    if category == "health" and in_nigeria:
        return (f"Patients, health workers and families in {place} are affected first, through clinic "
                "capacity, medicine supply, out-of-pocket costs and how fast officials contain the risk.")

    # Energy and power.
    if _has(text, [r"power outage|blackout|electricity.*outage|aedc|disco|national grid|grid collapse"]):
        return (f"Homes and businesses in {place} pay twice when supply fails: lost work and food spoilage, "
                "then generator fuel or inverter costs. Hospitals, water pumping and small manufacturers "
                "feel it first.")
    if _has(text, [r"fuel price|petrol price|diesel price|fuel scarcity|pump price|refinery|dangote.*fuel|nnpc"]):
        return ("Pump prices feed straight into transport fares, food distribution, generator costs and "
                "the price of almost everything moved by road in Nigeria.")
    if _has(text, [r"\b(oil|crude|opec|oil pipeline|gas pipeline|oil terminal|gas export|lng)\b"]):
        return ("Nigeria earns much of its foreign exchange from oil and gas, so supply or price shocks "
                "reach government revenue, the naira, fuel import costs and transport prices.")
    if category == "energy" and in_nigeria:
        return (f"Energy supply in {place} affects households, factories, hospitals and transport costs; "
                "interruptions quickly become higher prices for goods and services.")

    # Money and business.
    if _has(text, [r"naira|foreign exchange|forex|\bfx\b|central bank|\bcbn\b|interest rate|inflation"]):
        return ("A weaker naira or higher rates raise the cost of imported food, medicine, fuel inputs and "
                "machinery, while businesses and households borrowing in naira pay more to service loans.")
    if _has(text, [r"tariff|sanction|trade ban|export ban|import duty|customs"]):
        return ("Trade restrictions reach Nigerian importers and exporters through higher landing costs, "
                "delayed cargo, lost foreign buyers and higher shelf prices for affected goods.")
    if _has(text, [r"\b(tax|budget|revenue|debt|subsidy)\b"] ) and in_nigeria:
        return ("This affects what government can fund — roads, hospitals, schools and security — and what "
                "households and businesses are asked to pay through taxes, fees or reduced support.")
    if _has(text, [r"spectrum|5g|telecom|airtel|mtn|glo|broadband|internet"]):
        return ("Better or worse telecom capacity affects mobile banking, online work, school access and "
                "small businesses that depend on data and USSD every day.")
    if category == "economy" and in_nigeria:
        return (f"Businesses and households in {place} feel this through prices, jobs, credit costs and "
                "whether firms can import inputs or pay suppliers on time.")

    # Food, farming and weather.
    if _has(text, [r"agro-tech|agro tech|agriculture hub|innovation hub.*farm|farmers|fertili[sz]er|seed|irrigation"]):
        return (f"For farmers around {place}, better tools, inputs and advice can raise yields and cut losses; "
                "that reaches Nigerian food supply and market prices if the support reaches small farms, "
                "not only launch-day guests.")
    if _has(text, [r"food price|rice|wheat|maize|grain|harvest|famine|hunger"]):
        return ("Food supply shocks reach Nigerian households through market prices first, especially rice, "
                "bread, maize and cooking inputs, and squeeze families already spending most income on food.")
    if _has(text, [r"flood|heavy rain|river.*overflow|dam.*release"]):
        return (f"Families in {place} face flooded homes, cut roads, contaminated water and lost crops; "
                "food and transport prices can rise when farms and highways are underwater.")
    if _has(text, [r"drought|heatwave|wildfire"]) and (in_nigeria or _has(location, [r"africa|sahel|niger|chad|cameroon"])):
        return ("Heat, drought or fire in the region threatens crops, grazing, water supply and food prices, "
                "and can push herders and farming families into new areas in search of water.")

    # Transport and aviation.
    if _has(text, [r"plane crash|aircraft crash|runway|pilot.*last words|aviation accident"]):
        return ("Passengers, crew families and airlines face the human cost first; investigators’ findings "
                "will shape whether Nigerians trust domestic routes, insurance payouts and safety oversight.")
    if _has(text, [r"airline.*ground|grounds aircraft|bird strike|flight.*cancel|airport.*close"]):
        return ("Passengers face cancelled or retimed flights, missed connections and higher fares on the "
                "affected routes, while airlines lose aircraft time and must prove the fleet is safe.")
    if _has(text, [r"road crash|road accident|bus crash|truck crash|tanker.*explosion"]):
        return (f"Families in {place} bear the deaths and injuries, while the blocked route delays food, fuel "
                "and passengers and raises questions about vehicle checks and road enforcement.")
    if _has(text, [r"\b(shipping|canal|suez|red sea|strait|ports?|freight|vessels?)\b"]):
        return ("Nigeria imports much of its food inputs, medicine, machinery and consumer goods by sea, so "
                "route disruption becomes higher freight charges, port delays and shelf prices.")
    if category == "transport" and in_nigeria:
        return (f"Travellers and traders using routes through {place} face delays, higher fares or safety "
                "risks, and goods moving to markets can arrive late or cost more.")

    # Politics, elections and public administration.
    if _has(text, [r"electoral|inec|election|party agents|polling|voter"]):
        return ("Party agents, INEC officials and voters are the people affected: how agents are trained and "
                "how rules are applied will shape ballot handling, disputes and trust in the 2027 elections.")
    if _has(text, [r"\b(court|judge|tribunal|legal|law|act)\b"] ) and in_nigeria:
        return ("Court and legal decisions set rules businesses, officials and citizens must live under, and "
                "can change who holds office, who gets paid, or whether a policy survives.")
    if _has(text, [r"strike|protest|industrial action"]):
        return (f"Workers, students, patients and commuters in {place} feel a strike or protest through closed "
                "services, lost income and transport disruption, while government faces pressure to settle.")
    if category == "politics" and in_nigeria:
        return (f"Decisions in {place} affect public services, jobs, security and the cost of doing business; "
                "the test is whether announcements become funded action people can feel.")

    # Disasters abroad only with a real path home.
    if _has(text, [r"earthquake|tsunami"]) and (in_nigeria or _has(f"{headline} {location}", [r"africa|cameroon|ghana|benin|togo"])):
        return (f"Communities near {place} face building damage, injuries and disrupted roads or utilities; "
                "Nigerian travellers and cross-border trade in the area may also be affected.")
    if category == "disaster" and in_nigeria:
        return (f"Families in {place} face damage to homes, roads, farms and water supply, with aid and "
                "rebuilding costs falling on households and state government.")
    if _has(text, [r"humanitarian aid|food aid|displaced|refugee"]) and _has(f"{headline} {summary} {location}", [r"nigeria|africa|sahel|chad|cameroon|niger\b|sudan"]):
        return ("Displaced families need food, shelter and medical care; when aid falls short, pressure "
                "moves to host communities, border states and Nigerian agencies asked to respond.")
    return None


def specific_watch(*, headline: str, summary: str = "", category: str = "world",
                   location: str = "") -> str:
    text = f"{headline} {summary}".lower()
    place = _specific_place(location, headline, summary)
    if _has(text, [r"endsars|end sars|police brutality"]):
        return ("Watch for named responsibility, compensation or disciplinary action, and whether "
                "officials publish records that families and protesters can test.")
    if _has(text, [r"rescu\w+.*(?:kidnap|abduct|hostage)|freed from (?:kidnappers|abductors)"]):
        return (f"Watch the rescued people’s condition, arrests of suspects, and whether security "
                f"patrols around {place} change after the rescue.")
    if _has(text, [r"kidnap|abduct|hostage"]):
        return (f"Watch for proof of life, ransom demands, rescue efforts and whether schools or "
                f"transport routes around {place} close.")
    if _has(text, [r"ambush"]) and _is_border_story(headline, summary, location):
        return ("Watch for the identities of those killed, any retaliation, displacement from nearby "
                "villages, and whether border routes stay open.")
    if _has(text, [r"ambush"]):
        return (f"Watch for confirmation of the personnel killed or injured, who carried out the ambush, "
                f"arrests or patrol changes around {place}, and whether nearby roads and markets reopen.")
    if _has(text, [r"boko haram|iswap|insurgent|militant"]):
        return ("Watch for official casualty figures, displacement, retaliation and whether nearby "
                "communities receive protection before another attack.")
    if _has(text, [r"lassa|cholera|ebola|outbreak|fever"]):
        return ("Watch confirmed cases and deaths by state, hospital isolation capacity, "
                "and whether health officials issue new guidance for households.")
    if _has(text, [r"maternal|under-five|mortality"]):
        return ("Watch whether the improvement is backed by facility-level data, staffing and "
                "referral transport, or only by a headline announcement.")
    if _has(text, [r"power outage|blackout|aedc|grid"]):
        return ("Watch restoration times by district, the stated cause, and whether the same "
                "feeders fail again in the next 48 hours.")
    if _has(text, [r"electoral|inec|election|party agents"]):
        return ("Watch INEC guidance, how other parties respond, and whether agent conduct "
                "rules are enforced before campaigning intensifies.")
    if _has(text, [r"agro|farm|fertili|harvest|food"]):
        return ("Watch how many farmers actually use the support, input prices, rainfall and "
                "whether market food prices move in the coming weeks.")
    if _has(text, [r"oil|crude|opec|fuel|refinery|pipeline"]):
        return ("Watch Brent prices, Nigerian production or supply statements, pump prices "
                "and the naira over the next 72 hours.")
    if _has(text, [r"naira|inflation|interest rate|central bank|tariff|sanction"]):
        return ("Watch the official and parallel naira rates, import prices and any Central "
                "Bank or finance ministry response.")
    if _has(text, [r"plane|aircraft|airline|runway|airport"]):
        return ("Watch the accident investigators’ preliminary findings, airline schedule "
                "changes, compensation and any regulator action.")
    if _has(text, [r"flood|rain|river|dam"]):
        return (f"Watch water levels around {place}, families displaced, road closures and "
                "whether aid reaches cut-off communities.")
    if _has(text, [r"earthquake|tsunami|volcano|wildfire"]):
        return ("Watch confirmed casualties and damage, aftershocks or spread, and whether "
                "transport, power or ports are disrupted.")
    table = {
        "health": "Watch confirmed numbers, spread to new places and official guidance.",
        "politics": "Watch the formal decision, funding, deadlines and public or market reaction.",
        "transport": "Watch route reopening, fares or freight charges and regulator action.",
        "economy": "Watch prices, the naira, jobs and whether businesses pass costs to customers.",
        "energy": "Watch supply, prices and any official Nigerian response.",
        "food": "Watch market prices, harvest reports and import costs.",
        "conflict": "Watch official casualty figures, displacement and whether violence spreads.",
        "disaster": "Watch confirmed damage, displaced families and aid delivery.",
    }
    return table.get(category, "Watch for named officials, verified numbers and a clear effect on Nigerian households or businesses.")


def specific_unknowns(*, headline: str, category: str = "world",
                      publisher_count: int = 1, official: bool = False) -> str:
    text = headline.lower()
    if official:
        return ("The event itself is recorded by an official monitoring feed. Casualties, damage "
                "and local disruption still need local reporting.")
    if _has(text, [r"kill|death|ambush|attack|crash|explosion"]):
        base = "The casualty count, identities and who is responsible still need official or on-the-ground confirmation."
    elif _has(text, [r"lassa|cholera|outbreak|fever|mortality|deaths"]):
        base = "Case and death figures can be revised as laboratories and state teams update their records."
    elif _has(text, [r"power outage|blackout|grid"]):
        base = "The exact cause, affected feeders and restoration time still need the distributor’s update."
    elif _has(text, [r"launch|hub|programme|program|initiative|pledge|promise"]):
        base = "Funding, staffing, start dates and how many people will actually benefit are not yet proven by the announcement."
    elif _has(text, [r"train|training|agents|electoral"]):
        base = "Attendance, curriculum and whether the training changes conduct on election day are not yet known."
    elif publisher_count >= 2:
        base = "The broad facts are reported by more than one outlet; exact figures and responsibility may still be revised."
    else:
        base = "This account comes from one outlet so far; named officials, documents or a second independent report would strengthen it."
    return base


def editorial_scope(*, headline: str, summary: str = "", category: str = "world",
                    country: str = "", location: str = "", publisher: str = "",
                    source: str = "", severity: float = 0, nigeria_impact: float = 0,
                    is_demo: bool = False, mentions: int = 1) -> tuple[str, str, str | None]:
    """Return (scope, reason, why). Scope: main | world | exclude."""
    text = f"{headline} {summary} {location}".lower()
    why = specific_why(headline=headline, summary=summary, category=category,
                       country=country, location=location)
    if is_demo:
        return "main", "labelled demo", why or "Example story used only when live reporting cannot be loaded."
    if is_truncated_headline(headline):
        return "exclude", "truncated headline without a safe repair", None
    if _has(headline, [r"^(security build-up|development|statement|appeal|investigation|protest|threat) reported\b"]):
        return "exclude", "generic coded headline without a readable story", None
    if _has(headline, NOISE_PATTERNS) or _has(text, NOISE_PATTERNS[:6]):
        # A major attack/disaster can still qualify despite a noisy word.
        if not (severity >= 8 and category in {"conflict", "disaster"}):
            return "exclude", "opinion, lifestyle, entertainment or routine item", None
    official = source.upper().startswith(("USGS", "NASA")) or publisher in {"USGS", "NASA EONET", "NASA"}
    magnitude = None
    m = re.search(r"magnitude\s+(\d+(?:\.\d+)?)", headline, re.I)
    if m:
        magnitude = float(m.group(1))
    if official and category == "disaster":
        near_home = country in {"Nigeria", "Cameroon", "Ghana", "Benin", "Togo", "Chad", "Niger"} or \
            _has(f"{headline} {location}", [r"nigeria|africa|cameroon|ghana|benin|togo|chad"])
        if near_home and why:
            return "main", "official hazard near Nigeria", why
        if (magnitude or 0) >= 7 or _has(text, [r"tsunami|volcano.*erupt|major flood"]):
            return "world", "major official hazard abroad", why
        if magnitude is not None and magnitude < 6.0:
            return "exclude", "routine distant earthquake", None
        if (magnitude or 0) >= 6.0 or severity >= 6.5:
            return "world", "notable official hazard abroad", why
        return "exclude", "routine distant hazard", None

    nigeria_subject = country == "Nigeria" or bool(_NIGERIA_PLACE_RE.search(f"{headline} {location}"))
    nigerian_publisher = publisher in NIGERIAN_PUBLISHERS
    transmission = [name for pattern, name in TRANSMISSION_PATTERNS if re.search(pattern, text)]
    west_africa = bool(_WEST_AFRICA_RE.search(f"{headline} {location}"))

    if location.lower().startswith("location unclear") and not transmission:
        return "exclude", "false or unsupported Nigeria geocode", None
    if why and nigeria_subject and category != "world":
        return "main", "direct Nigeria consequence", why
    if why and nigerian_publisher and category in CONSEQUENCE_CATEGORIES and nigeria_impact >= 5.5:
        return "main", "Nigerian reporting with public consequence", why
    if why and west_africa and category in {"conflict", "health", "disaster", "food", "energy", "transport"}:
        return "main", "West Africa consequence for Nigeria", why
    if why and transmission and nigeria_impact >= 5.5:
        return "main", f"global {transmission[0]} transmission to Nigeria", why
    # Worldwide globe coverage: major global developments are tracked in
    # World Watch even when no Nigeria transmission path is established.
    # They do not enter the Nigeria briefing, but the globe is not blind
    # outside Nigeria/Africa.
    major_global = _has(text, [
        r"\b(killed|dead|deaths|attack|airstrike|strikes?|bombing|shelling|invasion|missile|explosion|earthquake|"
        r"flood|wildfire|hurricane|cyclone|volcano|tsunami|outbreak|epidemic|"
        r"election|coup|summit|sanctions?|tariffs?|oil|shipping|market crash|"
        r"interest rates?|inflation|war|ceasefire|hostages?)\b"])
    global_publisher = publisher in {"BBC", "Al Jazeera", "Guardian", "Reuters",
                                     "Associated Press", "France 24", "DW", "UN News", "ReliefWeb",
                                     "ABC Australia", "CBC", "Japan Times"}
    if country and country != "Nigeria" and major_global and (
            severity >= 6.5 or mentions >= 25 or global_publisher):
        return "world", "major world development", why
    if publisher == "Reuters" and country and country != "Nigeria" and \
            category in CONSEQUENCE_CATEGORIES | {"politics"}:
        # Wire-service world headlines belong in World Watch even when the
        # Nigeria transmission path is not yet established.
        return "world", "Reuters world development", why
    if mentions >= 50 and category in CONSEQUENCE_CATEGORIES | {"politics"}:
        return "world", "widely reported world development", why
    if severity >= 8 and category in {"conflict", "disaster", "economy", "energy"}:
        return "world", "major world development", why
    if why and nigeria_impact >= 4.5 and category in CONSEQUENCE_CATEGORIES:
        return "world", "possible Nigeria link, not main-briefing strength", why
    return "exclude", "no concrete Nigeria consequence", None


def calibrate_scores(*, headline: str, summary: str = "", category: str = "world",
                     severity: float = 0, nigeria_impact: float = 0) -> tuple[float, float]:
    """Read-time calibration so old coded rows rank by human consequence.

    Stored GDELT scores underweight a Lassa death toll and overweight routine
    announcements.  Floors/caps here are editorial, transparent and bounded.
    """
    text = f"{headline} {summary}".lower()
    sev, impact = float(severity or 0), float(nigeria_impact or 0)
    deaths = [int(n.replace(",", "")) for n in re.findall(r"\b(\d[\d,]*)\s+(?:deaths|killed|dead)\b", text)]
    if deaths and max(deaths) >= 100:
        sev, impact = max(sev, 8.2), max(impact, 8.8)
    elif deaths and max(deaths) >= 10:
        sev, impact = max(sev, 7.2), max(impact, 8.3)
    if _has(text, [r"lassa|cholera|ebola|outbreak"]) and _has(text, [r"death|fatal|case"]):
        sev, impact = max(sev, 7.6), max(impact, 8.6)
    if _has(text, [r"plane crash|aircraft crash|runway.*crash|crash.*runway"]):
        sev, impact = max(sev, 7.0), max(impact, 7.8)
    if _has(text, [r"power outage|blackout|grid collapse"]):
        sev, impact = max(sev, 5.0), max(impact, 7.4)
    if _has(text, [r"maternal mortality|under-five|child mortality"]):
        sev, impact = max(sev, 4.5), max(impact, 7.2)
    if _has(text, [r"electoral|party agents|inec"]):
        impact = min(max(impact, 6.6), 7.2)
    if _has(text, [r"agro-tech|innovation hub|launch.*hub"]):
        sev, impact = min(sev, 4.2), min(max(impact, 6.4), 7.0)
    if _has(text, [r"trains agents|training.*agents|campaigns in|vows to"]):
        sev = min(sev, 4.0)
    if _has(text, [r"concert.*death|death.*concert|stampede|fatal concert|manhunt.*concert"]):
        sev, impact = max(sev, 6.8), max(impact, 7.6)
    if _has(text, [r"pvc collection|inec extends"]):
        sev, impact = max(sev, 4.8), max(impact, 7.4)
    if _has(text, [r"budget.*into law|signs .*budget|appropriation bill"]):
        sev, impact = min(max(sev, 4.2), 5.2), min(max(impact, 6.8), 7.6)
    return round(min(sev, 10), 1), round(min(impact, 10), 1)


_NATIONAL_TERMS = re.compile(
    r"\b(nigeria|nigerian|federal|national|naira|cbn|inec|nnpc|president|"
    r"budget|inflation|fuel|petrol|electricity|grid|lassa|cholera|election)\b", re.I)
_LOCAL_SECURITY = re.compile(
    r"\b(ambush|kidnap|abduct|gunmen|bandits?|attack|killed|clash|robbery)\b", re.I)


def briefing_order(events: list[dict], *, top_n: int = 12) -> list[dict]:
    """Order the main briefing as a tight, diverse front page.

    Raw rank alone can fill the first screen with repetitive local security
    items and bury national money/health/energy stories.  The first
    ``top_n`` places therefore use a greedy editorial score: consequence and
    corroboration still lead, unseen categories and national stories get a
    lift, and repeated category/local-security items are progressively
    penalised.  Remaining stories keep raw-rank order under More developments.
    """
    remaining = sorted(events, key=lambda e: float(e.get("rank_score") or 0), reverse=True)
    chosen: list[dict] = []
    category_counts: dict[str, int] = {}
    local_security = 0
    while remaining and len(chosen) < top_n:
        def editorial_score(event: dict) -> float:
            headline = str(event.get("headline") or event.get("title") or "")
            category = str(event.get("category") or "world")
            score = float(event.get("rank_score") or 0)
            # National consequence should not be buried by a run of similar
            # local incidents with slightly higher coded severity.
            if _NATIONAL_TERMS.search(headline) or float(event.get("nigeria_impact") or 0) >= 8.3:
                score += 0.55
            if category_counts.get(category, 0) == 0 and chosen:
                score += 0.45
            score -= 0.45 * category_counts.get(category, 0)
            if category == "conflict" and _LOCAL_SECURITY.search(headline):
                score -= 0.45 * local_security
                # Hard diversity guard after four local-security items unless
                # the story is exceptional national consequence.
                if local_security >= 4 and float(event.get("nigeria_impact") or 0) < 8.8:
                    score -= 3.0
            return score

        nxt = max(remaining, key=editorial_score)
        remaining.remove(nxt)
        chosen.append(nxt)
        category = str(nxt.get("category") or "world")
        category_counts[category] = category_counts.get(category, 0) + 1
        if category == "conflict" and _LOCAL_SECURITY.search(
                str(nxt.get("headline") or nxt.get("title") or "")):
            local_security += 1
    return chosen + remaining
