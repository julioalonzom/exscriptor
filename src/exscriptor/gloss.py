"""Bracketed Latin glosses in a translation: `English [*Latin*]`.

House style (skills/reference/house-style.md, "Latin glosses"): a gloss stays
where the Latin is a term of art, or tells apart Latin terms one English word
renders (*esse* / *ens*). It never glosses ordinary vocabulary, and never
repeats the English word. The Gemini English of the Prima Pars (2026-12)
glossed "teacher [*doctor*]" and "beginners [*incipientes*]"; ORDINARY is what
that translation glossed needlessly, each word read in context. Add to it when
a new one is found.
"""

import re

ORDINARY = {w.replace("_", " ") for w in ["doctor", "incipientes", "provecti", "tradere", "disputatio", "propositum_nostrae_intentionis", "inconveniens", "inconvenienter", "inconvenientia", "inconvenientis", "conveniens", "conveniat", "convenit", "convenire", "competat", "competit", "competunt", "frustra", "de_novo", "ad_nutum", "ex_aequo", "aliunde", "salvatur", "salvari", "importatur", "importari", "mediante", "mediantibus_angelis", "manuducitur", "manuducatur", "manuducantur", "manuductio", "acceptas", "beati", "beatus", "beata", "facultas", "facultatem", "conditio", "conditionem", "conditione", "institutio", "institutione", "institutioni", "instituta", "institutor", "custodia", "custodit", "custodiret", "praelatio", "praelatus", "praelatorum", "impugnatio", "impugnentur", "impugnatur", "ordinatur", "ordinetur", "ordinantur", "dignitas", "dignior", "dignissimam", "dignissimum", "regimen", "radix", "magis", "sed_contra", "ibid.", "in_corp.", "art._praec.", "homines", "viri", "loco", "minimum", "errare", "operatur", "decorem", "potens", "proficere", "proficient", "rectam", "pronitas", "pronam", "renisus", "sancti", "sanctae", "sanctos", "extremum", "terminationes", "magisterium", "venereis", "venerea", "interesse", "naturas", "conversatio", "repugnat", "summe", "diiudicare", "diiudicamus", "diiudicaret", "quantam", "affectati", "gravis", "graves", "ancillae", "subministrantibus", "aedificativa", "mores", "arguere", "quinque_viis", "homogeneam", "alicubi", "omnino", "sicuti", "sic", "praeterea", "aequaliter", "dupliciter", "multipliciter", "aliter", "large", "specialiter", "specialis", "specialem", "universaliter", "regulariter", "probabiliter", "familiariter", "seorsum", "immobiliter", "idiota", "magister", "auctor", "auctoribus", "difficile", "otiosum", "certus", "auxilium", "auxilio", "iuvari", "impediri", "praetermittere", "meliora", "irrationabilis", "incompetens", "diversimode_opinari", "porretanus", "tullius", "indicia", "grossiores", "grossities", "investigari", "admisceatur", "principalior", "indigentia", "considerans", "fastidium", "non_habet_locum_in_proposito", "diminutionem", "subsint", "extraneum", "inditus", "indita", "inditae", "inditum", "minima", "lapis", "laedit_pedem", "labor", "pugna", "laesio", "carbo", "ligna", "agricultura", "laboriosa", "iucunda", "benignitas", "imperitia", "ditio", "implet", "patrefamilias", "impii", "deducitur", "idoneitas", "praepositas", "congruum", "congruentiam", "deputentur", "deputetur", "deputatur", "deputantur", "perditio", "collegium", "superior", "colligatio", "deserat", "derelinquit", "ignavia", "concordia", "arceantur", "arcentur", "recompensatio", "considerationem", "foedus", "illudebatur", "cassetur", "intemperies", "imbecillitas", "immoderantia", "expressior", "adminiculo", "teneritudini", "occupatio", "potiores", "sortitur", "vicissitudo", "aliquales", "superveniens", "aptus", "proponendo", "interrogando", "deponi", "penes", "distant", "sonat", "subsidet", "conformis", "ingenium", "utilitatem", "afficitur", "exercetur", "contristando", "permanserunt", "relucentem", "documentis", "abscissio", "decisio", "decrementum", "molle", "contranititur", "contranitatur", "contraniteretur", "reniti", "contrapugnat", "conatus"]}

# Never a note: « says^[*Ibid.*] » is a footnote holding an italic word.
GLOSS = re.compile(r"(\S*)\s?(?<!\^)\[\*([^\[\]*]{1,80})\*\]")


def _plain(word: str) -> str:
    return re.sub(r"[^a-z ]", "", word.lower())


def verdict(before: str, latin: str) -> str | None:
    """Why the gloss after the word `before` goes, or None when it stays."""
    key = latin.lower().strip()
    # An italic English word is the term under discussion ("*difficult* [*difficile*] is…").
    if key in ORDINARY and not before.rstrip(".,;:").endswith("*"):
        return "ordinary"
    if _plain(key) and _plain(before) == _plain(key):
        return "echo"
    return None


def needless(text: str) -> list[tuple[str, str]]:
    """(why, gloss) for every gloss the house style removes."""
    return [(why, m.group(0)) for m in GLOSS.finditer(text)
            if (why := verdict(m.group(1), m.group(2)))]


def trim(text: str) -> str:
    """The text without its needless glosses; the English itself is untouched."""
    return GLOSS.sub(lambda m: m.group(1) if verdict(m.group(1), m.group(2)) else m.group(0), text)
