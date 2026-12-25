"""Reads locations: which city, whether it is in India, and whether India is shut out.

Rules only. Wording that matches nothing is "unclear", and unclear openings are kept.
"""

import re

_CITY_NAMES = {
    "bengaluru": ("bangalore",),
    "gurugram": ("gurgaon",),
    "mumbai": ("navi mumbai", "bombay"),
    "chennai": ("madras",),
    "kolkata": ("calcutta",),
    "thiruvananthapuram": ("trivandrum",),
    "kochi": ("cochin", "ernakulam"),
    "mysuru": ("mysore",),
    "delhi": ("new delhi", "delhi ncr", "ncr"),
    "noida": ("greater noida",),
    "vadodara": ("baroda",),
    "visakhapatnam": ("vizag",),
    "tiruchirappalli": ("trichy", "tiruchy"),
    "kozhikode": ("calicut",),
    "mangaluru": ("mangalore",),
    "bhubaneswar": ("bhubaneshwar",),
    "hyderabad": ("secunderabad",),
    "prayagraj": ("allahabad",),
    "puducherry": ("pondicherry",),
    "hubballi": ("hubli",),
    **dict.fromkeys(
        "pune kottayam ahmedabad gandhinagar jaipur indore coimbatore chandigarh kanpur roorkee "
        "faridabad ghaziabad lucknow nagpur nashik surat bhopal vijayawada mohali panchkula "
        "dehradun guwahati patna ranchi raipur jodhpur udaipur kota varanasi madurai thrissur "
        "tirupati warangal amritsar ludhiana jalandhar vellore belagavi manipal goa rajkot "
        "gwalior jabalpur durgapur kharagpur rourkela dharwad jamshedpur silchar palakkad "
        "shimla mandi srinagar".split(),
        (),
    ),
}
_ALIASES = {alias: city for city, names in _CITY_NAMES.items() for alias in (city, *names)}
_STATES = (
    "karnataka|maharashtra|telangana|tamil ?nadu|kerala|andhra pradesh|uttar pradesh|"
    "madhya pradesh|himachal pradesh|arunachal pradesh|haryana|gujarat|rajasthan|west bengal|"
    "odisha|orissa|bihar|punjab|jammu|kashmir|jharkhand|chhattisgarh|uttarakhand|assam|sikkim|meghalaya|manipur|"
    "mizoram|nagaland|tripura"
)


def _any(names) -> str:
    # Longest first, so "navi mumbai" wins over "mumbai".
    return "|".join(sorted(names, key=len, reverse=True))


# Also used inside Postgres, so it keeps to syntax both understand once \b becomes \y.
INDIA_PATTERN = rf"\b(india|bharat|{_any(_ALIASES)}|{_STATES})\b"
_INDIA = re.compile(INDIA_PATTERN, re.I)
_INDIA_CODE = re.compile(r"^\W*(remote\W+)?IN\W*$")
_CITY = re.compile(rf"\b({_any(_ALIASES)})\b", re.I)

# Places that include India.
_OPEN_REGION = re.compile(
    r"\b(asia|apac|apj|japac|worldwide|world[- ]wide|global(ly)?|any ?where|everywhere|"
    r"any (country|location)|international(ly)?)\b",
    re.I,
)
_SHORT = r"u\.?s\.?a?\.?|u\.?k\.?|eu"
_COUNTRIES = (
    r"united states( of america)?|america|americas|north america|south america|"
    r"latin america|latam|namer|amer|united kingdom|great britain|britain|england|"
    r"scotland|wales|northern ireland|ireland|europe|european union|emea|eea|dach|benelux|"
    r"nordics?|middle east|mena|africa|anz|oceania|canada|mexico|brazil|brasil|argentina|chile|"
    r"colombia|peru|uruguay|ecuador|bolivia|paraguay|venezuela|costa rica|panama|guatemala|"
    r"el salvador|honduras|nicaragua|dominican republic|puerto rico|jamaica|cuba|germany|"
    r"deutschland|france|spain|portugal|italy|netherlands|belgium|luxembourg|switzerland|austria|"
    r"poland|czechia|czech republic|slovakia|slovenia|hungary|romania|bulgaria|greece|cyprus|"
    r"malta|croatia|serbia|bosnia|montenegro|albania|north macedonia|kosovo|estonia|latvia|"
    r"lithuania|finland|sweden|norway|denmark|iceland|ukraine|belarus|moldova|russia|georgia|"
    r"armenia|azerbaijan|turkey|t[uü]rkiye|israel|jordan|lebanon|egypt|morocco|tunisia|algeria|"
    r"nigeria|kenya|ghana|ethiopia|uganda|tanzania|rwanda|senegal|south africa|zimbabwe|zambia|"
    r"saudi arabia|ksa|u\.?a\.?e\.?|united arab emirates|qatar|kuwait|bahrain|oman|iraq|iran|"
    r"pakistan|bangladesh|sri lanka|nepal|bhutan|maldives|afghanistan|china|hong kong|macau|"
    r"taiwan|japan|south korea|korea|mongolia|singapore|malaysia|indonesia|thailand|vietnam|"
    r"viet nam|philippines|cambodia|laos|myanmar|kazakhstan|uzbekistan|australia|new zealand|fiji"
)
_REGIONS = (
    r"alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|hawaii|"
    r"idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|"
    r"michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|"
    r"new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|"
    r"rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|"
    r"west virginia|wisconsin|wyoming|ontario|quebec|british columbia|alberta|manitoba|"
    r"nova scotia|saskatchewan|new south wales|queensland"
)
_ABROAD_CITIES = (
    r"san francisco|bay area|silicon valley|palo alto|menlo park|mountain view|sunnyvale|"
    r"santa clara|san jose|san mateo|redwood city|cupertino|los angeles|san diego|irvine|seattle|"
    r"bellevue|redmond|portland|denver|boulder|austin|dallas|plano|houston|chicago|boston|"
    r"cambridge|nyc|brooklyn|philadelphia|pittsburgh|atlanta|miami|tampa|orlando|raleigh|durham|"
    r"charlotte|nashville|detroit|minneapolis|phoenix|salt lake city|las vegas|toronto|vancouver|"
    r"montr[eé]al|ottawa|waterloo|calgary|london|manchester|edinburgh|bristol|oxford|dublin|"
    r"berlin|munich|m[uü]nchen|hamburg|frankfurt|cologne|stuttgart|paris|lyon|madrid|barcelona|"
    r"lisbon|porto|rome|milan|amsterdam|rotterdam|eindhoven|brussels|zurich|z[uü]rich|geneva|"
    r"lausanne|vienna|warsaw|krak[oó]w|wroc[lł]aw|prague|budapest|bucharest|sofia|belgrade|"
    r"athens|stockholm|gothenburg|oslo|copenhagen|aarhus|helsinki|tallinn|riga|vilnius|kyiv|"
    r"istanbul|tel[ -]aviv|haifa|cairo|dubai|abu dhabi|riyadh|doha|nairobi|lagos|cape town|"
    r"johannesburg|tokyo|osaka|seoul|beijing|shanghai|shenzhen|hangzhou|taipei|kuala lumpur|"
    r"penang|jakarta|bangkok|hanoi|ho chi minh city|manila|sydney|melbourne|brisbane|perth|"
    r"auckland|wellington|s[aã]o paulo|rio de janeiro|buenos aires|santiago|bogot[aá]|"
    r"mexico city|guadalajara|dhaka|karachi|lahore|islamabad|colombo|kathmandu"
)
_STATE_CODE = re.compile(
    # IN and TN are left out: they also mean India and Tamil Nadu.
    r",\s*(A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADL]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKNR]|PA|"
    r"QC|RI|S[CD]|TX|UT|V[AT]|W[AIVY]|BC|AB)\b"
)
_ABROAD = re.compile(rf"(?<![\w.])({_SHORT}|{_COUNTRIES}|{_REGIONS}|{_ABROAD_CITIES})(?!\w)", re.I)
_SHUT_OUT = re.compile(
    r"\b(except(ing)?|excluding|excludes|not (available |open )?(in|to|for)|non[- ])\W*"
    r"(residents of |candidates in |people in )?(the )?(republic of )?india\b",
    re.I,
)
# Only in a location. In a sentence, "students outside India" are often welcome as well.
_OUTSIDE = re.compile(r"\boutside (of )?india\b", re.I)

_REMOTE = re.compile(
    r"\bremote(ly)?\b(?! sens)|work from home|\bwfh\b|\bany ?where\b|^\W*(online|virtual|digital|"
    r"everywhere|worldwide)\b",
    re.I,
)
_NOT_REMOTE = re.compile(r"\b(not|no|non)[ -]+remote\b", re.I)

# In a sentence "us" is usually a pronoun, so there the short names must be capitals.
_FOREIGN = rf"(the )?((?-i:U\.?S\.?A?\.?|U\.?K\.?|EU)|{_COUNTRIES}|{_REGIONS})"
# Sentences that tie the work to another country.
_TIED_ABROAD = re.compile(
    rf"(authori[sz]ed|eligible|right|permitted|authori[sz]ation) to work in {_FOREIGN}(?!\w)|"
    rf"\b(must|should|need to|required to) (be )?(currently )?(live|reside|based|located|living|"
    rf"residing|resident)s? (with)?in {_FOREIGN}(?!\w)|"
    rf"\bonly (open|available|hiring|accepting|for|to)\b[^.;]{{0,60}}?\b{_FOREIGN}(?!\w)|"
    rf"\b(open|available|limited|restricted) (only )?to [^.;]{{0,40}}?\b{_FOREIGN}"
    rf"( based)?( citizens| residents| nationals| students| candidates)?[^.;]{{0,10}}? only\b|"
    rf"\b(?<!-){_FOREIGN} (citizens?|residents?|nationals?|persons?)( only\b|\W+required\b)|"
    rf"\b{_FOREIGN}[- ]only\b",
    re.I,
)
_TITLE_TIED_ABROAD = re.compile(
    rf"\bremote\b[\s,:(/|–-]*(in |within |only )?{_FOREIGN}(?!\w)|"
    rf"(?<![\w.]){_FOREIGN}[\s,(/|–-]*remote\b|(?<![\w.]){_FOREIGN}[- ]only\b",
    re.I,
)
# Not a place: says how or where in general, so it cannot tell two openings apart.
_VAGUE = re.compile(
    rf"\b(india|bharat|{_STATES}|remote(ly)?|hybrid|on-?site|in[- ]office|in[- ]person|online|"
    r"virtual|work from home|wfh|anywhere|multiple|various|several|locations?|cit(y|ies)|flexible|"
    r"tbd|tba|office|hq|headquarters|or|and|in|full|part|time|apac|asia|worldwide|global)\b",
    re.I,
)


def in_india(location: str) -> bool:
    if _INDIA_CODE.search(location):
        return True
    return bool(_INDIA.search(location)) and not re.search(r"\bpakistan\b", location, re.I)


def is_remote(text: str) -> bool:
    return bool(_REMOTE.search(text)) and not _NOT_REMOTE.search(text)


def says_not_remote(text: str) -> bool:
    return bool(_NOT_REMOTE.search(text))


def _names_abroad(text: str) -> bool:
    return bool(_ABROAD.search(text) or _STATE_CODE.search(text))


def open_to_india(location: str, *, remote: bool, title: str = "", rules: str = "") -> bool:
    """False when the place or the wording clearly leaves out someone in India."""
    if _SHUT_OUT.search(f"{location}. {title}. {rules}") or _OUTSIDE.search(location):
        return False
    if in_india(location):
        return True
    if remote or is_remote(location) or not location.strip():
        # One choice being plain "Remote" is enough: "Berlin; Remote".
        choices = re.split(r";| or ", location, flags=re.I)
        plain = any(is_remote(c) and not _names_abroad(c) for c in choices)
        if not plain and _names_abroad(location) and not _OPEN_REGION.search(location):
            return False
        if _OPEN_REGION.search(location) or in_india(rules) or in_india(title):
            return True
        return not (_TIED_ABROAD.search(rules) or _TITLE_TIED_ABROAD.search(title))
    return not _names_abroad(location)


def cities(location: str, *, remote: bool = False) -> frozenset[str]:
    """The places an opening names, spelled one way. Empty when it names none."""
    found = set()
    for part in re.split(r"[,;/|()]| - | or | and ", location, flags=re.I):
        known = [_ALIASES[c.lower()] for c in _CITY.findall(part)]
        if known:
            found.update(known)
        elif rest := re.sub(r"[^\w]+", " ", _VAGUE.sub(" ", part)).strip().casefold():
            found.add(rest)
    if remote or is_remote(location):
        found.add("remote")
    return frozenset(found)


def search_terms(text: str) -> list[str]:
    """Other spellings of a city someone types: "bangalore" also finds "Bengaluru"."""
    typed = text.strip().casefold()
    city = _ALIASES.get(typed)
    if city is None:
        return [text.strip()]
    return [alias for alias, name in _ALIASES.items() if name == city]
