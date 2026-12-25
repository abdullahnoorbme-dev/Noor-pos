"""
Rebuild reference_data/drap_registry.json.gz from the two DRAP-derived JSON files
(medicines.json = Pharmaceutical Product Price Index, registry.json = Registered Drugs Index), e.g. the open data published by
github.com/UnknownEng/sasta-dawa-finder (data/medicines.json and data/registry.json).

    python tools/build_drap_data.py medicines.json registry.json

Expired registrations (reg no. containing "EX") are dropped, the two lists are merged, misspelled generic names are corrected where they
closely match a name in the drug library, and a compact gzip file is written.
"""
import collections, difflib, gzip, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import drug_library  # noqa: E402

med_path, reg_path = (sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else ("medicines.json", "registry.json")
M = json.load(open(med_path, encoding="utf-8"))
R = json.load(open(reg_path, encoding="utf-8"))
CAT_LABEL = {c["id"]: c["en"] for c in M["categories"]}
LIB = sorted(drug_library.GENERICS)
LIBSET = set(LIB)
_cache = {}


def norm_component(c):
    c = re.sub(r"\s+", " ", c.strip())
    low = c.lower()
    if low in _cache:
        return _cache[low]
    out = c.title() if c.isupper() or c.islower() else c
    if low in LIBSET:
        out = low.title()
    elif len(low) >= 7:
        cm = difflib.get_close_matches(low, LIB, n=1, cutoff=0.9)
        if cm and abs(len(cm[0]) - len(low)) <= 3:
            out = cm[0].title()
    _cache[low] = out
    return out


def norm_generic(g):
    parts = [norm_component(p) for p in re.split(r"\s+\+\s+", g or "") if p.strip()]
    return " + ".join(parts)


VET_ACTIVES = {"tylosin", "enrofloxacin", "florfenicol", "oxyclozanide", "levamisole", "oxfendazole", "amprolium", "sulfaquinoxaline", "sulfadimidine",
               "triclabendazole", "tilmicosin", "toltrazuril", "flunixin", "diclazuril", "closantel", "clorsulon", "chlortetracycline", "spectinomycin",
               "lincomycin + spectinomycin", "apramycin", "tiamulin", "valnemulin", "halofuginone", "salinomycin", "monensin", "maduramicin", "narasin",
               "neomycin + oxytetracycline", "sulfachlorpyridazine", "sulfadiazine + trimethoprim", "decoquinate", "robenidine", "nicarbazin", "meloxicam + vitamin",
               "cobalt", "sodium selenite", "selenium", "copper", "manganese", "zinc oxide", "betaine", "choline chloride", "methionine", "lysine"}
VET_NAME = re.compile(r"(?<![a-z])(vet|veterinary|poultry|cattle|animal|broiler|premix|bolus|livestock|layer|buffalo|equine|canine|feline)(?![a-z])", re.I)


def is_vet(name, generic):
    comps = [c.strip().lower() for c in (generic or "").split("+") if c.strip()]
    if comps and all(c in VET_ACTIVES for c in comps):
        return 1
    if any(c in VET_ACTIVES for c in comps if c in {"tylosin", "enrofloxacin", "florfenicol", "oxyclozanide", "levamisole", "oxfendazole", "amprolium",
           "sulfaquinoxaline", "toltrazuril", "flunixin", "diclazuril", "closantel", "clorsulon", "tilmicosin", "tiamulin", "halofuginone"}):
        return 1
    return 1 if VET_NAME.search(name or "") else 0


def lib_category(generic):
    for comp in (generic or "").split(" + "):
        low = comp.lower().strip()
        for grp, lst in drug_library.DRUG_INDEX.items():
            if low in lst:
                return drug_library.GROUP_LABEL.get(grp)
    return None


def with_strength(name, strength):
    st = re.sub(r"\s+", " ", (strength or "").strip())
    if st and st.lower().replace(" ", "") not in name.lower().replace(" ", ""):
        return ("%s %s" % (name, st))[:150]
    return name


def clean_name(n):
    n = re.sub(r"\s+", " ", (n or "").strip()).rstrip(".").strip()
    if n.isupper():
        n = n.title()
    return n


forms, makers, gens, cats = [], [], [], []
def idx(table, value, lookup):
    if value not in lookup:
        lookup[value] = len(table)
        table.append(value)
    return lookup[value]
fl, ml, gl, cl = {}, {}, {}, {}

# category per salt from the priced list (majority) -> used for unpriced registry rows
by_salt = collections.defaultdict(collections.Counter)
for r in M["rows"]:
    by_salt[r[15]][r[11]] += 1
salt_cat = {k: v.most_common(1)[0][0] for k, v in by_salt.items()}

rows, seen = [], set()
for r in M["rows"]:
    reg, product, name, generic, strength, f, pack, units, unitkind, price, mk, cat = r[:12]
    product = clean_name(product)
    if not product or re.fullmatch(r"[0-9.\s]+", product) or re.search(r"EX\b", str(reg), re.I):
        continue
    product = with_strength(product, strength)
    maker = M["manufacturers"][mk]
    key = (product.lower(), maker.lower())
    if key in seen:  # same brand + strength, different pack: keep both, tell them apart by pack
        product = "%s (%s)" % (product, re.sub(r"\s+", " ", str(pack)).strip())
        key = (product.lower(), maker.lower())
        if key in seen:
            continue
    seen.add(key)
    rows.append([product, idx(gens, norm_generic(generic), gl), idx(forms, M["forms"][f], fl), idx(makers, maker, ml), idx(cats, CAT_LABEL.get(cat, "Other"), cl),
                 units, unitkind, round(float(price), 2), pack, str(reg), 1, is_vet(product, gens[gl[norm_generic(generic)]])])
priced = len(rows)
for r in R["rows"]:
    reg, product, name, salt_i, strength, f, comp = r[:7]
    if re.fullmatch(r"\s*[0-9]+\s*-?\s*EX\s*", str(product), re.I) or re.fullmatch(r"\s*[0-9]+\s*-?\s*EX\s*", str(reg), re.I):
        continue  # expired registration (columns are sometimes swapped in the source)
    product = clean_name(product)
    if not product or re.fullmatch(r"[0-9.\s]+", product) or re.search(r"EX\b", str(reg), re.I) or re.search(r"EX\b", product):
        continue
    product = with_strength(product, strength)
    maker = R["companies"][comp]
    key = (product.lower(), maker.lower())
    if key in seen:
        continue
    seen.add(key)
    salt = R["salts"][salt_i]
    cat = CAT_LABEL.get(salt_cat.get(salt[1], "other"), "Other")
    if cat == "Other":
        cat = lib_category(norm_generic(salt[0])) or "Other"
    rows.append([product, idx(gens, norm_generic(salt[0]), gl), idx(forms, R["forms"][f], fl), idx(makers, maker, ml), idx(cats, cat, cl),
                 0, "", 0, "", str(reg), 0, is_vet(product, norm_generic(salt[0]))])
out = dict(meta=dict(source="Drug Regulatory Authority of Pakistan - Pharmaceutical Product Price Index and Registered Drugs Index (provisional lists)",
                     compiled_from="github.com/UnknownEng/sasta-dawa-finder (data/medicines.json, data/registry.json)",
                     price_index_synced=M["meta"]["synced_at"][:10], registry_synced=R["meta"]["synced_at"][:10],
                     note="DRAP calls these lists provisional; they may contain errors or omissions. Prices are DRAP-notified maximum retail prices (PKR) per pack where available.",
                     products=len(rows), priced=priced),
           forms=forms, makers=makers, generics=gens, categories=cats,
           fields=["name", "generic", "form", "maker", "category", "units", "unitkind", "price", "pack", "reg", "priced", "vet"], rows=rows)
dst = os.path.join(os.path.dirname(HERE), "reference_data", "drap_registry.json.gz")
os.makedirs(os.path.dirname(dst), exist_ok=True)
with gzip.open(dst, "wt", encoding="utf-8", compresslevel=9) as fh:
    json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
print("products", len(rows), "priced", priced, "unpriced", len(rows) - priced, "->", dst, round(os.path.getsize(dst) / 1e6, 2), "MB")
print("veterinary/non-human flagged", sum(r[11] for r in rows))
print("generics", len(gens), "makers", len(makers), "forms", len(forms))
