"""
NOOR POS - built-in medicine catalogue (generic level).

Each line:  Generic name | presentation ; presentation ; ...        (presentation = "<strength> <form>")
Forms: tab cap syr susp inj drops cream oint gel inh sach supp sol eye nasal lotion pen

This is a STARTER catalogue of common generic presentations used in Pakistan, written so that staff can add items to
stock quickly with the correct generic name already filled in. It is NOT the DRAP register: it does not contain brand
names, manufacturers, pack sizes or prices. Load brand lists with Items > Import CSV. Prices/costs are left at 0.
"""

FORMS = {
    "tab": ("Tablet", "tablet", 10), "cap": ("Capsule", "capsule", 10), "syr": ("Syrup", "bottle", 1), "susp": ("Suspension", "bottle", 1),
    "inj": ("Injection", "vial", 1), "drops": ("Drops", "bottle", 1), "cream": ("Cream", "tube", 1), "oint": ("Ointment", "tube", 1),
    "gel": ("Gel", "tube", 1), "inh": ("Inhaler", "inhaler", 1), "sach": ("Sachet", "sachet", 1), "supp": ("Suppository", "suppository", 1),
    "sol": ("Solution", "bottle", 1), "eye": ("Eye Drops", "bottle", 1), "nasal": ("Nasal Spray", "bottle", 1), "lotion": ("Lotion", "bottle", 1),
    "pen": ("Pen / Prefilled", "pen", 1),
}

RAW = {
"Analgesic / antipyretic": """
Paracetamol | 500 mg tab; 120 mg/5 ml syr; 250 mg/5 ml syr; 100 mg/ml drops; 1 g/100 ml inj; 125 mg supp
Aspirin | 75 mg tab; 300 mg tab
Ibuprofen | 200 mg tab; 400 mg tab; 600 mg tab; 100 mg/5 ml susp
Diclofenac | 50 mg tab; 100 mg tab; 75 mg/3 ml inj; 1% gel; 100 mg supp
Naproxen | 250 mg tab; 500 mg tab
Mefenamic Acid | 250 mg cap; 500 mg tab; 50 mg/5 ml susp
Ketoprofen | 50 mg cap; 100 mg tab
Indomethacin | 25 mg cap
Piroxicam | 20 mg cap; 0.5% gel
Meloxicam | 7.5 mg tab; 15 mg tab
Celecoxib | 100 mg cap; 200 mg cap
Etoricoxib | 60 mg tab; 90 mg tab; 120 mg tab
Ketorolac | 10 mg tab; 30 mg/ml inj
Flurbiprofen | 100 mg tab
Aceclofenac | 100 mg tab
Lornoxicam | 8 mg tab
Dexibuprofen | 300 mg tab
Dexketoprofen | 25 mg tab
Nabumetone | 500 mg tab
Orphenadrine | 100 mg tab
Tramadol | 50 mg cap; 100 mg tab; 100 mg/2 ml inj
Tapentadol | 50 mg tab
Morphine | 10 mg/ml inj
Pethidine | 50 mg/ml inj
Fentanyl | 50 mcg/ml inj
Nalbuphine | 10 mg/ml inj
Buprenorphine | 0.3 mg/ml inj
Ibuprofen + Paracetamol | 400 mg/325 mg tab
""",
"Antibiotic": """
Amoxicillin | 250 mg cap; 500 mg cap; 125 mg/5 ml susp; 250 mg/5 ml susp
Amoxicillin + Clavulanic Acid | 375 mg tab; 625 mg tab; 1 g tab; 156 mg/5 ml susp; 312 mg/5 ml susp; 1.2 g inj
Ampicillin | 250 mg cap; 500 mg cap; 500 mg inj; 1 g inj
Ampicillin + Cloxacillin | 500 mg cap
Flucloxacillin | 250 mg cap; 500 mg cap; 125 mg/5 ml susp
Cloxacillin | 500 mg cap; 500 mg inj
Phenoxymethylpenicillin | 250 mg tab
Benzylpenicillin | 1 MU inj
Piperacillin + Tazobactam | 4.5 g inj
Cefixime | 200 mg cap; 400 mg cap; 100 mg/5 ml susp
Cefuroxime | 250 mg tab; 500 mg tab; 125 mg/5 ml susp; 750 mg inj
Ceftriaxone | 250 mg inj; 500 mg inj; 1 g inj
Cefotaxime | 1 g inj
Ceftazidime | 1 g inj
Cefpodoxime | 200 mg tab
Cefaclor | 250 mg cap; 125 mg/5 ml susp
Cefadroxil | 500 mg cap; 250 mg/5 ml susp
Cephalexin | 250 mg cap; 500 mg cap; 125 mg/5 ml susp
Cefepime | 1 g inj
Cefoperazone + Sulbactam | 1.5 g inj
Meropenem | 500 mg inj; 1 g inj
Imipenem + Cilastatin | 500 mg inj
Ertapenem | 1 g inj
Azithromycin | 250 mg tab; 500 mg tab; 200 mg/5 ml susp
Clarithromycin | 250 mg tab; 500 mg tab; 125 mg/5 ml susp
Erythromycin | 250 mg tab; 500 mg tab; 125 mg/5 ml susp
Ciprofloxacin | 250 mg tab; 500 mg tab; 200 mg/100 ml inj
Levofloxacin | 250 mg tab; 500 mg tab; 750 mg tab
Ofloxacin | 200 mg tab; 400 mg tab
Moxifloxacin | 400 mg tab
Norfloxacin | 400 mg tab
Doxycycline | 100 mg cap
Tetracycline | 250 mg cap
Minocycline | 100 mg tab
Gentamicin | 80 mg/2 ml inj
Amikacin | 250 mg/2 ml inj; 500 mg/2 ml inj
Tobramycin | 80 mg/2 ml inj
Streptomycin | 1 g inj
Sulfamethoxazole + Trimethoprim | 480 mg tab; 960 mg tab; 240 mg/5 ml susp
Nitrofurantoin | 100 mg cap
Clindamycin | 150 mg cap; 300 mg cap; 300 mg/2 ml inj; 600 mg/4 ml inj
Linezolid | 600 mg tab; 600 mg/300 ml inj
Vancomycin | 500 mg inj; 1 g inj
Colistin | 1 MIU inj
Chloramphenicol | 1 g inj
Fusidic Acid | 2% cream; 2% oint
Teicoplanin | 400 mg inj
Tigecycline | 50 mg inj
""",
"Antiprotozoal / antiparasitic / antifungal": """
Metronidazole | 200 mg tab; 400 mg tab; 200 mg/5 ml susp; 500 mg/100 ml inj
Tinidazole | 500 mg tab
Ornidazole | 500 mg tab
Albendazole | 400 mg tab; 200 mg/5 ml susp
Mebendazole | 100 mg tab; 100 mg/5 ml susp
Ivermectin | 3 mg tab; 6 mg tab
Praziquantel | 600 mg tab
Nitazoxanide | 500 mg tab; 100 mg/5 ml susp
Fluconazole | 50 mg cap; 150 mg cap; 200 mg cap
Itraconazole | 100 mg cap
Ketoconazole | 200 mg tab; 2% cream; 2% lotion
Voriconazole | 200 mg tab
Miconazole | 2% cream; 2% gel
Clotrimazole | 1% cream
Terbinafine | 250 mg tab; 1% cream
Griseofulvin | 125 mg tab; 500 mg tab
Nystatin | 100,000 IU/ml drops
""",
"Antimalarial": """
Chloroquine | 250 mg tab; 50 mg/5 ml syr
Hydroxychloroquine | 200 mg tab
Artemether + Lumefantrine | 20 mg/120 mg tab
Artesunate | 60 mg inj
Quinine | 300 mg tab
Primaquine | 15 mg tab
Mefloquine | 250 mg tab
Sulfadoxine + Pyrimethamine | 500 mg/25 mg tab
""",
"Antituberculous": """
Rifampicin | 150 mg cap; 300 mg cap; 450 mg cap; 600 mg cap
Isoniazid | 100 mg tab; 300 mg tab
Pyrazinamide | 500 mg tab
Ethambutol | 400 mg tab
Dapsone | 100 mg tab
""",
"Antiviral": """
Acyclovir | 200 mg tab; 400 mg tab; 800 mg tab; 5% cream
Valaciclovir | 500 mg tab
Oseltamivir | 75 mg cap
Sofosbuvir | 400 mg tab
Daclatasvir | 60 mg tab
Ledipasvir + Sofosbuvir | 90 mg/400 mg tab
Velpatasvir + Sofosbuvir | 100 mg/400 mg tab
Ribavirin | 200 mg tab
Tenofovir | 300 mg tab
Entecavir | 0.5 mg tab
Lamivudine | 150 mg tab
""",
"Cardiovascular": """
Amlodipine | 5 mg tab; 10 mg tab
Nifedipine | 10 mg cap; 20 mg tab; 30 mg tab
Felodipine | 5 mg tab
Lercanidipine | 10 mg tab; 20 mg tab
Verapamil | 40 mg tab; 80 mg tab
Diltiazem | 30 mg tab; 60 mg tab
Atenolol | 25 mg tab; 50 mg tab; 100 mg tab
Metoprolol | 50 mg tab; 100 mg tab
Bisoprolol | 2.5 mg tab; 5 mg tab; 10 mg tab
Propranolol | 10 mg tab; 40 mg tab
Carvedilol | 6.25 mg tab; 12.5 mg tab; 25 mg tab
Nebivolol | 5 mg tab
Labetalol | 100 mg tab; 200 mg tab
Captopril | 25 mg tab
Enalapril | 5 mg tab; 10 mg tab
Lisinopril | 5 mg tab; 10 mg tab; 20 mg tab
Ramipril | 2.5 mg tab; 5 mg tab; 10 mg tab
Perindopril | 4 mg tab; 8 mg tab
Losartan | 25 mg tab; 50 mg tab; 100 mg tab
Valsartan | 40 mg tab; 80 mg tab; 160 mg tab
Telmisartan | 40 mg tab; 80 mg tab
Irbesartan | 150 mg tab; 300 mg tab
Candesartan | 8 mg tab; 16 mg tab
Olmesartan | 20 mg tab; 40 mg tab
Sacubitril + Valsartan | 24 mg/26 mg tab; 49 mg/51 mg tab; 97 mg/103 mg tab
Losartan + Hydrochlorothiazide | 50 mg/12.5 mg tab
Amlodipine + Valsartan | 5 mg/80 mg tab; 5 mg/160 mg tab
Hydrochlorothiazide | 12.5 mg tab; 25 mg tab
Chlorthalidone | 25 mg tab
Indapamide | 1.5 mg tab; 2.5 mg tab
Furosemide | 40 mg tab; 20 mg/2 ml inj
Torsemide | 10 mg tab
Bumetanide | 1 mg tab
Spironolactone | 25 mg tab; 50 mg tab; 100 mg tab
Eplerenone | 25 mg tab; 50 mg tab
Clonidine | 0.1 mg tab
Methyldopa | 250 mg tab; 500 mg tab
Hydralazine | 25 mg tab
Doxazosin | 1 mg tab; 2 mg tab; 4 mg tab
Prazosin | 1 mg tab; 2 mg tab
Digoxin | 0.25 mg tab
Amiodarone | 200 mg tab
Sotalol | 80 mg tab
Glyceryl Trinitrate | 0.5 mg tab; 2.6 mg tab
Isosorbide Mononitrate | 20 mg tab; 40 mg tab
Isosorbide Dinitrate | 5 mg tab; 10 mg tab
Nicorandil | 10 mg tab; 20 mg tab
Ivabradine | 5 mg tab; 7.5 mg tab
Ranolazine | 500 mg tab
Trimetazidine | 20 mg tab; 35 mg tab
""",
"Lipid-lowering": """
Atorvastatin | 10 mg tab; 20 mg tab; 40 mg tab; 80 mg tab
Simvastatin | 10 mg tab; 20 mg tab; 40 mg tab
Rosuvastatin | 5 mg tab; 10 mg tab; 20 mg tab; 40 mg tab
Ezetimibe | 10 mg tab
Fenofibrate | 160 mg tab; 200 mg cap
Gemfibrozil | 600 mg tab
""",
"Anticoagulant / antiplatelet": """
Warfarin | 1 mg tab; 2 mg tab; 3 mg tab; 5 mg tab
Acenocoumarol | 1 mg tab; 4 mg tab
Rivaroxaban | 10 mg tab; 15 mg tab; 20 mg tab
Apixaban | 2.5 mg tab; 5 mg tab
Dabigatran | 110 mg cap; 150 mg cap
Heparin | 5000 IU/ml inj
Enoxaparin | 20 mg inj; 40 mg inj; 60 mg inj
Clopidogrel | 75 mg tab
Ticagrelor | 90 mg tab
Prasugrel | 10 mg tab
Cilostazol | 50 mg tab; 100 mg tab
Pentoxifylline | 400 mg tab
Tranexamic Acid | 500 mg cap; 500 mg/5 ml inj
""",
"Diabetes / endocrine": """
Metformin | 500 mg tab; 850 mg tab; 1000 mg tab
Glibenclamide | 5 mg tab
Gliclazide | 80 mg tab; 30 mg tab; 60 mg tab
Glimepiride | 1 mg tab; 2 mg tab; 3 mg tab; 4 mg tab
Glipizide | 5 mg tab
Repaglinide | 0.5 mg tab; 1 mg tab; 2 mg tab
Pioglitazone | 15 mg tab; 30 mg tab
Sitagliptin | 50 mg tab; 100 mg tab
Vildagliptin | 50 mg tab
Linagliptin | 5 mg tab
Saxagliptin | 5 mg tab
Empagliflozin | 10 mg tab; 25 mg tab
Dapagliflozin | 5 mg tab; 10 mg tab
Canagliflozin | 100 mg tab; 300 mg tab
Acarbose | 50 mg tab; 100 mg tab
Liraglutide | 18 mg/3 ml pen
Metformin + Glibenclamide | 500 mg/5 mg tab
Metformin + Sitagliptin | 500 mg/50 mg tab; 1000 mg/50 mg tab
Metformin + Vildagliptin | 500 mg/50 mg tab; 850 mg/50 mg tab; 1000 mg/50 mg tab
Insulin (Regular) | 100 IU/ml inj
Insulin (Isophane NPH) | 100 IU/ml inj
Insulin (Premix 30/70) | 100 IU/ml inj
Insulin Glargine | 100 IU/ml pen
Levothyroxine | 25 mcg tab; 50 mcg tab; 75 mcg tab; 100 mcg tab; 125 mcg tab
Carbimazole | 5 mg tab; 20 mg tab
Prednisolone | 5 mg tab; 10 mg tab; 20 mg tab
Prednisone | 5 mg tab; 20 mg tab
Dexamethasone | 0.5 mg tab; 4 mg tab; 4 mg/ml inj; 8 mg/2 ml inj
Hydrocortisone | 100 mg inj; 1% cream
Methylprednisolone | 4 mg tab; 16 mg tab; 40 mg inj; 500 mg inj
Betamethasone | 0.5 mg tab; 4 mg/ml inj; 0.1% cream
Deflazacort | 6 mg tab; 30 mg tab
Cabergoline | 0.5 mg tab
Bromocriptine | 2.5 mg tab
""",
"Gastro-intestinal": """
Omeprazole | 20 mg cap; 40 mg cap; 40 mg inj
Esomeprazole | 20 mg tab; 40 mg tab; 40 mg inj
Pantoprazole | 20 mg tab; 40 mg tab; 40 mg inj
Lansoprazole | 30 mg cap
Rabeprazole | 10 mg tab; 20 mg tab
Famotidine | 20 mg tab; 40 mg tab
Ranitidine | 150 mg tab; 300 mg tab; 50 mg/2 ml inj
Cimetidine | 200 mg tab; 400 mg tab
Sucralfate | 1 g tab; 1 g/5 ml susp
Aluminium Hydroxide + Magnesium Hydroxide | 200 mg/200 mg per 5 ml susp
Simethicone | 40 mg tab; 40 mg/ml drops
Domperidone | 10 mg tab; 1 mg/ml susp
Metoclopramide | 10 mg tab; 10 mg/2 ml inj
Ondansetron | 4 mg tab; 8 mg tab; 4 mg/2 ml inj
Hyoscine | 10 mg tab; 20 mg/ml inj
Dicyclomine | 10 mg tab; 20 mg tab
Mebeverine | 135 mg tab
Loperamide | 2 mg cap
Lactulose | 667 mg/ml syr
Bisacodyl | 5 mg tab; 10 mg supp
Senna | 7.5 mg tab
Ispaghula Husk | 3.5 g sach
Mesalazine | 400 mg tab; 800 mg tab
Sulfasalazine | 500 mg tab
Ursodeoxycholic Acid | 250 mg cap
Racecadotril | 100 mg cap
Oral Rehydration Salts | 20.5 g sach
""",
"Respiratory / allergy": """
Salbutamol | 2 mg tab; 4 mg tab; 2 mg/5 ml syr; 100 mcg inh; 5 mg/ml sol
Terbutaline | 2.5 mg tab; 1.5 mg/5 ml syr
Ipratropium | 20 mcg inh; 250 mcg/ml sol
Tiotropium | 18 mcg cap
Salmeterol + Fluticasone | 25 mcg/125 mcg inh; 25 mcg/250 mcg inh
Budesonide | 200 mcg inh; 0.5 mg/2 ml sol
Beclometasone | 250 mcg inh
Fluticasone | 50 mcg nasal
Theophylline | 200 mg tab; 300 mg tab
Aminophylline | 25 mg/ml inj
Montelukast | 4 mg tab; 5 mg tab; 10 mg tab
Cetirizine | 10 mg tab; 5 mg/5 ml syr
Levocetirizine | 5 mg tab
Loratadine | 10 mg tab; 5 mg/5 ml syr
Desloratadine | 5 mg tab
Fexofenadine | 120 mg tab; 180 mg tab
Chlorpheniramine | 4 mg tab; 2 mg/5 ml syr
Diphenhydramine | 25 mg cap; 14 mg/5 ml syr
Promethazine | 25 mg tab; 5 mg/5 ml syr; 25 mg/ml inj
Cyproheptadine | 4 mg tab; 2 mg/5 ml syr
Hydroxyzine | 10 mg tab; 25 mg tab
Pseudoephedrine | 60 mg tab
Ephedrine | 30 mg/ml inj
Dextromethorphan | 15 mg/5 ml syr
Guaifenesin | 100 mg/5 ml syr
Bromhexine | 8 mg tab; 4 mg/5 ml syr
Ambroxol | 30 mg tab; 15 mg/5 ml syr
Acetylcysteine | 200 mg sach; 600 mg tab
Carbocisteine | 375 mg cap; 250 mg/5 ml syr
""",
"CNS - neurology / psychiatry": """
Diazepam | 2 mg tab; 5 mg tab; 10 mg tab; 10 mg/2 ml inj
Alprazolam | 0.25 mg tab; 0.5 mg tab; 1 mg tab
Lorazepam | 1 mg tab; 2 mg tab; 4 mg/ml inj
Clonazepam | 0.5 mg tab; 2 mg tab
Bromazepam | 3 mg tab; 6 mg tab
Midazolam | 5 mg/ml inj
Nitrazepam | 5 mg tab
Clobazam | 10 mg tab
Zolpidem | 10 mg tab
Zopiclone | 7.5 mg tab
Phenobarbital | 15 mg tab; 30 mg tab; 60 mg tab; 200 mg/ml inj
Phenytoin | 100 mg cap; 250 mg/5 ml inj
Carbamazepine | 200 mg tab; 400 mg tab
Oxcarbazepine | 300 mg tab; 600 mg tab
Valproate | 200 mg tab; 500 mg tab; 200 mg/5 ml syr
Lamotrigine | 25 mg tab; 50 mg tab; 100 mg tab
Levetiracetam | 250 mg tab; 500 mg tab; 1000 mg tab
Topiramate | 25 mg tab; 50 mg tab; 100 mg tab
Gabapentin | 100 mg cap; 300 mg cap; 400 mg cap
Pregabalin | 25 mg cap; 50 mg cap; 75 mg cap; 150 mg cap
Fluoxetine | 20 mg cap
Sertraline | 50 mg tab; 100 mg tab
Paroxetine | 20 mg tab
Citalopram | 20 mg tab
Escitalopram | 10 mg tab; 20 mg tab
Fluvoxamine | 50 mg tab; 100 mg tab
Venlafaxine | 75 mg cap
Duloxetine | 20 mg cap; 30 mg cap; 60 mg cap
Desvenlafaxine | 50 mg tab; 100 mg tab
Amitriptyline | 10 mg tab; 25 mg tab
Nortriptyline | 10 mg cap; 25 mg cap
Imipramine | 25 mg tab
Clomipramine | 25 mg tab
Mirtazapine | 15 mg tab; 30 mg tab
Trazodone | 50 mg tab; 100 mg tab
Bupropion | 150 mg tab
Buspirone | 5 mg tab; 10 mg tab
Lithium | 300 mg tab
Haloperidol | 0.5 mg tab; 1.5 mg tab; 5 mg tab; 5 mg/ml inj
Risperidone | 1 mg tab; 2 mg tab; 3 mg tab; 4 mg tab
Olanzapine | 5 mg tab; 10 mg tab
Quetiapine | 25 mg tab; 100 mg tab; 200 mg tab; 300 mg tab
Chlorpromazine | 25 mg tab; 100 mg tab; 25 mg/ml inj
Aripiprazole | 5 mg tab; 10 mg tab; 15 mg tab
Clozapine | 25 mg tab; 100 mg tab
Trifluoperazine | 5 mg tab
Flupentixol | 0.5 mg tab
Amisulpride | 50 mg tab; 100 mg tab; 200 mg tab; 400 mg tab
Sulpiride | 50 mg tab; 200 mg tab
Levodopa + Carbidopa | 250 mg/25 mg tab
Pramipexole | 0.25 mg tab; 1 mg tab
Ropinirole | 0.25 mg tab; 1 mg tab; 2 mg tab
Trihexyphenidyl | 2 mg tab
Selegiline | 5 mg tab
Moclobemide | 150 mg tab
Donepezil | 5 mg tab; 10 mg tab
Memantine | 10 mg tab
Sumatriptan | 50 mg tab; 100 mg tab
Rizatriptan | 10 mg tab
Flunarizine | 5 mg tab; 10 mg tab
Betahistine | 8 mg tab; 16 mg tab; 24 mg tab
Baclofen | 10 mg tab
Tizanidine | 2 mg tab; 4 mg tab
Methocarbamol | 500 mg tab
Eperisone | 50 mg tab
""",
"Urology / sexual health / hormones": """
Sildenafil | 25 mg tab; 50 mg tab; 100 mg tab
Tadalafil | 5 mg tab; 10 mg tab; 20 mg tab
Vardenafil | 10 mg tab; 20 mg tab
Tamsulosin | 0.4 mg cap
Alfuzosin | 10 mg tab
Silodosin | 8 mg cap
Finasteride | 5 mg tab
Dutasteride | 0.5 mg cap
Oxybutynin | 5 mg tab
Solifenacin | 5 mg tab; 10 mg tab
Tolterodine | 2 mg tab
Ethinylestradiol + Levonorgestrel | 30 mcg/150 mcg tab
Levonorgestrel | 1.5 mg tab
Drospirenone + Ethinylestradiol | 3 mg/30 mcg tab
Norethisterone | 5 mg tab
Medroxyprogesterone | 5 mg tab; 10 mg tab; 150 mg/ml inj
Dydrogesterone | 10 mg tab
Estradiol | 1 mg tab; 2 mg tab
Clomiphene | 50 mg tab
Letrozole | 2.5 mg tab
Tamoxifen | 10 mg tab; 20 mg tab
Misoprostol | 200 mcg tab
Oxytocin | 5 IU/ml inj; 10 IU/ml inj
Methylergometrine | 0.125 mg tab; 0.2 mg/ml inj
Isotretinoin | 10 mg cap; 20 mg cap
""",
"Musculoskeletal / gout / immunology / oncology": """
Allopurinol | 100 mg tab; 300 mg tab
Febuxostat | 40 mg tab; 80 mg tab
Colchicine | 0.5 mg tab
Probenecid | 500 mg tab
Alendronate | 70 mg tab
Risedronate | 35 mg tab
Ibandronate | 150 mg tab
Methotrexate | 2.5 mg tab
Leflunomide | 10 mg tab; 20 mg tab
Azathioprine | 50 mg tab
Mercaptopurine | 50 mg tab
Ciclosporin | 25 mg cap; 50 mg cap; 100 mg cap
Tacrolimus | 0.5 mg cap; 1 mg cap; 5 mg cap
Mycophenolate | 250 mg cap; 500 mg tab
Cyclophosphamide | 50 mg tab
Capecitabine | 500 mg tab
Imatinib | 100 mg tab; 400 mg tab
""",
"Vitamins / minerals / supplements": """
Iron (Ferrous Sulfate) | 200 mg tab
Iron Polymaltose | 100 mg/5 ml syr; 100 mg tab
Iron Sucrose | 100 mg/5 ml inj
Zinc Sulfate | 20 mg tab; 20 mg/5 ml syr
Calcium Carbonate | 500 mg tab
Calcium Carbonate + Vitamin D3 | 500 mg/250 IU tab
Potassium Chloride | 600 mg tab
Folic Acid | 5 mg tab
Vitamin B12 (Cyanocobalamin) | 500 mcg tab; 1000 mcg/ml inj
Vitamin B6 (Pyridoxine) | 50 mg tab
Vitamin B1 + B6 + B12 | tab
Vitamin C | 500 mg tab
Vitamin D3 (Cholecalciferol) | 50000 IU cap
Vitamin E | 400 mg cap
Vitamin K (Phytomenadione) | 10 mg/ml inj
Multivitamin | tab; syr
""",
}

# Over-the-counter (everything else is flagged Prescription-only)
OTC = {"paracetamol", "aspirin", "ibuprofen", "aluminium hydroxide + magnesium hydroxide", "simethicone", "oral rehydration salts", "lactulose",
       "bisacodyl", "senna", "ispaghula husk", "cetirizine", "loratadine", "chlorpheniramine", "diphenhydramine", "dextromethorphan", "guaifenesin",
       "bromhexine", "ambroxol", "pseudoephedrine", "loperamide", "clotrimazole", "miconazole", "mebeverine", "hyoscine", "dicyclomine",
       "iron (ferrous sulfate)", "iron polymaltose", "zinc sulfate", "calcium carbonate", "calcium carbonate + vitamin d3", "folic acid",
       "vitamin b12 (cyanocobalamin)", "vitamin b6 (pyridoxine)", "vitamin b1 + b6 + b12", "vitamin c", "vitamin d3 (cholecalciferol)", "vitamin e",
       "multivitamin", "famotidine", "ranitidine", "omeprazole", "ibuprofen + paracetamol", "mefenamic acid", "diclofenac", "naproxen",
       "levonorgestrel", "mebendazole", "albendazole", "carbocisteine", "acetylcysteine", "terbinafine"}
# Narcotic / psychotropic items that are flagged "controlled" so they enter the controlled-drug register. Review for your licence.
CONTROLLED = {"morphine", "pethidine", "fentanyl", "buprenorphine", "diazepam", "alprazolam", "lorazepam", "clonazepam", "bromazepam", "midazolam",
              "nitrazepam", "clobazam", "zolpidem", "zopiclone", "phenobarbital", "tramadol", "tapentadol", "nalbuphine"}


from drug_library import GROUP_LABEL  # noqa: E402


def build():
    """Return the catalogue as a list of dicts."""
    out = []
    for group, block in RAW.items():
        for line in block.strip().splitlines():
            generic, pres = [x.strip() for x in line.split("|", 1)]
            for p in [x.strip() for x in pres.split(";")]:
                parts = p.split()
                form = parts[-1] if parts and parts[-1] in FORMS else "tab"
                strength = " ".join(parts[:-1]) if parts and parts[-1] in FORMS else p
                if p in ("tab", "syr", "cap"):
                    strength = ""
                fname, unit, pack = FORMS[form]
                name = ("%s %s %s" % (generic, strength, fname)).replace("  ", " ").strip()
                key = generic.lower()
                out.append(dict(name=name, generic=generic, category=fname, item_group=GROUP_LABEL.get(group, group), unit=unit, pack_size=pack,
                                rx=0 if key in OTC else 1, controlled=1 if key in CONTROLLED else 0, form=form))
    return out


CATALOGUE = build()
GROUPS = sorted({e["item_group"] for e in CATALOGUE})
