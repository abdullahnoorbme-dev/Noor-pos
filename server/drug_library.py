"""
NOOR POS - built-in drug reference library (offline).

* DRUG_INDEX  : generic ingredients commonly dispensed in Pakistan, grouped by therapeutic category.
* CLASSES     : class name -> member generics (used to express many interactions compactly).
* ALIASES     : brand / alternative names -> generic(s) so staff can search by brand.
* RULES       : interaction rules  (A, B, severity, effect, management)
                A / B are a generic name or "@CLASS". Severity: C=contraindicated, M=major, m=moderate, n=minor.

IMPORTANT
This library was compiled for NOOR POS from widely documented interactions (standard references such as the BNF and
product labelling). It is NOT an official publication, it is NOT exhaustive, and it is not a substitute for a current
reference or pharmacist judgement. "No interaction shown" never means "safe". Pharmacists can add their own rules in
Clinical > Screening Rules (second-person approval) and should verify against a current reference.
"""
import re
import os, json
from functools import lru_cache
from reference_files import open_reference_text

LIBRARY_VERSION = "1.0"
LIBRARY_SOURCE = "NOOR reference library v%s (compiled from standard references; verify)" % LIBRARY_VERSION

SEVERITY_NAME = {"C": "contraindicated", "M": "major", "m": "moderate", "n": "minor", "u": "unknown"}
SEVERITY_RANK = {"C": 0, "M": 1, "m": 2, "n": 3, "u": 4}

# --------------------------------------------------------------------------- drug index (browse / coverage)
DRUG_INDEX = {
    "Analgesic / antipyretic": ["paracetamol", "aspirin", "ibuprofen", "diclofenac", "naproxen", "mefenamic acid", "ketoprofen", "indomethacin",
        "piroxicam", "meloxicam", "celecoxib", "etoricoxib", "ketorolac", "flurbiprofen", "nimesulide", "aceclofenac", "tenoxicam",
        "lornoxicam", "dexibuprofen", "dexketoprofen", "etodolac", "nabumetone", "sulindac", "orphenadrine", "tramadol", "tapentadol",
        "codeine", "dihydrocodeine", "morphine", "oxycodone", "fentanyl", "pethidine", "nalbuphine", "buprenorphine", "methadone"],
    "Antibiotic": ["cefradine", "cefdinir", "roxithromycin", "gemifloxacin", "amoxicillin", "ampicillin", "flucloxacillin", "cloxacillin", "phenoxymethylpenicillin", "benzylpenicillin", "piperacillin",
        "clavulanic acid", "sulbactam", "tazobactam", "cefixime", "cefuroxime", "ceftriaxone", "cefotaxime", "ceftazidime", "cefpodoxime",
        "cefaclor", "cefadroxil", "cephalexin", "cefepime", "cefoperazone", "meropenem", "imipenem", "ertapenem", "azithromycin",
        "clarithromycin", "erythromycin", "ciprofloxacin", "levofloxacin", "ofloxacin", "moxifloxacin", "norfloxacin", "doxycycline",
        "tetracycline", "minocycline", "oxytetracycline", "gentamicin", "amikacin", "tobramycin", "streptomycin", "neomycin",
        "sulfamethoxazole", "trimethoprim", "nitrofurantoin", "clindamycin", "linezolid", "vancomycin", "colistin", "chloramphenicol",
        "fusidic acid", "fosfomycin", "teicoplanin", "tigecycline"],
    "Antiprotozoal / antiparasitic / antifungal": ["metronidazole", "tinidazole", "secnidazole", "ornidazole", "albendazole", "mebendazole",
        "ivermectin", "praziquantel", "pyrantel", "nitazoxanide", "fluconazole", "itraconazole", "ketoconazole", "voriconazole", "posaconazole",
        "miconazole", "clotrimazole", "terbinafine", "griseofulvin", "nystatin", "amphotericin b"],
    "Antimalarial": ["chloroquine", "hydroxychloroquine", "artemether", "lumefantrine", "artesunate", "quinine", "primaquine", "mefloquine", "sulfadoxine"],
    "Antituberculous": ["rifampicin", "rifabutin", "isoniazid", "pyrazinamide", "ethambutol", "streptomycin", "dapsone"],
    "Antiviral": ["acyclovir", "valaciclovir", "oseltamivir", "sofosbuvir", "daclatasvir", "ledipasvir", "velpatasvir", "ribavirin",
        "tenofovir", "entecavir", "lamivudine", "zidovudine", "efavirenz", "ritonavir", "lopinavir", "dolutegravir"],
    "Cardiovascular": ["amlodipine", "nifedipine", "felodipine", "lercanidipine", "verapamil", "diltiazem", "atenolol", "metoprolol", "bisoprolol",
        "propranolol", "carvedilol", "nebivolol", "labetalol", "captopril", "enalapril", "lisinopril", "ramipril", "perindopril", "quinapril",
        "fosinopril", "losartan", "valsartan", "telmisartan", "irbesartan", "candesartan", "olmesartan", "sacubitril", "hydrochlorothiazide",
        "chlorthalidone", "indapamide", "furosemide", "torsemide", "bumetanide", "spironolactone", "eplerenone", "amiloride", "triamterene",
        "clonidine", "methyldopa", "hydralazine", "doxazosin", "prazosin", "terazosin", "digoxin", "amiodarone", "sotalol", "flecainide",
        "glyceryl trinitrate", "isosorbide mononitrate", "isosorbide dinitrate", "nicorandil", "ivabradine", "ranolazine", "trimetazidine"],
    "Lipid-lowering": ["atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin", "pitavastatin", "ezetimibe", "fenofibrate",
        "gemfibrozil", "niacin"],
    "Anticoagulant / antiplatelet": ["warfarin", "acenocoumarol", "rivaroxaban", "apixaban", "dabigatran", "edoxaban", "heparin", "enoxaparin",
        "dalteparin", "clopidogrel", "ticagrelor", "prasugrel", "cilostazol", "dipyridamole", "pentoxifylline", "tranexamic acid"],
    "Diabetes / endocrine": ["metformin", "glibenclamide", "gliclazide", "glimepiride", "glipizide", "repaglinide", "nateglinide", "pioglitazone",
        "sitagliptin", "vildagliptin", "linagliptin", "saxagliptin", "empagliflozin", "dapagliflozin", "canagliflozin", "acarbose",
        "liraglutide", "semaglutide", "dulaglutide", "insulin", "levothyroxine", "carbimazole", "prednisolone", "prednisone", "dexamethasone",
        "hydrocortisone", "methylprednisolone", "betamethasone", "deflazacort", "cabergoline", "bromocriptine", "desmopressin"],
    "Gastro-intestinal": ["dexlansoprazole", "vonoprazan", "omeprazole", "esomeprazole", "pantoprazole", "lansoprazole", "rabeprazole", "famotidine", "ranitidine", "cimetidine",
        "sucralfate", "aluminium hydroxide", "magnesium hydroxide", "magnesium trisilicate", "magaldrate", "simethicone", "domperidone",
        "metoclopramide", "ondansetron", "granisetron", "hyoscine", "dicyclomine", "mebeverine", "loperamide", "lactulose", "bisacodyl",
        "senna", "ispaghula", "mesalazine", "sulfasalazine", "ursodeoxycholic acid", "bismuth", "racecadotril", "oral rehydration salts"],
    "Respiratory / allergy": ["pheniramine", "ketotifen", "salbutamol", "terbutaline", "ipratropium", "tiotropium", "formoterol", "salmeterol", "budesonide", "beclometasone",
        "fluticasone", "theophylline", "aminophylline", "montelukast", "cetirizine", "levocetirizine", "loratadine", "desloratadine",
        "fexofenadine", "chlorpheniramine", "diphenhydramine", "promethazine", "cyproheptadine", "hydroxyzine", "triprolidine", "pseudoephedrine",
        "phenylephrine", "ephedrine", "dextromethorphan", "guaifenesin", "bromhexine", "ambroxol", "acetylcysteine", "carbocisteine"],
    "CNS - neurology / psychiatry": ["levosulpiride", "ziprasidone", "vortioxetine", "mirogabalin", "diazepam", "alprazolam", "lorazepam", "clonazepam", "bromazepam", "midazolam", "nitrazepam", "temazepam",
        "clobazam", "zolpidem", "zopiclone", "phenobarbital", "primidone", "phenytoin", "carbamazepine", "oxcarbazepine", "valproate",
        "lamotrigine", "levetiracetam", "topiramate", "gabapentin", "pregabalin", "fluoxetine", "sertraline", "paroxetine", "citalopram",
        "escitalopram", "fluvoxamine", "venlafaxine", "duloxetine", "desvenlafaxine", "amitriptyline", "nortriptyline", "imipramine",
        "clomipramine", "mirtazapine", "trazodone", "bupropion", "buspirone", "lithium", "haloperidol", "risperidone", "olanzapine",
        "quetiapine", "chlorpromazine", "aripiprazole", "clozapine", "trifluoperazine", "flupentixol", "amisulpride", "sulpiride", "levodopa",
        "carbidopa", "pramipexole", "ropinirole", "trihexyphenidyl", "benztropine", "selegiline", "rasagiline", "moclobemide", "phenelzine",
        "tranylcypromine", "donepezil", "memantine", "sumatriptan", "rizatriptan", "zolmitriptan", "ergotamine", "flunarizine",
        "betahistine", "baclofen", "tizanidine", "cyclobenzaprine", "methocarbamol", "eperisone", "chlorzoxazone", "methylphenidate"],
    "Urology / sexual health / hormones": ["sildenafil", "tadalafil", "vardenafil", "tamsulosin", "alfuzosin", "silodosin", "finasteride", "dutasteride",
        "oxybutynin", "solifenacin", "tolterodine", "ethinylestradiol", "levonorgestrel", "desogestrel", "drospirenone", "norethisterone",
        "medroxyprogesterone", "progesterone", "dydrogesterone", "estradiol", "clomiphene", "letrozole", "tamoxifen", "misoprostol",
        "mifepristone", "oxytocin", "methylergometrine", "isotretinoin", "acitretin"],
    "Musculoskeletal / gout / immunology / oncology": ["allopurinol", "febuxostat", "colchicine", "probenecid", "alendronate", "risedronate",
        "ibandronate", "methotrexate", "leflunomide", "azathioprine", "mercaptopurine", "ciclosporin", "tacrolimus", "mycophenolate",
        "cyclophosphamide", "capecitabine", "imatinib"],
    "Vitamins / minerals / supplements": ["iron", "zinc", "calcium", "magnesium", "potassium chloride", "folic acid", "vitamin b12", "vitamin b6",
        "vitamin c", "vitamin d", "vitamin e", "vitamin k", "vitamin a", "multivitamin", "st john's wort", "alcohol"],
}

# unified item-group labels (same wording as the DRAP categories used by the DRAP registry import)
GROUP_LABEL = {
    "Analgesic / antipyretic": "Pain & Fever", "Antibiotic": "Antibiotics",
    "Antiprotozoal / antiparasitic / antifungal": "Fungal, Viral & Worm Infections", "Antimalarial": "Fungal, Viral & Worm Infections",
    "Antituberculous": "Fungal, Viral & Worm Infections", "Antiviral": "Fungal, Viral & Worm Infections",
    "Cardiovascular": "BP, Heart & Cholesterol", "Lipid-lowering": "BP, Heart & Cholesterol", "Anticoagulant / antiplatelet": "BP, Heart & Cholesterol",
    "Diabetes / endocrine": "Diabetes / Sugar", "Gastro-intestinal": "Stomach & Digestion", "Respiratory / allergy": "Allergy, Cough & Asthma",
    "CNS - neurology / psychiatry": "Brain, Nerves & Mental Health", "Urology / sexual health / hormones": "Hormones, Thyroid & Women's Health",
    "Musculoskeletal / gout / immunology / oncology": "Cancer & Immunity", "Vitamins / minerals / supplements": "Vitamins & Supplements",
}

# --------------------------------------------------------------------------- classes
CLASSES = {
    "NSAID": ["ibuprofen", "diclofenac", "naproxen", "mefenamic acid", "ketoprofen", "indomethacin", "piroxicam", "meloxicam", "celecoxib",
              "etoricoxib", "ketorolac", "flurbiprofen", "nimesulide", "aceclofenac", "tenoxicam", "lornoxicam", "dexibuprofen",
              "dexketoprofen", "etodolac", "nabumetone", "sulindac"],
    "VKA": ["warfarin", "acenocoumarol"],
    "DOAC": ["rivaroxaban", "apixaban", "dabigatran", "edoxaban"],
    "HEPARIN": ["heparin", "enoxaparin", "dalteparin"],
    "ANTICOAGULANT": ["warfarin", "acenocoumarol", "rivaroxaban", "apixaban", "dabigatran", "edoxaban", "heparin", "enoxaparin", "dalteparin"],
    "ANTIPLATELET": ["aspirin", "clopidogrel", "ticagrelor", "prasugrel", "cilostazol", "dipyridamole"],
    "ACEI": ["captopril", "enalapril", "lisinopril", "ramipril", "perindopril", "quinapril", "fosinopril"],
    "ARB": ["losartan", "valsartan", "telmisartan", "irbesartan", "candesartan", "olmesartan"],
    "K_SPARING": ["spironolactone", "eplerenone", "amiloride", "triamterene"],
    "LOOP": ["furosemide", "torsemide", "bumetanide"],
    "THIAZIDE": ["hydrochlorothiazide", "chlorthalidone", "indapamide"],
    "BETA_BLOCKER": ["atenolol", "metoprolol", "bisoprolol", "propranolol", "carvedilol", "nebivolol", "labetalol", "sotalol"],
    "DHP_CCB": ["amlodipine", "nifedipine", "felodipine", "lercanidipine"],
    "NONDHP_CCB": ["verapamil", "diltiazem"],
    "ALPHA_BLOCKER": ["tamsulosin", "doxazosin", "prazosin", "terazosin", "alfuzosin", "silodosin"],
    "ANTIHYPERTENSIVE": ["captopril", "enalapril", "lisinopril", "ramipril", "perindopril", "quinapril", "fosinopril", "losartan", "valsartan",
                         "telmisartan", "irbesartan", "candesartan", "olmesartan", "atenolol", "metoprolol", "bisoprolol", "propranolol",
                         "carvedilol", "nebivolol", "labetalol", "amlodipine", "nifedipine", "felodipine", "lercanidipine", "verapamil",
                         "diltiazem", "hydrochlorothiazide", "chlorthalidone", "indapamide", "furosemide", "torsemide", "spironolactone",
                         "doxazosin", "prazosin", "clonidine", "methyldopa", "hydralazine"],
    "STATIN": ["atorvastatin", "simvastatin", "rosuvastatin", "pravastatin", "lovastatin", "pitavastatin"],
    "NITRATE": ["glyceryl trinitrate", "isosorbide mononitrate", "isosorbide dinitrate", "nicorandil"],
    "PDE5": ["sildenafil", "tadalafil", "vardenafil"],
    "SSRI": ["fluoxetine", "sertraline", "paroxetine", "citalopram", "escitalopram", "fluvoxamine"],
    "SNRI": ["venlafaxine", "duloxetine", "desvenlafaxine"],
    "TCA": ["amitriptyline", "nortriptyline", "imipramine", "clomipramine"],
    "MAOI": ["phenelzine", "tranylcypromine", "moclobemide", "selegiline", "rasagiline"],
    "TRIPTAN": ["sumatriptan", "rizatriptan", "zolmitriptan"],
    "SEROTONERGIC": ["fluoxetine", "sertraline", "paroxetine", "citalopram", "escitalopram", "fluvoxamine", "venlafaxine", "duloxetine",
                     "desvenlafaxine", "clomipramine", "imipramine", "amitriptyline", "tramadol", "tapentadol", "pethidine", "methadone",
                     "fentanyl", "dextromethorphan", "sumatriptan", "rizatriptan", "zolmitriptan", "linezolid", "lithium", "mirtazapine",
                     "trazodone", "buspirone", "vortioxetine", "st john's wort"],
    "BENZO": ["diazepam", "alprazolam", "lorazepam", "clonazepam", "bromazepam", "midazolam", "nitrazepam", "temazepam", "clobazam"],
    "OPIOID": ["morphine", "codeine", "tramadol", "tapentadol", "fentanyl", "oxycodone", "pethidine", "buprenorphine", "nalbuphine",
               "methadone", "dihydrocodeine"],
    "GABAPENTINOID": ["gabapentin", "pregabalin", "mirogabalin"],
    "SED_ANTIHISTAMINE": ["chlorpheniramine", "diphenhydramine", "promethazine", "hydroxyzine", "cyproheptadine", "triprolidine", "pheniramine", "ketotifen"],
    "ANTIPSYCHOTIC": ["haloperidol", "risperidone", "olanzapine", "quetiapine", "chlorpromazine", "aripiprazole", "clozapine", "trifluoperazine",
                      "flupentixol", "amisulpride", "sulpiride", "levosulpiride", "ziprasidone"],
    "CNS_DEPRESSANT": ["diazepam", "alprazolam", "lorazepam", "clonazepam", "bromazepam", "midazolam", "nitrazepam", "temazepam", "clobazam",
                       "zolpidem", "zopiclone", "morphine", "codeine", "tramadol", "tapentadol", "fentanyl", "oxycodone", "pethidine",
                       "buprenorphine", "nalbuphine", "methadone", "dihydrocodeine", "gabapentin", "pregabalin", "chlorpheniramine",
                       "diphenhydramine", "promethazine", "hydroxyzine", "cyproheptadine", "triprolidine", "haloperidol", "risperidone",
                       "olanzapine", "quetiapine", "chlorpromazine", "clozapine", "trifluoperazine", "flupentixol", "amitriptyline",
                       "nortriptyline", "imipramine", "clomipramine", "mirtazapine", "trazodone", "baclofen", "tizanidine", "cyclobenzaprine",
                       "methocarbamol", "orphenadrine", "chlorzoxazone", "eperisone", "phenobarbital", "primidone", "alcohol", "mirogabalin", "pheniramine", "ketotifen",
                       "levosulpiride", "ziprasidone"],
    "ANTICHOLINERGIC": ["amitriptyline", "imipramine", "nortriptyline", "clomipramine", "chlorpheniramine", "diphenhydramine", "promethazine",
                        "hydroxyzine", "cyproheptadine", "pheniramine", "chlorpromazine", "olanzapine", "clozapine", "hyoscine", "dicyclomine", "oxybutynin",
                        "solifenacin", "tolterodine", "trihexyphenidyl", "benztropine", "orphenadrine", "atropine"],
    "QT": ["azithromycin", "clarithromycin", "erythromycin", "levofloxacin", "moxifloxacin", "ofloxacin", "ciprofloxacin", "haloperidol",
           "chlorpromazine", "quetiapine", "citalopram", "escitalopram", "ondansetron", "domperidone", "amiodarone", "sotalol", "flecainide",
           "fluconazole", "voriconazole", "hydroxychloroquine", "chloroquine", "quinine", "lumefantrine", "mefloquine", "methadone",
           "sulpiride", "levosulpiride", "ziprasidone", "amisulpride", "trazodone", "amitriptyline", "clomipramine", "ivabradine"],
    "MACROLIDE": ["azithromycin", "clarithromycin", "erythromycin", "roxithromycin"],
    "MACROLIDE_3A4": ["clarithromycin", "erythromycin"],
    "FLUOROQUINOLONE": ["ciprofloxacin", "levofloxacin", "ofloxacin", "moxifloxacin", "norfloxacin", "gemifloxacin"],
    "AZOLE": ["fluconazole", "itraconazole", "ketoconazole", "voriconazole", "posaconazole", "miconazole"],
    "STRONG_CYP3A4": ["clarithromycin", "itraconazole", "ketoconazole", "voriconazole", "posaconazole", "ritonavir"],
    "TETRACYCLINE": ["doxycycline", "tetracycline", "minocycline", "oxytetracycline"],
    "NITROIMIDAZOLE": ["metronidazole", "tinidazole", "secnidazole", "ornidazole"],
    "AMINOGLYCOSIDE": ["gentamicin", "amikacin", "tobramycin", "streptomycin", "neomycin"],
    "CARBAPENEM": ["meropenem", "imipenem", "ertapenem"],
    "PENICILLIN": ["amoxicillin", "ampicillin", "flucloxacillin", "cloxacillin", "phenoxymethylpenicillin", "benzylpenicillin", "piperacillin"],
    "CEPHALOSPORIN": ["cefixime", "cefuroxime", "ceftriaxone", "cefotaxime", "ceftazidime", "cefpodoxime", "cefaclor", "cefadroxil",
                      "cephalexin", "cefepime", "cefoperazone", "cefradine", "cefdinir"],
    "SULFONYLUREA": ["glibenclamide", "gliclazide", "glimepiride", "glipizide"],
    "HYPOGLYCAEMIC": ["glibenclamide", "gliclazide", "glimepiride", "glipizide", "repaglinide", "nateglinide", "insulin"],
    "ANTIDIABETIC": ["metformin", "glibenclamide", "gliclazide", "glimepiride", "glipizide", "repaglinide", "nateglinide", "pioglitazone",
                     "sitagliptin", "vildagliptin", "linagliptin", "saxagliptin", "empagliflozin", "dapagliflozin", "canagliflozin",
                     "liraglutide", "semaglutide", "dulaglutide", "insulin", "acarbose"],
    "SGLT2": ["empagliflozin", "dapagliflozin", "canagliflozin"],
    "PPI": ["omeprazole", "esomeprazole", "pantoprazole", "lansoprazole", "rabeprazole", "dexlansoprazole"],
    "ACID_SUPPRESSANT": ["omeprazole", "esomeprazole", "pantoprazole", "lansoprazole", "rabeprazole", "dexlansoprazole", "vonoprazan", "famotidine", "ranitidine", "cimetidine"],
    "POLYVALENT_CATION": ["iron", "zinc", "calcium", "magnesium", "aluminium hydroxide", "magnesium hydroxide", "magnesium trisilicate",
                          "magaldrate", "sucralfate"],
    "CORTICOSTEROID": ["prednisolone", "prednisone", "dexamethasone", "hydrocortisone", "methylprednisolone", "betamethasone", "deflazacort"],
    "ENZYME_INDUCER": ["rifampicin", "rifabutin", "carbamazepine", "phenytoin", "phenobarbital", "primidone", "st john's wort"],
    "CONTRACEPTIVE": ["ethinylestradiol", "levonorgestrel", "desogestrel", "drospirenone"],
    "DECONGESTANT": ["pseudoephedrine", "phenylephrine", "ephedrine"],
    "CALCINEURIN": ["ciclosporin", "tacrolimus"],
    "ANTIEPILEPTIC": ["phenytoin", "carbamazepine", "oxcarbazepine", "valproate", "lamotrigine", "levetiracetam", "topiramate", "phenobarbital",
                      "primidone", "clobazam", "gabapentin", "pregabalin"],
    "BISPHOSPHONATE": ["alendronate", "risedronate", "ibandronate"],
    "THIOPURINE": ["azathioprine", "mercaptopurine"],
    "H2": ["famotidine", "ranitidine", "cimetidine"],
    "DOPAMINE_ANTAGONIST": ["metoclopramide", "domperidone"],
    "ANTIEMETIC_QT_EXEMPT": [],
}
CLASSES.pop("ANTIEMETIC_QT_EXEMPT")

# --------------------------------------------------------------------------- aliases (brand / alternative name -> generics)
ALIASES = {
    "acetaminophen": ["paracetamol"], "panadol": ["paracetamol"], "calpol": ["paracetamol"], "tylenol": ["paracetamol"],
    "acetylsalicylic acid": ["aspirin"], "disprin": ["aspirin"], "brufen": ["ibuprofen"], "voltral": ["diclofenac"], "voltaren": ["diclofenac"],
    "cataflam": ["diclofenac"], "ponstan": ["mefenamic acid"], "naprosyn": ["naproxen"], "amoxil": ["amoxicillin"], "amoxycillin": ["amoxicillin"],
    "augmentin": ["amoxicillin", "clavulanic acid"], "co-amoxiclav": ["amoxicillin", "clavulanic acid"], "amoxicillin clavulanate": ["amoxicillin", "clavulanic acid"],
    "zithromax": ["azithromycin"], "azomax": ["azithromycin"], "klaricid": ["clarithromycin"], "tavanic": ["levofloxacin"], "flagyl": ["metronidazole"],
    "septran": ["sulfamethoxazole", "trimethoprim"], "bactrim": ["sulfamethoxazole", "trimethoprim"], "co-trimoxazole": ["sulfamethoxazole", "trimethoprim"],
    "cotrimoxazole": ["sulfamethoxazole", "trimethoprim"], "risek": ["omeprazole"], "losec": ["omeprazole"], "nexum": ["esomeprazole"], "nexium": ["esomeprazole"],
    "motilium": ["domperidone"], "maxolon": ["metoclopramide"], "lipitor": ["atorvastatin"], "norvasc": ["amlodipine"], "concor": ["bisoprolol"],
    "tenormin": ["atenolol"], "glucophage": ["metformin"], "diamicron": ["gliclazide"], "amaryl": ["glimepiride"], "januvia": ["sitagliptin"],
    "plavix": ["clopidogrel"], "xarelto": ["rivaroxaban"], "coumadin": ["warfarin"], "lasix": ["furosemide"], "frusemide": ["furosemide"],
    "aldactone": ["spironolactone"], "valium": ["diazepam"], "xanax": ["alprazolam"], "lexotanil": ["bromazepam"], "rivotril": ["clonazepam"],
    "tramal": ["tramadol"], "euthyrox": ["levothyroxine"], "eltroxin": ["levothyroxine"], "thyroxine": ["levothyroxine"], "ventolin": ["salbutamol"],
    "albuterol": ["salbutamol"], "singulair": ["montelukast"], "zyrtec": ["cetirizine"], "clarityne": ["loratadine"], "telfast": ["fexofenadine"],
    "viagra": ["sildenafil"], "cialis": ["tadalafil"], "sovaldi": ["sofosbuvir"], "glyburide": ["glibenclamide"], "ethinyl estradiol": ["ethinylestradiol"],
    "ethinyl oestradiol": ["ethinylestradiol"], "ciclosporine": ["ciclosporin"], "cyclosporine": ["ciclosporin"], "cyclosporin": ["ciclosporin"],
    "sodium valproate": ["valproate"], "valproic acid": ["valproate"], "epilim": ["valproate"], "tegretol": ["carbamazepine"], "dilantin": ["phenytoin"],
    "glyceryl trinitrate": ["glyceryl trinitrate"], "gtn": ["glyceryl trinitrate"], "nitroglycerin": ["glyceryl trinitrate"], "isordil": ["isosorbide dinitrate"],
    "hypericum": ["st john's wort"], "st. john's wort": ["st john's wort"], "st johns wort": ["st john's wort"], "ferrous sulfate": ["iron"],
    "ferrous sulphate": ["iron"], "ferrous fumarate": ["iron"], "ferrous gluconate": ["iron"], "iron polymaltose": ["iron"], "fefol": ["iron"],
    "zinc sulfate": ["zinc"], "zinc sulphate": ["zinc"], "zinc acetate": ["zinc"], "calcium carbonate": ["calcium"], "calcium citrate": ["calcium"],
    "calcium lactate": ["calcium"], "cac-1000": ["calcium", "vitamin d"], "milk of magnesia": ["magnesium hydroxide"], "magnesium oxide": ["magnesium"],
    "gaviscon": ["aluminium hydroxide"], "aluminum hydroxide": ["aluminium hydroxide"], "mylanta": ["aluminium hydroxide", "magnesium hydroxide"],
    "cholecalciferol": ["vitamin d"], "ergocalciferol": ["vitamin d"], "ascorbic acid": ["vitamin c"], "cyanocobalamin": ["vitamin b12"],
    "pyridoxine": ["vitamin b6"], "phytomenadione": ["vitamin k"], "retinol": ["vitamin a"], "ethanol": ["alcohol"], "alcohol": ["alcohol"],
    "dothiepin": ["dosulepin"], "tolbutamide": ["tolbutamide"], "co-codamol": ["paracetamol", "codeine"], "dextromethorphan": ["dextromethorphan"],
    "cefalexin": ["cephalexin"], "cefalexine": ["cephalexin"], "sulbactum": ["sulbactam"], "asprin": ["aspirin"], "ampiciline": ["ampicillin"],
    "ampicilin": ["ampicillin"], "clavunic acid": ["clavulanic acid"], "clavulanate": ["clavulanic acid"],
    "glucosamine": [], "paracetamol": ["paracetamol"], "sodium bicarbonate": [], "levonorgestrel": ["levonorgestrel"],
}
NO_SCREEN = {"alcohol"}  # entities that exist only in the manual checker (item names such as "alcohol swab" must not trigger alerts)

# --------------------------------------------------------------------------- rules
# (A, B, sev, effect, management)   A/B = generic or @CLASS.   C=contraindicated M=major m=moderate n=minor
R = []


def _r(a, b, sev, effect, mgmt, generic=False):
    R.append((a, b, sev, effect, mgmt, generic))


# ---- anticoagulants / antiplatelets / NSAIDs
_r("@VKA", "@NSAID", "M", "Increased risk of serious GI and other bleeding (NSAID antiplatelet effect and mucosal damage; INR may also rise).", "Avoid. Use paracetamol for pain. If an NSAID is unavoidable use the lowest dose for the shortest time with gastro-protection and closer INR monitoring.")
_r("@VKA", "aspirin", "M", "Increased bleeding risk (additive; aspirin also damages gastric mucosa).", "Combine only when specifically prescribed; consider PPI cover and monitor INR and for bleeding.")
_r("@VKA", "@ANTIPLATELET", "M", "Increased bleeding risk.", "Combine only on specialist advice; monitor for bleeding and INR.")
_r("@VKA", "metronidazole", "M", "INR rises sharply (metronidazole inhibits warfarin metabolism) with risk of bleeding.", "Avoid if possible; otherwise reduce warfarin dose and check INR within 3-5 days.")
_r("@VKA", "tinidazole", "m", "INR may rise with risk of bleeding.", "Monitor INR closely during and after the course.")
_r("@VKA", "@AZOLE", "M", "INR rises (inhibition of warfarin metabolism); miconazole oral gel/vaginal products are also affected. Bleeding risk.", "Avoid or reduce warfarin dose and monitor INR closely.")
_r("@VKA", "sulfamethoxazole", "M", "INR rises markedly with risk of bleeding (co-trimoxazole).", "Avoid if possible; otherwise monitor INR within 3-5 days and reduce dose.")
_r("@VKA", "@FLUOROQUINOLONE", "m", "INR may rise with risk of bleeding.", "Monitor INR closely.")
_r("@VKA", "clarithromycin", "M", "INR rises with risk of bleeding.", "Avoid or monitor INR closely and adjust dose.")
_r("@VKA", "erythromycin", "M", "INR rises with risk of bleeding.", "Avoid or monitor INR closely and adjust dose.")
_r("@VKA", "azithromycin", "m", "INR may rise.", "Monitor INR.")
_r("@VKA", "rifampicin", "M", "Anticoagulant effect falls sharply (enzyme induction) - risk of clots.", "Increase warfarin dose under INR monitoring; re-adjust again when rifampicin is stopped.")
_r("@VKA", "carbamazepine", "M", "Anticoagulant effect reduced (enzyme induction).", "Monitor INR frequently and adjust dose.")
_r("@VKA", "phenobarbital", "M", "Anticoagulant effect reduced (enzyme induction).", "Monitor INR frequently and adjust dose.")
_r("@VKA", "phenytoin", "m", "Unpredictable change in INR and phenytoin levels.", "Monitor INR and phenytoin levels.")
_r("@VKA", "amiodarone", "M", "INR rises (about 30-50% dose reduction often needed), bleeding risk; effect persists for weeks after stopping.", "Reduce warfarin dose and monitor INR weekly at first.")
_r("@VKA", "@SSRI", "m", "Increased bleeding risk (platelet effect); fluvoxamine/fluoxetine may also raise INR.", "Monitor for bleeding and INR.")
_r("@VKA", "allopurinol", "m", "INR may rise.", "Monitor INR when starting or stopping.")
_r("@VKA", "paracetamol", "m", "Regular paracetamol (about 2 g/day or more for several days) can raise INR.", "Occasional use is fine; if regular use is needed monitor INR.")
_r("@VKA", "tramadol", "m", "INR may rise, bleeding reported.", "Monitor INR.")
_r("@VKA", "levothyroxine", "m", "Anticoagulant effect increases as thyroid status normalises.", "Monitor INR when thyroid dose changes.")
_r("@VKA", "tamoxifen", "M", "INR rises, bleeding risk.", "Monitor INR closely; avoid if possible.")
_r("@VKA", "simvastatin", "m", "INR may change.", "Monitor INR when starting or changing the statin.")
_r("@VKA", "rosuvastatin", "m", "INR may rise.", "Monitor INR when starting or changing the statin.")
_r("@VKA", "st john's wort", "M", "Anticoagulant effect reduced (enzyme induction).", "Avoid the combination; if stopped, INR may rise.")
_r("@VKA", "cimetidine", "m", "INR rises (cimetidine inhibits warfarin metabolism).", "Use famotidine or a PPI instead, or monitor INR.")
_r("@VKA", "@CEPHALOSPORIN", "m", "INR may rise (some cephalosporins, especially cefoperazone, reduce vitamin K).", "Monitor INR; consider vitamin K.")
_r("@VKA", "vitamin k", "M", "Vitamin K opposes warfarin.", "Keep intake consistent; give only as directed.")
_r("@VKA", "@CORTICOSTEROID", "m", "INR may change; GI bleeding risk increases.", "Monitor INR.")
_r("@DOAC", "@NSAID", "M", "Increased bleeding risk.", "Avoid; use paracetamol. If unavoidable use gastro-protection and monitor.")
_r("@DOAC", "@ANTIPLATELET", "M", "Increased bleeding risk.", "Combine only on specialist advice.")
_r("@DOAC", "@VKA", "M", "Duplicate anticoagulation - serious bleeding.", "Never use together except during planned transition.")
_r("rivaroxaban", "@STRONG_CYP3A4", "M", "Rivaroxaban levels rise markedly - bleeding.", "Avoid with ketoconazole, itraconazole, voriconazole, posaconazole, ritonavir; caution with clarithromycin.")
_r("apixaban", "@STRONG_CYP3A4", "M", "Apixaban levels rise markedly - bleeding.", "Avoid with ketoconazole, itraconazole, voriconazole, posaconazole, ritonavir; caution with clarithromycin.")
_r("dabigatran", "@STRONG_CYP3A4", "M", "Dabigatran levels rise (P-gp inhibition) - bleeding.", "Avoid with ketoconazole, itraconazole; caution with clarithromycin.")
_r("dabigatran", "verapamil", "m", "Dabigatran levels rise.", "Reduce dabigatran dose per label; separate dosing.")
_r("dabigatran", "amiodarone", "m", "Dabigatran levels rise.", "Monitor for bleeding; follow label dose guidance.")
_r("@DOAC", "rifampicin", "M", "Anticoagulant levels fall (enzyme/P-gp induction) - risk of clots.", "Avoid the combination.")
_r("@DOAC", "carbamazepine", "M", "Anticoagulant levels fall - risk of clots.", "Avoid the combination.")
_r("@DOAC", "phenytoin", "M", "Anticoagulant levels fall - risk of clots.", "Avoid the combination.")
_r("@DOAC", "st john's wort", "M", "Anticoagulant levels fall.", "Avoid the combination.")
_r("@HEPARIN", "@NSAID", "M", "Increased bleeding risk.", "Avoid or use with great caution.")
_r("@HEPARIN", "@ANTIPLATELET", "m", "Increased bleeding risk.", "Combine only when intended; monitor.")
_r("clopidogrel", "omeprazole", "M", "Reduced activation of clopidogrel (CYP2C19) - less antiplatelet protection.", "Avoid; use pantoprazole if a PPI is needed.")
_r("clopidogrel", "esomeprazole", "M", "Reduced activation of clopidogrel (CYP2C19) - less antiplatelet protection.", "Avoid; use pantoprazole if a PPI is needed.")
_r("clopidogrel", "@NSAID", "m", "Increased GI bleeding risk.", "Avoid regular NSAIDs; use paracetamol.")
_r("aspirin", "@NSAID", "m", "Increased GI bleeding/ulcer risk; ibuprofen and naproxen can block the antiplatelet effect of low-dose aspirin.", "Avoid regular NSAIDs with low-dose aspirin; take aspirin at least 30 min before (or 8 h after) ibuprofen if both are unavoidable.")
_r("aspirin", "methotrexate", "M", "Methotrexate clearance falls - bone marrow and other toxicity.", "Avoid, particularly with higher aspirin doses.")
_r("aspirin", "probenecid", "m", "Aspirin blocks the uricosuric effect.", "Avoid analgesic doses of aspirin.")
_r("aspirin", "@CORTICOSTEROID", "m", "Increased GI ulcer/bleeding risk; steroids may lower salicylate levels.", "Gastro-protection; monitor.")
_r("aspirin", "@SSRI", "m", "Increased bleeding risk.", "Monitor; consider gastro-protection.")
_r("aspirin", "@SNRI", "m", "Increased bleeding risk.", "Monitor; consider gastro-protection.")
_r("aspirin", "valproate", "m", "Free valproate levels rise.", "Monitor; avoid regular aspirin.")
_r("ketorolac", "@ANTICOAGULANT", "C", "Ketorolac is contraindicated with anticoagulants (serious bleeding).", "Do not combine.")
_r("ketorolac", "aspirin", "C", "Ketorolac is contraindicated with aspirin/other NSAIDs (bleeding, renal injury).", "Do not combine.")
_r("ketorolac", "probenecid", "C", "Ketorolac levels rise - toxicity.", "Do not combine.")
_r("@NSAID", "@NSAID", "M", "Two systemic NSAIDs together add GI bleeding, kidney and cardiovascular risk with no added benefit (therapeutic duplication).", "Use only one NSAID at a time.", True)
_r("@NSAID", "@ACEI", "M", "Kidney injury risk (especially with a diuretic - 'triple whammy'), hyperkalaemia and weaker blood-pressure control.", "Avoid where possible; keep hydrated; monitor creatinine and potassium.")
_r("@NSAID", "@ARB", "M", "Kidney injury risk (especially with a diuretic - 'triple whammy'), hyperkalaemia and weaker blood-pressure control.", "Avoid where possible; keep hydrated; monitor creatinine and potassium.")
_r("@NSAID", "@LOOP", "m", "Weaker diuretic effect, fluid retention and kidney injury risk.", "Monitor blood pressure, fluid status and kidney function.")
_r("@NSAID", "@THIAZIDE", "m", "Weaker diuretic/antihypertensive effect; kidney injury risk.", "Monitor blood pressure and kidney function.")
_r("@NSAID", "@K_SPARING", "m", "Hyperkalaemia, kidney injury and reduced diuretic effect.", "Monitor potassium and creatinine.")
_r("@NSAID", "@BETA_BLOCKER", "m", "NSAIDs reduce the blood-pressure-lowering effect.", "Monitor blood pressure.")
_r("@NSAID", "@DHP_CCB", "n", "NSAIDs may reduce the antihypertensive effect.", "Monitor blood pressure.")
_r("@NSAID", "methotrexate", "M", "Methotrexate clearance falls - bone marrow suppression, mucositis, kidney injury (serious with high-dose methotrexate).", "Avoid with high-dose methotrexate; with low-dose only under specialist monitoring.")
_r("@NSAID", "lithium", "M", "Lithium levels rise - toxicity (tremor, confusion, vomiting).", "Avoid; if essential monitor lithium levels closely.")
_r("@NSAID", "@CORTICOSTEROID", "m", "Increased risk of GI ulcer and bleeding.", "Gastro-protection (PPI); use the shortest course.")
_r("@NSAID", "@CALCINEURIN", "M", "Increased kidney toxicity.", "Avoid or monitor kidney function closely.")
_r("@NSAID", "digoxin", "m", "NSAID-related kidney impairment can raise digoxin levels.", "Monitor digoxin level and renal function.")
_r("@NSAID", "@FLUOROQUINOLONE", "m", "Increased risk of seizures/CNS stimulation.", "Avoid in patients with epilepsy or seizure risk.")
_r("@NSAID", "@AMINOGLYCOSIDE", "m", "Additive kidney toxicity; NSAIDs may raise aminoglycoside levels.", "Monitor kidney function and levels.")
_r("@NSAID", "@SSRI", "m", "Increased GI bleeding risk.", "Consider gastro-protection; avoid regular use.")
_r("@NSAID", "@SNRI", "m", "Increased GI bleeding risk.", "Consider gastro-protection; avoid regular use.")
_r("@NSAID", "tenofovir", "m", "Additive kidney toxicity.", "Avoid regular NSAIDs; monitor kidney function.")
_r("@NSAID", "@BISPHOSPHONATE", "m", "Additive upper-GI irritation.", "Counsel on upright posture and water; avoid if upper-GI disease.")
_r("@NSAID", "pentoxifylline", "m", "Increased bleeding risk.", "Monitor.")
_r("@NSAID", "alcohol", "m", "Increased risk of stomach bleeding.", "Advise to avoid or limit alcohol.")
_r("@NSAID", "probenecid", "m", "NSAID levels rise; indometacin/naproxen/ketoprofen effect prolonged.", "Monitor for NSAID adverse effects.")

# ---- RAAS / diuretics / cardiac
_r("@ACEI", "@ARB", "M", "Dual blockade of the renin-angiotensin system - hyperkalaemia, low blood pressure and kidney injury.", "Avoid combining an ACE inhibitor with an ARB.")
_r("@ACEI", "@K_SPARING", "M", "Hyperkalaemia (potentially fatal).", "Monitor potassium and creatinine closely.")
_r("@ARB", "@K_SPARING", "M", "Hyperkalaemia (potentially fatal).", "Monitor potassium and creatinine closely.")
_r("@ACEI", "potassium chloride", "M", "Hyperkalaemia.", "Monitor potassium; avoid unless prescribed.")
_r("@ARB", "potassium chloride", "M", "Hyperkalaemia.", "Monitor potassium; avoid unless prescribed.")
_r("@K_SPARING", "potassium chloride", "M", "Hyperkalaemia.", "Avoid unless specifically prescribed with monitoring.")
_r("@ACEI", "trimethoprim", "M", "Hyperkalaemia, especially in the elderly or kidney impairment.", "Monitor potassium or choose another antibiotic.")
_r("@ARB", "trimethoprim", "M", "Hyperkalaemia, especially in the elderly or kidney impairment.", "Monitor potassium or choose another antibiotic.")
_r("@ACEI", "lithium", "M", "Lithium levels rise - toxicity.", "Monitor lithium levels closely.")
_r("@ARB", "lithium", "M", "Lithium levels rise - toxicity.", "Monitor lithium levels closely.")
_r("@ACEI", "@LOOP", "m", "First-dose hypotension; kidney injury if volume-depleted.", "Start ACE inhibitor at a low dose; monitor BP and kidney function.")
_r("@ACEI", "@THIAZIDE", "m", "First-dose hypotension; kidney injury if volume-depleted.", "Start at a low dose; monitor BP and kidney function.")
_r("@ARB", "@LOOP", "m", "Hypotension; kidney injury if volume-depleted.", "Monitor BP and kidney function.")
_r("@ARB", "@THIAZIDE", "n", "Additive blood-pressure lowering (often intended).", "Monitor BP and electrolytes.")
_r("@ACEI", "@HYPOGLYCAEMIC", "m", "May enhance blood-glucose lowering - hypoglycaemia.", "Monitor glucose.")
_r("@ACEI", "sacubitril", "C", "Sacubitril/valsartan with an ACE inhibitor - angioedema.", "Do not combine; allow 36 hours between stopping ACE inhibitor and starting sacubitril/valsartan.")
_r("sacubitril", "@K_SPARING", "m", "Hyperkalaemia.", "Monitor potassium.")
_r("@LOOP", "@AMINOGLYCOSIDE", "M", "Additive hearing damage (ototoxicity) and kidney toxicity.", "Avoid or monitor hearing, kidney function and drug levels.")
_r("@LOOP", "digoxin", "m", "Low potassium/magnesium increases digoxin toxicity.", "Monitor electrolytes and digoxin level.")
_r("@THIAZIDE", "digoxin", "m", "Low potassium/magnesium increases digoxin toxicity.", "Monitor electrolytes and digoxin level.")
_r("@THIAZIDE", "lithium", "M", "Lithium levels rise - toxicity.", "Avoid; monitor lithium levels closely if essential.")
_r("@LOOP", "lithium", "m", "Lithium levels may rise.", "Monitor lithium levels.")
_r("@THIAZIDE", "calcium", "m", "Hypercalcaemia risk.", "Monitor serum calcium.")
_r("@THIAZIDE", "vitamin d", "m", "Hypercalcaemia risk.", "Monitor serum calcium.")
_r("@THIAZIDE", "@ANTIDIABETIC", "m", "Thiazides can raise blood glucose and reduce antidiabetic effect.", "Monitor glucose.")
_r("@LOOP", "@CORTICOSTEROID", "m", "Additive potassium loss.", "Monitor potassium.")
_r("@THIAZIDE", "@CORTICOSTEROID", "m", "Additive potassium loss.", "Monitor potassium.")
_r("@LOOP", "vancomycin", "m", "Additive ototoxicity/nephrotoxicity.", "Monitor hearing and renal function.")
_r("@LOOP", "@SGLT2", "m", "Volume depletion and low blood pressure.", "Consider reducing the diuretic dose; monitor.")
_r("@K_SPARING", "digoxin", "m", "Digoxin levels and effect may change.", "Monitor digoxin level.")
_r("digoxin", "amiodarone", "M", "Digoxin levels roughly double - toxicity (nausea, arrhythmia, visual disturbance).", "Halve the digoxin dose and monitor level and ECG.")
_r("digoxin", "verapamil", "M", "Digoxin levels rise; bradycardia and AV block.", "Reduce digoxin dose; monitor ECG and digoxin level.")
_r("digoxin", "diltiazem", "m", "Digoxin levels may rise; bradycardia/AV block.", "Monitor pulse, ECG and digoxin level.")
_r("digoxin", "clarithromycin", "M", "Digoxin levels rise - toxicity.", "Monitor digoxin level or avoid.")
_r("digoxin", "erythromycin", "M", "Digoxin levels rise - toxicity.", "Monitor digoxin level or avoid.")
_r("digoxin", "azithromycin", "m", "Digoxin levels may rise.", "Monitor digoxin level.")
_r("digoxin", "@BETA_BLOCKER", "m", "Additive bradycardia / AV block.", "Monitor pulse and ECG.")
_r("digoxin", "rifampicin", "m", "Digoxin levels fall.", "Monitor digoxin level.")
_r("digoxin", "calcium", "m", "Hypercalcaemia increases the risk of digoxin toxicity.", "Avoid high-dose calcium; monitor.")
_r("digoxin", "@POLYVALENT_CATION", "n", "Antacids/binders may reduce digoxin absorption.", "Separate doses by at least 2 hours.")
_r("digoxin", "quinine", "m", "Digoxin levels rise.", "Monitor digoxin level.")
_r("digoxin", "st john's wort", "M", "Digoxin levels fall.", "Avoid the combination.")
_r("@BETA_BLOCKER", "verapamil", "M", "Severe bradycardia, AV block and heart failure.", "Avoid; never give intravenous verapamil to a patient on a beta-blocker.")
_r("@BETA_BLOCKER", "diltiazem", "M", "Bradycardia, AV block and low blood pressure.", "Avoid or monitor pulse, BP and ECG.")
_r("@BETA_BLOCKER", "amiodarone", "M", "Bradycardia, AV block and arrhythmias.", "Monitor ECG and pulse; specialist advice.")
_r("amiodarone", "@NONDHP_CCB", "M", "Bradycardia, AV block.", "Avoid or monitor ECG.")
_r("@BETA_BLOCKER", "clonidine", "m", "Rebound hypertension if clonidine is stopped while on a beta-blocker; bradycardia.", "Withdraw the beta-blocker several days before stopping clonidine.")
_r("propranolol", "salbutamol", "m", "Non-selective beta-blocker antagonises salbutamol and can cause bronchospasm.", "Avoid non-selective beta-blockers in asthma/COPD.")
_r("propranolol", "theophylline", "m", "Antagonism of bronchodilation; theophylline clearance falls.", "Avoid; monitor theophylline level.")
_r("@BETA_BLOCKER", "@HYPOGLYCAEMIC", "m", "May mask warning signs of hypoglycaemia (tremor, palpitations) and prolong it.", "Prefer cardioselective agents; counsel to recognise sweating; monitor glucose.")
_r("@BETA_BLOCKER", "@DECONGESTANT", "m", "Decongestants raise blood pressure and oppose beta-blockers.", "Avoid; use non-systemic nasal measures.")
_r("@BETA_BLOCKER", "epinephrine", "m", "Severe hypertension and bradycardia; reduced response in anaphylaxis.", "Use with caution.")
_r("@BETA_BLOCKER", "fluoxetine", "m", "CYP2D6 inhibition raises metoprolol/propranolol/carvedilol levels - bradycardia.", "Monitor pulse; lower beta-blocker dose if needed.")
_r("@BETA_BLOCKER", "paroxetine", "m", "CYP2D6 inhibition raises metoprolol/propranolol/carvedilol levels - bradycardia.", "Monitor pulse; lower beta-blocker dose if needed.")
_r("@BETA_BLOCKER", "rifampicin", "m", "Beta-blocker levels fall (metoprolol, propranolol, bisoprolol).", "Monitor heart rate and BP.")
_r("@ANTIHYPERTENSIVE", "@DECONGESTANT", "m", "Decongestants can raise blood pressure and oppose antihypertensives.", "Avoid; advise non-drug nasal measures.", True)
_r("amiodarone", "simvastatin", "M", "Higher simvastatin levels - myopathy/rhabdomyolysis.", "Do not exceed simvastatin 20 mg daily; consider another statin.")
_r("amiodarone", "@QT", "M", "Additive QT prolongation - torsades de pointes.", "Avoid; ECG monitoring and electrolyte correction if essential.")
_r("amiodarone", "sofosbuvir", "M", "Severe, sometimes fatal, symptomatic bradycardia reported with sofosbuvir-containing hepatitis C regimens.", "Avoid; if essential, inpatient cardiac monitoring for the first 48 h.")
_r("amiodarone", "levothyroxine", "n", "Amiodarone alters thyroid status.", "Monitor thyroid function.")
_r("@NITRATE", "@PDE5", "C", "Profound, potentially fatal fall in blood pressure.", "Never combine. Keep a nitrate-free interval (24 h after sildenafil/vardenafil, 48 h after tadalafil).")
_r("@PDE5", "@ALPHA_BLOCKER", "m", "Symptomatic low blood pressure/fainting.", "Start PDE5 inhibitor at the lowest dose once the alpha-blocker dose is stable.")
_r("@PDE5", "@STRONG_CYP3A4", "m", "PDE5 inhibitor levels rise - hypotension, priapism.", "Use lower PDE5 inhibitor doses; sildenafil max 25 mg with strong inhibitors.")
_r("@PDE5", "@ANTIHYPERTENSIVE", "n", "Additive blood-pressure lowering.", "Counsel on dizziness.", True)
_r("ivabradine", "@NONDHP_CCB", "C", "Verapamil/diltiazem raise ivabradine levels - excessive bradycardia.", "Do not combine.")
_r("ivabradine", "@STRONG_CYP3A4", "C", "Ivabradine levels rise - excessive bradycardia.", "Do not combine.")
_r("ivabradine", "erythromycin", "M", "Ivabradine levels rise - bradycardia; QT prolongation.", "Avoid.")
_r("@NONDHP_CCB", "simvastatin", "M", "Simvastatin levels rise - myopathy/rhabdomyolysis.", "Limit simvastatin to 10 mg daily (label); consider another statin.")
_r("@NONDHP_CCB", "atorvastatin", "m", "Atorvastatin levels rise - muscle toxicity.", "Use lowest effective dose; report muscle pain.")
_r("amlodipine", "simvastatin", "m", "Simvastatin levels rise.", "Limit simvastatin to 20 mg daily (label).")
_r("@NONDHP_CCB", "carbamazepine", "M", "Carbamazepine levels rise - toxicity (dizziness, ataxia, double vision).", "Avoid or monitor carbamazepine levels.")
_r("@NONDHP_CCB", "@MACROLIDE_3A4", "m", "Calcium-channel-blocker levels rise (clarithromycin/erythromycin) - hypotension, bradycardia.", "Monitor BP and pulse; azithromycin has less effect.")
_r("@NONDHP_CCB", "colchicine", "M", "Colchicine levels rise - toxicity.", "Reduce colchicine dose or avoid.")
_r("@NONDHP_CCB", "@CALCINEURIN", "m", "Ciclosporin/tacrolimus levels rise.", "Monitor levels.")
_r("@NONDHP_CCB", "rifampicin", "M", "Calcium-channel-blocker levels fall markedly.", "Monitor BP/heart rate; dose adjustment may be needed.")
_r("@DHP_CCB", "rifampicin", "m", "Calcium-channel-blocker levels fall.", "Monitor BP.")
_r("@DHP_CCB", "clarithromycin", "m", "Calcium-channel-blocker levels rise - hypotension, oedema.", "Monitor BP.")
_r("nifedipine", "cimetidine", "m", "Nifedipine levels rise.", "Monitor BP; consider famotidine.")
_r("@DHP_CCB", "@STRONG_CYP3A4", "m", "Calcium-channel-blocker levels rise (itraconazole, ketoconazole) - hypotension, oedema.", "Monitor; avoid felodipine/lercanidipine with strong inhibitors.")
_r("clonidine", "@TCA", "m", "Antihypertensive effect of clonidine reduced.", "Monitor BP; avoid.")
_r("@MAOI", "@DECONGESTANT", "C", "Hypertensive crisis.", "Do not combine (also within 2 weeks of stopping an irreversible MAOI).")
_r("linezolid", "@DECONGESTANT", "M", "Risk of hypertensive reaction.", "Avoid; monitor BP closely if unavoidable.")
_r("@DECONGESTANT", "@DECONGESTANT", "m", "Duplicate sympathomimetics - palpitations, high blood pressure, insomnia.", "Use only one decongestant-containing product.", True)
_r("pseudoephedrine", "@TCA", "m", "Hypertension and arrhythmia risk with sympathomimetics.", "Avoid or monitor.")

# ---- statins / lipid
_r("simvastatin", "@MACROLIDE_3A4", "C", "Clarithromycin/erythromycin raise simvastatin levels - myopathy and rhabdomyolysis.", "Contraindicated with clarithromycin and erythromycin; withhold simvastatin during the course.")
_r("simvastatin", "@STRONG_CYP3A4", "C", "Simvastatin levels rise - myopathy and rhabdomyolysis.", "Contraindicated; suspend the statin during therapy.")
_r("lovastatin", "@STRONG_CYP3A4", "C", "Lovastatin levels rise - myopathy and rhabdomyolysis.", "Contraindicated; suspend the statin during therapy.")
_r("lovastatin", "@MACROLIDE_3A4", "C", "Lovastatin levels rise - rhabdomyolysis.", "Withhold the statin during the macrolide course.")
_r("atorvastatin", "clarithromycin", "M", "Atorvastatin levels rise - myopathy and rhabdomyolysis.", "Limit atorvastatin dose (max 20 mg daily) or withhold during the course.")
_r("atorvastatin", "erythromycin", "m", "Atorvastatin levels rise - muscle toxicity.", "Consider withholding the statin during the course.")
_r("atorvastatin", "itraconazole", "M", "Atorvastatin levels rise - myopathy.", "Limit atorvastatin (max 20 mg) or withhold during the course.")
_r("atorvastatin", "ketoconazole", "M", "Atorvastatin levels rise - myopathy.", "Limit atorvastatin or withhold during the course.")
_r("@STATIN", "gemfibrozil", "M", "Marked increase in myopathy/rhabdomyolysis risk.", "Avoid gemfibrozil with any statin (especially simvastatin, rosuvastatin); fenofibrate carries lower risk.")
_r("@STATIN", "fenofibrate", "m", "Increased risk of muscle toxicity.", "Use lowest doses; counsel to report muscle pain.")
_r("@STATIN", "@CALCINEURIN", "M", "Statin levels (and myopathy risk) rise, especially with ciclosporin.", "Avoid simvastatin/rosuvastatin with ciclosporin; use low-dose alternatives under supervision.")
_r("@STATIN", "fusidic acid", "C", "Rhabdomyolysis reported with systemic fusidic acid.", "Withhold the statin for the whole fusidic acid course (and 7 days after).")
_r("@STATIN", "colchicine", "m", "Increased risk of myopathy.", "Monitor for muscle pain/weakness.")
_r("@STATIN", "niacin", "m", "Increased risk of myopathy.", "Monitor.")
_r("@STATIN", "rifampicin", "m", "Statin levels fall.", "Monitor lipid response.")
_r("simvastatin", "fluconazole", "m", "Simvastatin levels rise - muscle toxicity.", "Consider withholding the statin during the course.")
_r("atorvastatin", "fluconazole", "m", "Atorvastatin levels may rise.", "Counsel to report muscle pain.")

# ---- antidiabetics
_r("@SULFONYLUREA", "@AZOLE", "M", "Severe, prolonged hypoglycaemia (inhibition of sulfonylurea metabolism).", "Avoid or reduce sulfonylurea dose and monitor glucose closely.")
_r("@SULFONYLUREA", "sulfamethoxazole", "M", "Hypoglycaemia.", "Monitor glucose; consider alternative antibiotic.")
_r("@HYPOGLYCAEMIC", "@FLUOROQUINOLONE", "m", "Both low and high blood glucose (dysglycaemia) reported.", "Monitor glucose; counsel on hypoglycaemia symptoms.")
_r("@SULFONYLUREA", "clarithromycin", "m", "Hypoglycaemia.", "Monitor glucose.")
_r("@ANTIDIABETIC", "@CORTICOSTEROID", "m", "Steroids raise blood glucose - loss of control.", "Monitor glucose and adjust antidiabetic treatment.")
_r("@SULFONYLUREA", "rifampicin", "m", "Sulfonylurea levels fall - reduced glucose control.", "Monitor glucose.")
_r("@HYPOGLYCAEMIC", "alcohol", "m", "Hypoglycaemia; flushing reactions (chlorpropamide).", "Advise to avoid alcohol.")
_r("@HYPOGLYCAEMIC", "chloroquine", "m", "May enhance hypoglycaemia.", "Monitor glucose.")
_r("@HYPOGLYCAEMIC", "hydroxychloroquine", "m", "May enhance hypoglycaemia.", "Monitor glucose.")
_r("insulin", "pioglitazone", "m", "Fluid retention and heart failure risk; hypoglycaemia.", "Monitor for oedema/weight gain; adjust insulin.")
_r("metformin", "cimetidine", "m", "Metformin levels rise - lactic acidosis risk.", "Monitor; consider famotidine.")
_r("metformin", "alcohol", "m", "Increased risk of lactic acidosis.", "Advise to avoid excess alcohol.")
_r("@SGLT2", "@HYPOGLYCAEMIC", "m", "Increased hypoglycaemia with insulin/sulfonylureas.", "Consider lowering insulin/sulfonylurea dose.")
_r("pioglitazone", "gemfibrozil", "m", "Pioglitazone levels rise.", "Adjust dose per label.")
_r("@ANTIDIABETIC", "levothyroxine", "n", "Thyroid dose changes can alter glycaemic control.", "Monitor glucose when thyroid dose changes.")

# ---- CNS / psychiatry
_r("@MAOI", "@SSRI", "C", "Serotonin syndrome (agitation, tremor, fever, sweating, diarrhoea, seizures) - can be fatal.", "Contraindicated. Allow washout: 2 weeks after stopping an irreversible MAOI; 5 weeks after fluoxetine before starting an MAOI.")
_r("@MAOI", "@SNRI", "C", "Serotonin syndrome - can be fatal.", "Contraindicated; observe the washout period.")
_r("@MAOI", "@TCA", "C", "Serotonin syndrome / hypertensive crisis.", "Contraindicated; observe the washout period.")
_r("@MAOI", "tramadol", "C", "Serotonin syndrome, seizures.", "Contraindicated.")
_r("@MAOI", "pethidine", "C", "Severe reaction (excitation, hyperpyrexia, hypotension/hypertension) - can be fatal.", "Contraindicated.")
_r("@MAOI", "methadone", "C", "Serotonin syndrome / severe reaction.", "Contraindicated.")
_r("@MAOI", "fentanyl", "M", "Serotonin syndrome / severe reaction.", "Avoid.")
_r("@MAOI", "dextromethorphan", "C", "Serotonin syndrome, hyperpyrexia.", "Contraindicated (common ingredient in cough syrups).")
_r("@MAOI", "@TRIPTAN", "C", "Serotonin syndrome / increased triptan levels.", "Contraindicated with moclobemide and non-selective MAOIs.")
_r("@MAOI", "mirtazapine", "C", "Serotonin syndrome.", "Contraindicated; observe washout.")
_r("@MAOI", "trazodone", "C", "Serotonin syndrome.", "Contraindicated; observe washout.")
_r("@MAOI", "buspirone", "C", "Hypertensive reaction/serotonin syndrome.", "Contraindicated.")
_r("@MAOI", "st john's wort", "C", "Serotonin syndrome.", "Contraindicated.")
_r("@MAOI", "vortioxetine", "C", "Serotonin syndrome.", "Contraindicated; observe washout.")
_r("@MAOI", "levodopa", "M", "Hypertensive reaction (non-selective MAOIs).", "Avoid with non-selective MAOIs; selective MAO-B inhibitors are used under specialist advice.")
_r("linezolid", "@SSRI", "M", "Serotonin syndrome (linezolid is a reversible MAO inhibitor).", "Avoid unless close monitoring; stop the SSRI if possible.")
_r("linezolid", "@SNRI", "M", "Serotonin syndrome.", "Avoid unless close monitoring.")
_r("linezolid", "tramadol", "M", "Serotonin syndrome.", "Avoid unless close monitoring.")
_r("linezolid", "pethidine", "M", "Serotonin syndrome.", "Avoid.")
_r("linezolid", "@TCA", "M", "Serotonin syndrome.", "Avoid unless close monitoring.")
_r("linezolid", "@TRIPTAN", "M", "Serotonin syndrome.", "Avoid unless close monitoring.")
_r("linezolid", "dextromethorphan", "M", "Serotonin syndrome.", "Avoid.")
_r("@SSRI", "tramadol", "M", "Serotonin syndrome and seizure risk; fluoxetine/paroxetine also reduce tramadol analgesia (CYP2D6).", "Avoid; if essential use lowest doses and counsel on symptoms.")
_r("@SNRI", "tramadol", "M", "Serotonin syndrome and seizure risk.", "Avoid; if essential use lowest doses.")
_r("@TCA", "tramadol", "M", "Serotonin syndrome and seizure risk.", "Avoid; if essential use lowest doses.")
_r("@SSRI", "@TRIPTAN", "m", "Possible serotonin syndrome (rare).", "Counsel on symptoms; acceptable with monitoring.")
_r("@SSRI", "st john's wort", "M", "Serotonin syndrome.", "Avoid the combination.")
_r("@SNRI", "st john's wort", "M", "Serotonin syndrome.", "Avoid the combination.")
_r("@SSRI", "dextromethorphan", "m", "Serotonin syndrome risk; fluoxetine/paroxetine raise dextromethorphan levels.", "Avoid regular cough-syrup use.")
_r("@SSRI", "lithium", "m", "Serotonin syndrome, tremor.", "Monitor.")
_r("@SEROTONERGIC", "@SEROTONERGIC", "m", "Combining serotonergic drugs increases the risk of serotonin syndrome (agitation, tremor, sweating, fever, diarrhoea).", "Use only when intended; counsel on symptoms and use lowest doses.", True)
_r("fluoxetine", "@TCA", "M", "CYP2D6 inhibition raises TCA levels - toxicity and arrhythmia.", "Avoid or use low TCA doses with monitoring.")
_r("paroxetine", "@TCA", "M", "CYP2D6 inhibition raises TCA levels - toxicity and arrhythmia.", "Avoid or use low TCA doses with monitoring.")
_r("fluoxetine", "tamoxifen", "M", "Reduced conversion of tamoxifen to its active metabolite (CYP2D6) - may reduce breast-cancer protection.", "Avoid; choose an antidepressant that is a weak CYP2D6 inhibitor (e.g. citalopram, escitalopram, venlafaxine).")
_r("paroxetine", "tamoxifen", "M", "Reduced conversion of tamoxifen to its active metabolite (CYP2D6).", "Avoid; choose an antidepressant that is a weak CYP2D6 inhibitor.")
_r("fluoxetine", "codeine", "m", "Reduced conversion of codeine to morphine - weaker pain relief.", "Consider a different analgesic.")
_r("paroxetine", "codeine", "m", "Reduced conversion of codeine to morphine - weaker pain relief.", "Consider a different analgesic.")
_r("fluvoxamine", "theophylline", "M", "Theophylline levels rise several-fold - seizures, arrhythmia.", "Avoid; halve theophylline dose and monitor levels.")
_r("fluvoxamine", "tizanidine", "C", "Tizanidine levels rise ~30-fold - severe hypotension and sedation.", "Do not combine.")
_r("fluvoxamine", "clozapine", "M", "Clozapine levels rise - toxicity, seizures.", "Avoid or reduce clozapine dose with level monitoring.")
_r("fluvoxamine", "warfarin", "m", "INR rises.", "Monitor INR.")
_r("fluvoxamine", "diazepam", "m", "Diazepam levels rise - sedation.", "Counsel; monitor.")
_r("fluvoxamine", "carbamazepine", "m", "Carbamazepine levels rise.", "Monitor levels.")
_r("citalopram", "omeprazole", "m", "Citalopram levels rise (CYP2C19) - QT prolongation.", "Limit citalopram to 20 mg daily (label).")
_r("escitalopram", "omeprazole", "n", "Escitalopram levels rise.", "Monitor; consider lower dose.")
_r("@QT", "@QT", "m", "Additive QT-interval prolongation - small risk of torsades de pointes, higher with other risk factors (heart disease, low potassium/magnesium, older age, high doses).", "Usually acceptable for short courses; avoid in patients with heart disease or low potassium/magnesium; counsel to report palpitations or fainting.", True)
for _hi in ("sotalol", "methadone", "haloperidol", "chlorpromazine", "quinine", "lumefantrine", "citalopram", "ivabradine"):
    _r(_hi, "@QT", "M", "Additive QT-interval prolongation - risk of torsades de pointes and sudden cardiac death.", "Avoid combining; if essential, baseline ECG, correct potassium/magnesium and counsel to report palpitations or fainting.")
_r("domperidone", "@STRONG_CYP3A4", "C", "Domperidone levels rise - QT prolongation, ventricular arrhythmia, sudden death.", "Contraindicated (potent CYP3A4 inhibitors).")
_r("domperidone", "erythromycin", "C", "Domperidone levels rise - QT prolongation.", "Contraindicated.")
_r("domperidone", "@QT", "M", "Additive QT prolongation; the domperidone label contraindicates use with QT-prolonging drugs.", "Avoid the combination.")
_r("metoclopramide", "@ANTIPSYCHOTIC", "M", "Increased risk of extrapyramidal reactions (acute dystonia, parkinsonism) and neuroleptic malignant syndrome.", "Avoid the combination.")
_r("metoclopramide", "levodopa", "M", "Opposing effects - worsening of Parkinson's disease.", "Avoid; use domperidone only if appropriate and not otherwise contraindicated.")
_r("metoclopramide", "@SSRI", "m", "Increased risk of extrapyramidal effects / serotonin syndrome.", "Monitor.")
_r("metoclopramide", "@OPIOID", "m", "Opioids antagonise the gastro-prokinetic effect.", "Monitor effect.")
_r("@OPIOID", "@BENZO", "M", "Profound sedation, respiratory depression, coma and death (regulators warn about this combination).", "Avoid; if essential use the lowest doses for the shortest time and counsel patient and carers on the warning signs.")
_r("@OPIOID", "@GABAPENTINOID", "M", "Respiratory depression and sedation.", "Avoid or use lowest doses; counsel on warning signs.")
_r("@OPIOID", "@SED_ANTIHISTAMINE", "m", "Additive sedation and respiratory depression.", "Counsel; avoid driving.")
_r("@OPIOID", "alcohol", "M", "Profound sedation and respiratory depression.", "Advise to avoid alcohol.")
_r("@BENZO", "alcohol", "M", "Profound sedation and respiratory depression.", "Advise to avoid alcohol.")
_r("@OPIOID", "@ANTIPSYCHOTIC", "m", "Additive sedation, low blood pressure.", "Monitor.")
_r("codeine", "@ENZYME_INDUCER", "n", "Opioid effect may be altered.", "Monitor.")
_r("tramadol", "carbamazepine", "M", "Tramadol levels fall and seizure risk rises.", "Avoid.")
_r("tramadol", "@ANTIPSYCHOTIC", "m", "Lower seizure threshold.", "Use with caution.")
_r("@CNS_DEPRESSANT", "@CNS_DEPRESSANT", "m", "Additive drowsiness, slowed reactions and, at higher doses, respiratory depression.", "Counsel not to drive or use machinery; avoid alcohol; use lowest effective doses.", True)
_r("@ANTICHOLINERGIC", "@ANTICHOLINERGIC", "m", "Additive anticholinergic effects: dry mouth, constipation, urinary retention, blurred vision, confusion (especially in the elderly).", "Avoid stacking in older patients; monitor.", True)
_r("clozapine", "carbamazepine", "C", "Additive risk of agranulocytosis (and carbamazepine lowers clozapine levels).", "Contraindicated.")
_r("clozapine", "@BENZO", "M", "Risk of collapse with respiratory/cardiac depression (mainly with injections).", "Use with great caution and monitoring.")
_r("clozapine", "ciprofloxacin", "M", "Clozapine levels rise - toxicity, seizures.", "Monitor levels; reduce dose.")
_r("olanzapine", "ciprofloxacin", "m", "Olanzapine levels rise.", "Monitor for sedation.")
_r("@ANTIPSYCHOTIC", "levodopa", "m", "Antipsychotics oppose the effect of levodopa.", "Avoid; use quetiapine or clozapine if an antipsychotic is essential in Parkinson's disease.")
_r("levodopa", "iron", "m", "Iron reduces levodopa absorption.", "Separate doses by at least 2 hours.")
_r("lithium", "carbamazepine", "m", "Neurotoxicity even with normal lithium levels.", "Monitor for tremor, ataxia, confusion.")
_r("lithium", "haloperidol", "m", "Neurotoxicity (encephalopathic syndrome) reported.", "Use lowest doses; monitor.")
_r("lithium", "metronidazole", "m", "Lithium levels rise - toxicity.", "Monitor lithium level.")
_r("lithium", "theophylline", "m", "Lithium levels fall.", "Monitor lithium level.")
_r("@TRIPTAN", "ergotamine", "C", "Additive vasoconstriction (prolonged vasospasm).", "Do not take within 24 hours of each other.")
_r("ergotamine", "@MACROLIDE_3A4", "C", "Ergotism - severe peripheral/cerebral ischaemia (erythromycin, clarithromycin).", "Contraindicated.")
_r("ergotamine", "@STRONG_CYP3A4", "C", "Ergotism - severe vasospasm and tissue ischaemia.", "Contraindicated.")
_r("ergotamine", "fluconazole", "M", "Ergotamine levels may rise.", "Avoid.")
_r("ergotamine", "@BETA_BLOCKER", "m", "Increased peripheral vasoconstriction.", "Monitor for cold/pale extremities.")
_r("methylergometrine", "@STRONG_CYP3A4", "C", "Ergotism/vasospasm.", "Contraindicated.")
_r("methylergometrine", "@MACROLIDE_3A4", "M", "Ergotism/vasospasm.", "Avoid.")
_r("tizanidine", "ciprofloxacin", "C", "Tizanidine levels rise ~10-fold - severe hypotension and sedation.", "Do not combine.")
_r("tizanidine", "@ANTIHYPERTENSIVE", "m", "Additive hypotension.", "Monitor BP.")
_r("gabapentin", "@POLYVALENT_CATION", "m", "Aluminium/magnesium antacids reduce gabapentin absorption (~20%).", "Take gabapentin at least 2 hours after the antacid.")
_r("sulpiride", "@ANTIPSYCHOTIC", "m", "Duplicate antipsychotic therapy; additive QT prolongation and extrapyramidal effects.", "Avoid duplication.")

# ---- antiepileptics
_r("valproate", "lamotrigine", "M", "Lamotrigine levels roughly double - risk of severe skin reactions (Stevens-Johnson syndrome).", "Use half the lamotrigine starting dose and slow titration; counsel to report rash immediately.")
_r("valproate", "@CARBAPENEM", "M", "Valproate levels fall sharply within 24 hours - loss of seizure control (not reliably reversed by increasing the dose).", "Avoid; use another antibiotic.")
_r("valproate", "phenobarbital", "m", "Phenobarbital levels rise - sedation.", "Monitor.")
_r("valproate", "carbamazepine", "m", "Carbamazepine epoxide metabolite rises; valproate levels fall.", "Monitor levels.")
_r("valproate", "phenytoin", "m", "Free phenytoin rises, total falls; levels unreliable.", "Monitor free phenytoin.")
_r("carbamazepine", "phenytoin", "m", "Levels of both drugs may change unpredictably.", "Monitor levels.")
_r("carbamazepine", "@MACROLIDE_3A4", "M", "Carbamazepine levels rise - toxicity (drowsiness, ataxia, diplopia) with clarithromycin/erythromycin.", "Avoid; use azithromycin if a macrolide is needed.")
_r("carbamazepine", "isoniazid", "M", "Carbamazepine levels rise; isoniazid hepatotoxicity increases.", "Monitor levels and liver function.")
_r("carbamazepine", "cimetidine", "m", "Carbamazepine levels rise.", "Use famotidine instead or monitor levels.")
_r("carbamazepine", "@TETRACYCLINE", "m", "Doxycycline levels fall.", "Consider higher doxycycline dose.")
_r("carbamazepine", "levothyroxine", "m", "Levothyroxine requirement may rise.", "Monitor thyroid function.")
_r("phenytoin", "fluconazole", "M", "Phenytoin levels rise - toxicity (nystagmus, ataxia, confusion).", "Monitor phenytoin levels; reduce dose.")
_r("phenytoin", "miconazole", "M", "Phenytoin levels rise.", "Monitor phenytoin levels.")
_r("phenytoin", "isoniazid", "M", "Phenytoin levels rise - toxicity.", "Monitor phenytoin levels.")
_r("phenytoin", "metronidazole", "m", "Phenytoin levels rise.", "Monitor levels.")
_r("phenytoin", "sulfamethoxazole", "M", "Phenytoin levels rise; folate antagonism.", "Monitor phenytoin levels.")
_r("phenytoin", "omeprazole", "m", "Phenytoin levels may rise.", "Monitor levels.")
_r("phenytoin", "cimetidine", "m", "Phenytoin levels rise.", "Use famotidine instead or monitor levels.")
_r("phenytoin", "folic acid", "m", "Phenytoin levels may fall - loss of seizure control.", "Monitor levels when starting folic acid.")
_r("phenytoin", "@CORTICOSTEROID", "m", "Steroid effect reduced (and phenytoin levels may change).", "Monitor response; steroid dose may need to rise.")
_r("phenytoin", "@FLUOROQUINOLONE", "m", "Phenytoin levels may fall with ciprofloxacin.", "Monitor levels.")
_r("phenytoin", "chloramphenicol", "M", "Phenytoin levels rise.", "Monitor levels.")
_r("lamotrigine", "@CONTRACEPTIVE", "m", "Oestrogen lowers lamotrigine levels (about 50%) - loss of seizure control; levels rise in the pill-free week.", "Adjust lamotrigine dose with specialist advice.")
_r("lamotrigine", "rifampicin", "m", "Lamotrigine levels fall.", "Monitor seizure control.")
_r("lamotrigine", "carbamazepine", "m", "Lamotrigine levels fall.", "Dose adjustment may be needed.")
_r("@ENZYME_INDUCER", "@CONTRACEPTIVE", "M", "Contraceptive failure (enzyme induction lowers hormone levels).", "Use alternative/additional contraception (e.g. copper IUD) and for 4 weeks (rifampicin: 4 weeks) after stopping.")
_r("topiramate", "@CONTRACEPTIVE", "m", "Contraceptive efficacy may fall at topiramate doses above 200 mg/day.", "Advise additional contraception.")
_r("griseofulvin", "@CONTRACEPTIVE", "M", "Contraceptive failure and breakthrough bleeding.", "Use additional contraception during and for 1 month after.")
_r("tranexamic acid", "@CONTRACEPTIVE", "m", "Additive thrombosis risk with combined hormonal contraceptives.", "Use with caution; counsel on clot symptoms.")
_r("@CONTRACEPTIVE", "ciclosporin", "m", "Ciclosporin levels rise.", "Monitor levels.")
_r("@CONTRACEPTIVE", "theophylline", "m", "Theophylline levels rise.", "Monitor levels.")
_r("ethinylestradiol", "levothyroxine", "m", "Oestrogens raise thyroid-binding globulin - higher levothyroxine requirement.", "Monitor thyroid function.")

# ---- anti-infectives
_r("@FLUOROQUINOLONE", "@POLYVALENT_CATION", "M", "Chelation reduces quinolone absorption - treatment failure.", "Take the quinolone at least 2 hours before or 4-6 hours after antacids, iron, zinc, calcium, magnesium or sucralfate.")
_r("@FLUOROQUINOLONE", "@CORTICOSTEROID", "M", "Markedly increased risk of tendon inflammation and rupture, especially in older patients.", "Avoid; stop the quinolone at the first sign of tendon pain.")
_r("ciprofloxacin", "theophylline", "M", "Theophylline levels rise - nausea, seizures, arrhythmia.", "Reduce theophylline dose (by up to half) and monitor levels; consider another antibiotic.")
_r("ciprofloxacin", "caffeine", "n", "Caffeine effects prolonged.", "Counsel.")
_r("ciprofloxacin", "methotrexate", "m", "Methotrexate levels rise.", "Monitor blood counts.")
_r("ciprofloxacin", "duloxetine", "m", "Duloxetine levels rise.", "Monitor.")
_r("@TETRACYCLINE", "@POLYVALENT_CATION", "m", "Chelation reduces tetracycline absorption.", "Separate doses by 2-3 hours (doxycycline/tetracycline before cations).")
_r("@TETRACYCLINE", "isotretinoin", "C", "Increased risk of raised intracranial pressure (benign intracranial hypertension).", "Do not combine.")
_r("@TETRACYCLINE", "acitretin", "M", "Raised intracranial pressure.", "Avoid.")
_r("@TETRACYCLINE", "rifampicin", "m", "Doxycycline levels fall.", "Monitor response.")
_r("isotretinoin", "vitamin a", "C", "Additive vitamin A toxicity (hypervitaminosis A).", "Avoid vitamin A supplements.")
_r("acitretin", "vitamin a", "C", "Additive vitamin A toxicity.", "Avoid vitamin A supplements.")
_r("isotretinoin", "methotrexate", "M", "Increased liver toxicity.", "Avoid.")
_r("@NITROIMIDAZOLE", "alcohol", "M", "Disulfiram-like reaction: flushing, throbbing headache, nausea, vomiting, palpitations.", "Avoid alcohol during treatment and for 48 hours afterwards (72 hours for tinidazole).")
_r("cefoperazone", "alcohol", "M", "Disulfiram-like reaction.", "Avoid alcohol during and for several days after treatment.")
_r("@NITROIMIDAZOLE", "lithium", "m", "Lithium levels rise.", "Monitor lithium level.")
_r("metronidazole", "@ENZYME_INDUCER", "m", "Metronidazole levels fall (phenobarbital, rifampicin).", "Monitor response.")
_r("@MACROLIDE_3A4", "theophylline", "M", "Theophylline levels rise (clarithromycin, erythromycin) - toxicity.", "Reduce theophylline dose and monitor levels; azithromycin has less effect.")
_r("@MACROLIDE_3A4", "midazolam", "M", "Midazolam levels rise - prolonged sedation.", "Avoid or reduce midazolam dose.")
_r("@MACROLIDE_3A4", "alprazolam", "m", "Alprazolam levels rise - sedation.", "Counsel; reduce dose if needed.")
_r("@STRONG_CYP3A4", "midazolam", "C", "Oral midazolam levels rise massively - prolonged sedation and respiratory depression.", "Contraindicated for oral midazolam; avoid for injections.")
_r("@STRONG_CYP3A4", "alprazolam", "M", "Alprazolam levels rise - heavy sedation.", "Avoid (ketoconazole/itraconazole) or reduce dose.")
_r("clarithromycin", "colchicine", "M", "Colchicine toxicity, potentially fatal, especially in kidney or liver impairment.", "Avoid; if essential reduce colchicine dose and monitor.")
_r("@AZOLE", "colchicine", "M", "Colchicine levels rise - toxicity.", "Avoid or reduce dose, especially in renal impairment.")
_r("clarithromycin", "@CALCINEURIN", "M", "Ciclosporin/tacrolimus levels rise - kidney toxicity.", "Avoid or monitor levels closely.")
_r("@AZOLE", "@CALCINEURIN", "M", "Ciclosporin/tacrolimus levels rise - toxicity.", "Monitor levels and kidney function; reduce dose.")
_r("erythromycin", "@CALCINEURIN", "M", "Ciclosporin/tacrolimus levels rise.", "Monitor levels.")
_r("rifampicin", "@CALCINEURIN", "M", "Ciclosporin/tacrolimus levels fall - transplant rejection risk.", "Avoid or monitor levels closely.")
_r("@ENZYME_INDUCER", "@CALCINEURIN", "M", "Ciclosporin/tacrolimus levels fall - rejection risk.", "Monitor levels.")
_r("@CALCINEURIN", "@K_SPARING", "M", "Hyperkalaemia.", "Avoid.")
_r("@CALCINEURIN", "st john's wort", "M", "Immunosuppressant levels fall - rejection risk.", "Avoid.")
_r("rifampicin", "@CORTICOSTEROID", "M", "Corticosteroid effect reduced (enzyme induction).", "Increase steroid dose as needed; monitor.")
_r("@ENZYME_INDUCER", "@CORTICOSTEROID", "m", "Corticosteroid effect reduced.", "Monitor response; dose may need to rise.")
_r("@STRONG_CYP3A4", "@CORTICOSTEROID", "m", "Corticosteroid levels rise (ketoconazole, itraconazole, voriconazole) - Cushingoid effects.", "Monitor.")
_r("clarithromycin", "@CORTICOSTEROID", "m", "Corticosteroid levels rise (methylprednisolone, dexamethasone).", "Monitor.")
_r("rifampicin", "isoniazid", "m", "Additive liver toxicity (standard TB regimen).", "Monitor liver function; counsel to report jaundice, dark urine.")
_r("isoniazid", "paracetamol", "m", "Increased risk of liver toxicity.", "Avoid regular high-dose paracetamol; monitor liver function.")
_r("isoniazid", "alcohol", "M", "Increased risk of liver injury.", "Advise to avoid alcohol.")
_r("isoniazid", "@POLYVALENT_CATION", "m", "Aluminium antacids reduce isoniazid absorption.", "Separate doses by 2 hours.")
_r("rifampicin", "@AZOLE", "M", "Azole levels fall - antifungal treatment failure (ketoconazole, itraconazole, voriconazole, fluconazole).", "Avoid (voriconazole/itraconazole contraindicated) or increase azole dose with monitoring.")
_r("rifampicin", "clarithromycin", "m", "Clarithromycin levels fall; rifampicin levels rise.", "Monitor response.")
_r("rifampicin", "methadone", "M", "Methadone levels fall - opioid withdrawal.", "Increase methadone dose with monitoring.")
_r("rifampicin", "tamoxifen", "m", "Tamoxifen levels fall.", "Avoid.")
_r("rifampicin", "levothyroxine", "m", "Levothyroxine requirement rises.", "Monitor thyroid function.")
_r("rifampicin", "@BENZO", "m", "Diazepam/midazolam levels fall.", "Monitor effect.")
_r("rifampicin", "sildenafil", "m", "Sildenafil levels fall.", "Monitor response.")
_r("itraconazole", "@ACID_SUPPRESSANT", "m", "Itraconazole capsule/ketoconazole absorption needs stomach acid - reduced antifungal effect.", "Take itraconazole capsules with a cola/acidic drink or use solution; avoid PPIs.")
_r("ketoconazole", "@ACID_SUPPRESSANT", "m", "Ketoconazole absorption needs stomach acid - reduced effect.", "Take 2 hours before the acid suppressant, or avoid.")
_r("itraconazole", "@POLYVALENT_CATION", "m", "Antacids reduce itraconazole capsule absorption.", "Take itraconazole at least 1 hour before or 2 hours after antacids.")
_r("ketoconazole", "@POLYVALENT_CATION", "m", "Antacids reduce ketoconazole absorption.", "Separate doses by 2 hours.")
_r("fluconazole", "@QT", "M", "Additive QT prolongation.", "Avoid or monitor ECG.")
_r("fluconazole", "rifampicin", "m", "Fluconazole levels fall.", "Monitor response.")
_r("@AZOLE", "@CONTRACEPTIVE", "n", "Possible small rise in hormone levels.", "No action usually needed.")
_r("ceftriaxone", "calcium", "M", "Ceftriaxone-calcium precipitates (fatal lung/kidney deposits in neonates); contraindicated in neonates with IV calcium.", "Never give IV calcium within 48 h of ceftriaxone in neonates; do not mix in the same line in anyone.")
_r("@AMINOGLYCOSIDE", "@AMINOGLYCOSIDE", "M", "Duplicate aminoglycosides - additive kidney and hearing toxicity.", "Do not combine.", True)
_r("@AMINOGLYCOSIDE", "vancomycin", "M", "Additive kidney and hearing toxicity.", "Monitor levels and kidney function.")
_r("@AMINOGLYCOSIDE", "@CALCINEURIN", "M", "Additive kidney toxicity.", "Monitor kidney function.")
_r("@AMINOGLYCOSIDE", "methotrexate", "m", "Additive kidney toxicity.", "Monitor.")
_r("sulfamethoxazole", "methotrexate", "C", "Severe bone-marrow suppression (co-trimoxazole/trimethoprim with methotrexate).", "Contraindicated.")
_r("trimethoprim", "methotrexate", "C", "Severe bone-marrow suppression.", "Contraindicated.")
_r("sulfamethoxazole", "@THIOPURINE", "M", "Increased bone-marrow suppression.", "Avoid or monitor blood counts.")
_r("sulfamethoxazole", "@CALCINEURIN", "m", "Increased kidney toxicity.", "Monitor.")
_r("trimethoprim", "digoxin", "n", "Digoxin levels may rise.", "Monitor.")
_r("@PENICILLIN", "methotrexate", "M", "Methotrexate clearance falls - toxicity (piperacillin, penicillins).", "Monitor methotrexate levels and blood counts.")
_r("amoxicillin", "allopurinol", "m", "Increased frequency of skin rash.", "Counsel on rash.")
_r("ampicillin", "allopurinol", "m", "Increased frequency of skin rash.", "Counsel on rash.")
_r("@PENICILLIN", "probenecid", "m", "Penicillin levels rise (sometimes intended).", "Monitor.")
_r("vancomycin", "@CALCINEURIN", "m", "Additive kidney toxicity.", "Monitor.")
_r("chloramphenicol", "@SULFONYLUREA", "M", "Sulfonylurea levels rise - hypoglycaemia.", "Monitor glucose.")
_r("nitrofurantoin", "@POLYVALENT_CATION", "n", "Magnesium trisilicate reduces nitrofurantoin absorption.", "Separate doses.")
_r("chloroquine", "@POLYVALENT_CATION", "m", "Antacids reduce chloroquine absorption.", "Separate doses by at least 4 hours.")
_r("hydroxychloroquine", "@POLYVALENT_CATION", "m", "Antacids reduce absorption.", "Separate doses by at least 4 hours.")
_r("chloroquine", "cimetidine", "m", "Chloroquine levels rise.", "Use famotidine or monitor.")
_r("quinine", "carbamazepine", "m", "Carbamazepine levels rise; quinine levels fall.", "Monitor.")
_r("lumefantrine", "rifampicin", "M", "Antimalarial levels fall - treatment failure.", "Avoid.")
_r("lumefantrine", "carbamazepine", "M", "Antimalarial levels fall - treatment failure.", "Avoid.")
_r("sofosbuvir", "rifampicin", "M", "Sofosbuvir levels fall - treatment failure.", "Avoid.")
_r("sofosbuvir", "carbamazepine", "M", "Sofosbuvir levels fall - treatment failure.", "Avoid.")
_r("sofosbuvir", "phenytoin", "M", "Sofosbuvir levels fall - treatment failure.", "Avoid.")
_r("sofosbuvir", "phenobarbital", "M", "Sofosbuvir levels fall - treatment failure.", "Avoid.")
_r("sofosbuvir", "st john's wort", "M", "Sofosbuvir levels fall - treatment failure.", "Avoid.")
_r("daclatasvir", "@ENZYME_INDUCER", "C", "Daclatasvir levels fall - treatment failure.", "Contraindicated with rifampicin, carbamazepine, phenytoin, St John's wort.")
_r("daclatasvir", "amiodarone", "M", "Symptomatic bradycardia reported with sofosbuvir-based regimens.", "Avoid; cardiac monitoring if essential.")
_r("ledipasvir", "@ACID_SUPPRESSANT", "M", "Ledipasvir absorption falls at higher gastric pH - reduced hepatitis C cure rate.", "Follow label: antacids 4 h apart; H2 blockers/PPIs only at limited doses with the regimen.")
_r("ledipasvir", "@POLYVALENT_CATION", "M", "Antacids reduce ledipasvir absorption.", "Separate by 4 hours.")
_r("velpatasvir", "@ACID_SUPPRESSANT", "M", "Velpatasvir absorption falls with acid suppression.", "Follow label (take with food; avoid omeprazole-class PPIs unless label allows).")
_r("tenofovir", "@AMINOGLYCOSIDE", "m", "Additive kidney toxicity.", "Monitor kidney function.")
_r("lamivudine", "trimethoprim", "n", "Lamivudine levels rise slightly.", "No action usually needed.")
_r("zidovudine", "ribavirin", "m", "Antagonism / anaemia.", "Monitor blood counts.")

# ---- GI / endocrine / supplements
_r("clopidogrel", "@NSAID", "m", "Increased bleeding risk.", "Avoid regular NSAIDs.")
_r("@PPI", "methotrexate", "m", "Methotrexate levels rise (mainly high-dose).", "Monitor; consider withholding the PPI.")
_r("@PPI", "iron", "m", "Reduced iron absorption with long-term acid suppression.", "Monitor ferritin/haemoglobin.")
_r("levothyroxine", "calcium", "m", "Calcium reduces levothyroxine absorption.", "Separate by at least 4 hours.")
_r("levothyroxine", "iron", "m", "Iron reduces levothyroxine absorption.", "Separate by at least 4 hours.")
_r("levothyroxine", "@POLYVALENT_CATION", "m", "Antacids, sucralfate, magnesium reduce absorption.", "Separate by at least 4 hours.")
_r("levothyroxine", "@PPI", "m", "Reduced levothyroxine absorption.", "Monitor TSH.")
_r("levothyroxine", "digoxin", "m", "Digoxin effect may fall as thyroid status normalises.", "Monitor digoxin response.")
_r("sucralfate", "@VKA", "m", "Reduced warfarin absorption.", "Separate by 2 hours; monitor INR.")
_r("sucralfate", "@FLUOROQUINOLONE", "M", "Reduced quinolone absorption.", "Separate by 2-6 hours.")
_r("@BISPHOSPHONATE", "@POLYVALENT_CATION", "M", "Calcium, antacids and iron prevent absorption of oral bisphosphonates.", "Take bisphosphonate on an empty stomach with water, 30-60 minutes before anything else.")
_r("methotrexate", "probenecid", "M", "Methotrexate levels rise - toxicity.", "Avoid.")
_r("methotrexate", "alcohol", "M", "Increased liver toxicity.", "Advise to avoid alcohol.")
_r("methotrexate", "leflunomide", "M", "Additive liver toxicity and bone-marrow suppression.", "Avoid or monitor closely.")
_r("methotrexate", "tetracycline", "n", "Possible increase in methotrexate toxicity.", "Monitor.")
_r("allopurinol", "@THIOPURINE", "M", "Azathioprine/mercaptopurine toxicity (severe bone-marrow suppression).", "Reduce thiopurine dose to one quarter-one third and monitor blood counts.")
_r("febuxostat", "@THIOPURINE", "C", "Severe bone-marrow suppression.", "Contraindicated.")
_r("allopurinol", "@THIAZIDE", "m", "Increased risk of hypersensitivity/kidney effects.", "Monitor.")
_r("allopurinol", "@ACEI", "n", "Increased hypersensitivity risk (rare).", "Counsel.")
_r("@THIOPURINE", "@ACEI", "m", "Anaemia / leucopenia.", "Monitor blood counts.")
_r("@THIOPURINE", "@VKA", "m", "Warfarin effect may be reduced.", "Monitor INR.")
_r("colchicine", "@STRONG_CYP3A4", "M", "Colchicine toxicity (can be fatal).", "Avoid or reduce colchicine dose sharply.")
_r("colchicine", "@CALCINEURIN", "M", "Colchicine toxicity and myopathy.", "Avoid.")
_r("tamoxifen", "letrozole", "m", "Reduced letrozole levels.", "Do not combine unless prescribed.")
_r("sildenafil", "amlodipine", "n", "Additive blood-pressure lowering.", "Counsel.")
_r("@CORTICOSTEROID", "@CORTICOSTEROID", "m", "Duplicate systemic steroid therapy - adrenal suppression, fluid retention, high glucose.", "Avoid duplication.", True)
_r("@CORTICOSTEROID", "@ANTIDIABETIC", "m", "Steroids raise blood glucose.", "Monitor glucose.")
_r("theophylline", "@ENZYME_INDUCER", "m", "Theophylline levels fall.", "Monitor levels.")
_r("theophylline", "cimetidine", "m", "Theophylline levels rise - toxicity.", "Use famotidine or monitor levels.")
_r("theophylline", "salbutamol", "m", "Additive hypokalaemia and tachycardia.", "Monitor potassium at higher doses.")
_r("salbutamol", "@LOOP", "m", "Additive potassium loss at high doses.", "Monitor potassium.")
_r("salbutamol", "@THIAZIDE", "m", "Additive potassium loss at high doses.", "Monitor potassium.")
_r("cimetidine", "propranolol", "m", "Propranolol levels rise - bradycardia.", "Use famotidine instead or monitor.")
_r("cimetidine", "@BENZO", "m", "Diazepam levels rise - sedation.", "Counsel; use famotidine.")
_r("cimetidine", "@TCA", "m", "TCA levels rise.", "Monitor.")
_r("cimetidine", "lidocaine", "m", "Lidocaine levels rise.", "Monitor.")
_r("st john's wort", "@CONTRACEPTIVE", "M", "Contraceptive failure (enzyme induction).", "Advise additional contraception; avoid St John's wort.")
_r("st john's wort", "ciclosporin", "M", "Ciclosporin levels fall - rejection risk.", "Avoid.")
_r("sildenafil", "ritonavir", "M", "Sildenafil levels rise markedly.", "Use 25 mg maximum every 48 hours.")
_r("calcium", "@FLUOROQUINOLONE", "M", "Calcium reduces quinolone absorption.", "Separate doses as for antacids.")
_r("vitamin e", "@ANTICOAGULANT", "m", "High-dose vitamin E may increase bleeding tendency.", "Monitor.")
_r("vitamin b6", "levodopa", "m", "Pyridoxine reduces the effect of levodopa given without a decarboxylase inhibitor.", "Check whether the levodopa product includes carbidopa/benserazide.")
_r("folic acid", "methotrexate", "n", "Folic acid reduces methotrexate toxicity (usually intended).", "Follow specialist schedule.")
_r("potassium chloride", "@CALCINEURIN", "M", "Hyperkalaemia.", "Avoid.")
_r("alcohol", "paracetamol", "m", "Chronic heavy alcohol use increases the risk of paracetamol liver injury.", "Keep to the lowest effective dose; avoid in heavy drinkers.")
_r("alcohol", "@SED_ANTIHISTAMINE", "m", "Additive sedation.", "Advise to avoid alcohol.")

# --------------------------------------------------------------------------- engine
RULES = R
_NAME_RE = {}


def _pattern(name):
    esc = re.escape(name.lower())
    esc = esc.replace(r"\ ", r"[\s\-]*").replace(r"\-", r"[\s\-]*")
    esc = esc.replace(r"\'", r"'?").replace(r"\.", r"\.?")
    return re.compile(r"(?<![a-z])" + esc + r"(?![a-z])")


def all_generics():
    names = set()
    for lst in DRUG_INDEX.values():
        names.update(lst)
    for lst in CLASSES.values():
        names.update(lst)
    for a, b, *_ in RULES:
        for t in (a, b):
            if not t.startswith("@"):
                names.add(t)
    return sorted(names)


GENERICS = None
_ALIAS_RE = None
_GEN_RE = None


def _build():
    global GENERICS, _ALIAS_RE, _GEN_RE, _PAIRS, _BY_DRUG
    GENERICS = all_generics()
    _GEN_RE = [(g, _pattern(g)) for g in GENERICS]
    _ALIAS_RE = [(al, _pattern(al), gens) for al, gens in ALIASES.items() if gens]
    # expand rules into pair table
    _PAIRS = {}
    _BY_DRUG = {}
    for a, b, sev, effect, mgmt, generic in RULES:
        A = set(CLASSES[a[1:]]) if a.startswith("@") else {a}
        B = set(CLASSES[b[1:]]) if b.startswith("@") else {b}
        for x in A:
            for y in B:
                if x == y:
                    continue
                key = frozenset((x, y))
                entry = {"severity": sev, "effect": effect, "management": mgmt, "generic": generic,
                         "group": "%s + %s" % (a[1:].replace("_", " ").title() if a.startswith("@") else a,
                                               b[1:].replace("_", " ").title() if b.startswith("@") else b)}
                lst = _PAIRS.setdefault(key, [])
                if not any(e["effect"] == effect and e["severity"] == sev for e in lst):
                    lst.append(entry)
    for key, lst in _PAIRS.items():
        for d in key:
            _BY_DRUG.setdefault(d, []).append(key)


_PAIRS, _BY_DRUG = {}, {}
_build()

# DDInter 2.0 supplemental offline dataset supplied by the NOOR POS user.
# The original CSV rows are deduplicated by DDInter drug-ID pair; the most severe
# supplied level is retained. DDInter does not provide management text in these CSVs.
_DDINTER_PATH = os.path.join(os.path.dirname(__file__), "reference_data", "ddinter_pairs.json.gz")
_DDINTER = {"pairs": {}, "drugs": [], "raw_rows": 0}
_DDINTER_NORM = {}
try:
    with open_reference_text(_DDINTER_PATH) as _f:
        _DDINTER = json.load(_f)
    _DDI_PAIR_ROWS = _DDINTER.get("pairs", [])
    _DDINTER["pairs"] = {}
    def _norm_ddi(value):
        return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()
    for _name in _DDINTER.get("drugs", []):
        _DDINTER_NORM[_norm_ddi(_name)] = _name
    _DDI_SEV = {"major": "M", "moderate": "m", "minor": "n", "unknown": "u"}
    for _entry in _DDI_PAIR_ROWS:
        _a, _b = _entry.get("a", ""), _entry.get("b", "")
        _key = frozenset((_norm_ddi(_a), _norm_ddi(_b)))
        if len(_key) != 2: continue
        _DDINTER["pairs"].setdefault(_key, []).append({
            "severity": _DDI_SEV.get(_entry.get("level", "unknown"), "u"),
            "effect": "DDInter 2.0 records an interaction for this pair; the supplied dataset does not include a clinical effect description.",
            "management": "Verify the interaction, clinical context and management in an authoritative current reference. DDInter severity: %s." % (_entry.get("level", "unknown").title()),
            "generic": False, "group": "DDInter 2.0", "source": "DDInter 2.0", "record_count": _entry.get("records", 1)
        })
    # Make DDInter ingredient names resolvable in free-text medicine names as well,
    # but do not add a second spelling when a NOOR generic already matches it.
    _NOOR_GENERIC_NAMES = list(GENERICS)
    _NOOR_NORMS = {_norm_ddi(x): x for x in _NOOR_GENERIC_NAMES}
    _DDINTER_EXTRA_NAMES = [x for x in _DDINTER.get("drugs", []) if _norm_ddi(x) not in _NOOR_NORMS]
    GENERICS = sorted(set(_NOOR_GENERIC_NAMES) | set(_DDINTER_EXTRA_NAMES))
    _GEN_RE = [(g, _pattern(g)) for g in sorted(GENERICS, key=len, reverse=True)]
except (OSError, ValueError, KeyError, TypeError):
    _DDINTER = {"pairs": {}, "drugs": [], "raw_rows": 0}
    _DDINTER_NORM = {}


_TOPICAL = re.compile(r"(?<![a-z])(cream|ointment|oint|lotion|shampoo|eye|ear|nasal|spray|paste|soap|wash|topical|gel|mouth ?wash|pessar(?:y|ies)|vaginal)(?![a-z])")
_ORAL_HINT = re.compile(r"(?<![a-z])(oral|tab(?:let)?s?|caps?(?:ule)?s?|syrup|suspension|hydroxide|magaldrate|antacid|simethicone|sachet)(?![a-z])")
_INJECT = re.compile(r"(?<![a-z])(inj(?:ection)?|infusion|iv|im|ampoule|amp|vial)(?![a-z])")
_ORAL_ONLY_CATIONS = {"iron", "zinc", "magnesium", "aluminium hydroxide", "magnesium hydroxide", "magnesium trisilicate", "magaldrate", "sucralfate"}


def resolve(text, screening=False):
    """Return the set of library generics found in a free-text medicine / item name.

    With screening=True (till and medication-list screening) topical products (creams, gels, drops, shampoos ...) are not
    matched, because the systemic interactions in this library do not apply to them, and injectable mineral products are not
    treated as oral chelating cations. The manual checker (screening=False) matches everything the user types."""
    return set(_resolve_cached((text or "").lower(), bool(screening)))


_SALT_MINERAL = re.compile(r"(?<=[a-z])\s+(calcium|magnesium|zinc|potassium)(?![a-z])")


@lru_cache(maxsize=8192)
def _resolve_cached(t, screening):
    found = set()
    if not t.strip():
        return frozenset()
    t = _SALT_MINERAL.sub(" ", t)  # 'atorvastatin calcium', 'esomeprazole magnesium' are salt forms, not mineral supplements
    if screening and _TOPICAL.search(t) and not _ORAL_HINT.search(t):
        return frozenset()
    for g, rx in _GEN_RE:
        if screening and g in NO_SCREEN:
            continue
        if rx.search(t):
            found.add(g)
    for al, rx, gens in _ALIAS_RE:
        if screening and al in NO_SCREEN:
            continue
        if rx.search(t):
            for g in gens:
                if not (screening and g in NO_SCREEN):
                    found.add(g)
    found = {g for g in found if g in GENERICS}
    if screening and _INJECT.search(t):
        found -= _ORAL_ONLY_CATIONS
    return frozenset(found)


def _filter_generic(entries):
    specific = [e for e in entries if not e["generic"]]
    if specific:
        return sorted(specific, key=lambda e: SEVERITY_RANK[e["severity"]])
    return sorted(entries, key=lambda e: SEVERITY_RANK[e["severity"]])


def pair_interactions(a, b):
    """Return local rules plus DDInter 2.0 records for two resolved ingredients."""
    lst = list(_PAIRS.get(frozenset((a, b)), []))
    ddi_key = frozenset((_norm_ddi(a), _norm_ddi(b)))
    if len(ddi_key) == 2:
        lst.extend(_DDINTER.get("pairs", {}).get(ddi_key, []))
    return sorted(lst, key=lambda e: SEVERITY_RANK.get(e.get("severity"), 4)) if lst else []


def check(generics):
    """Check every pair in a collection of generics. Returns list of dicts sorted by severity."""
    gens = sorted(set(generics))
    out = []
    for i in range(len(gens)):
        for j in range(i + 1, len(gens)):
            for e in pair_interactions(gens[i], gens[j]):
                out.append(dict(e, drug_a=gens[i], drug_b=gens[j]))
    out.sort(key=lambda e: (SEVERITY_RANK[e["severity"]], e["drug_a"], e["drug_b"]))
    return out


def interactions_for(generic):
    """All known interactions of one drug, grouped by identical effect text."""
    groups = {}
    for key in _BY_DRUG.get(generic, []):
        other = next(iter(key - {generic}))
        for e in pair_interactions(generic, other):
            k = (e["severity"], e["effect"], e["management"])
            groups.setdefault(k, set()).add(other)
    rows = [dict(severity=k[0], effect=k[1], management=k[2], partners=sorted(v)) for k, v in groups.items()]
    rows.sort(key=lambda r: (SEVERITY_RANK[r["severity"]], r["partners"][0]))
    return rows


def classes_of(generic):
    return sorted(c.replace("_", " ").title() for c, members in CLASSES.items() if generic in members)


def stats():
    return {"drugs": len(GENERICS), "rules": len(RULES), "pairs": len(_PAIRS) + len(_DDINTER.get("pairs", {})), "classes": len(CLASSES), "aliases": len(ALIASES), "ddinter_drugs": len(_DDINTER.get("drugs", [])), "ddinter_pairs": len(_DDINTER.get("pairs", {})), "ddinter_rows": _DDINTER.get("raw_rows", 0)}
