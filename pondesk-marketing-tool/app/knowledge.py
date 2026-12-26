"""Built-in market knowledge: works without any AI and grounds the AI's answers."""

# id: (name, potential customers, buyer types, decision-maker titles, OpenStreetMap filters, evidence keywords)
SEGMENTS = {
    "enterprise_it": ("Enterprise IT", "Large businesses, IT departments", ["End user"],
                      ["IT Manager", "Procurement Manager", "Head of IT"],
                      ['["office"="company"]', '["office"="financial"]'],
                      ["it department", "it infrastructure", "head office", "our offices", "workstations"]),
    "data_centres": ("Data Centres", "Data centre operators, hosting providers", ["Infrastructure provider", "End user"],
                     ["Data Centre Manager", "Infrastructure Manager", "Procurement Manager"],
                     ['["telecom"="data_center"]', '["building"="data_center"]', '["office"="it"]'],
                     ["data centre", "data center", "colocation", "hosting", "server", "rack"]),
    "manufacturing": ("Manufacturing & Automation", "Factories, industrial automation companies",
                      ["Manufacturer", "System integrator", "OEM"],
                      ["Engineering Manager", "Automation Engineer", "Purchasing Manager"],
                      ['["man_made"="works"]', '["industrial"="factory"]', '["office"="engineer"]'],
                      ["manufactur", "automation", "plc", "scada", "production line", "factory", "machine vision"]),
    "telecom": ("Telecommunications", "Telecom operators, network infrastructure providers", ["Infrastructure provider"],
                ["Network Manager", "Technical Director", "Procurement Manager"],
                ['["office"="telecommunication"]', '["craft"="electronics_repair"]'],
                ["telecom", "fibre", "network installation", "broadband", "5g", "structured cabling", "wireless"]),
    "integrators": ("IT Solution Providers & Integrators", "System integrators, MSPs, installers",
                    ["System integrator", "IT solution provider"],
                    ["Technical Director", "Solutions Architect", "Purchasing Manager"],
                    ['["office"="it"]'],
                    ["system integrat", "managed service", "it solutions", "it support", "installation", "bespoke"]),
    "marine": ("Marine & Offshore", "Shipyards, marine electronics installers, offshore operators",
               ["System integrator", "End user"], ["Technical Superintendent", "Procurement Manager"],
               ['["industrial"="shipyard"]', '["craft"="boatbuilder"]', '["waterway"="boatyard"]'],
               ["marine", "offshore", "vessel", "shipyard", "navigation", "bridge system"]),
    "creative": ("Media, Design & Engineering Studios", "Architects, VFX, video and engineering design firms",
                 ["End user"], ["Studio Manager", "Head of IT", "Technical Director"],
                 ['["office"="architect"]', '["office"="engineer"]', '["amenity"="studio"]'],
                 ["rendering", "3d", "vfx", "visualisation", "cad", "bim", "post production", "video editing"]),
    "education": ("Education & Research", "Universities, colleges, research labs", ["End user"],
                  ["IT Services Manager", "Procurement Officer"],
                  ['["amenity"="university"]', '["amenity"="college"]', '["office"="research"]'],
                  ["research", "laboratory", "university", "students", "computing facility"]),
    "healthcare": ("Healthcare", "Hospitals, clinics, medical device makers", ["End user", "OEM"],
                   ["IT Manager", "Biomedical Engineering Manager", "Procurement Manager"],
                   ['["amenity"="hospital"]'], ["medical", "clinical", "hospital", "diagnostic", "patient"]),
    "security": ("Security & Surveillance", "CCTV and access-control installers", ["System integrator"],
                 ["Technical Manager", "Operations Director"],
                 ['["office"="security"]', '["shop"="security"]'],
                 ["cctv", "surveillance", "access control", "security system"]),
    "logistics": ("Logistics & Transport", "Warehouses, fleet operators, vehicle system builders", ["End user"],
                  ["Operations Manager", "IT Manager", "Fleet Manager"],
                  ['["office"="logistics"]', '["industrial"="warehouse"]'],
                  ["warehouse", "fleet", "logistics", "in-vehicle", "telematics"]),
}

# keyword in category/product name -> (product type, market, markets suited, applications, strongest segments)
PRODUCT_TYPES = [
    (("graphics", "gpu", "accelerator"), "Graphics / compute accelerator", "Professional computing & AI hardware",
     ["3D rendering and CAD", "AI/ML compute", "Video production", "Machine vision"],
     ["creative", "data_centres", "education", "integrators", "manufacturing"]),
    (("processor", "xeon", "ryzen", "epyc", "/cat/amd", "/cat/intel"), "Processor", "Computing components",
     ["Server upgrades", "Workstation builds", "Embedded systems"],
     ["data_centres", "integrators", "enterprise_it", "manufacturing"]),
    (("memory", "dimm", "ram"), "Memory module", "Computing components",
     ["Server and workstation memory upgrades", "OEM system builds"],
     ["data_centres", "enterprise_it", "integrators"]),
    (("storage", "ssd", "hdd", "nas", "san", "das"), "Storage", "Data storage",
     ["Server storage", "Backup and archive", "Video recording"],
     ["data_centres", "enterprise_it", "integrators", "security", "creative"]),
    (("server", "rackmount"), "Server hardware", "Data centre & enterprise IT",
     ["Virtualisation", "Hosting", "On-premise applications"], ["data_centres", "enterprise_it", "integrators", "education"]),
    (("router", "switch", "network", "firewall", "gateway", "wireless", "sfp", "lan", "wifi", "5g", "4g", "load"),
     "Networking equipment", "Network infrastructure",
     ["Office and campus networks", "Network installation", "Remote site connectivity"],
     ["telecom", "integrators", "enterprise_it", "data_centres", "security"]),
    (("marine",), "Marine computer", "Marine electronics",
     ["Bridge and navigation systems", "Vessel monitoring"], ["marine", "integrators", "logistics"]),
    (("industrial", "panel", "hmi", "machine", "embedded", "vehicle", "iot", "rugged", "plc", "controller"),
     "Industrial computing", "Industrial automation & embedded",
     ["Factory automation", "Machine control and HMI", "Edge / IoT data collection"],
     ["manufacturing", "logistics", "marine", "integrators"]),
    (("camera", "surveillance", "cctv"), "Imaging / surveillance", "Security & imaging",
     ["Site surveillance", "Inspection"], ["security", "manufacturing", "logistics"]),
]

DEFAULT_TYPE = ("IT / electronics hardware", "IT hardware", ["Business IT equipment"],
                ["enterprise_it", "integrators", "education"])

def _seg(name, customers, buyers, filters, keywords, titles=("IT Manager", "Procurement Manager", "Technical Director")):
    return (name, customers, list(buyers), list(titles), filters, keywords)


SEGMENTS.update({
    "aerospace": _seg("Aerospace & Defence", "Aerospace, space, satellite and defence engineering firms", ["Manufacturer", "System integrator", "OEM"],
                      ['["office"="engineer"]', '["man_made"="works"]'], ["avionics", "aerospace", "satellite", "defence", "mission system", "simulation"]),
    "agriculture": _seg("Agriculture & Forestry", "Agri-tech firms and large growers", ["End user", "System integrator"],
                        ['["shop"="agrarian"]', '["craft"="agricultural_engines"]'], ["precision farming", "agritech", "sensor", "monitoring system", "automation"]),
    "finance": _seg("Banking & FinTech", "Banks, fintech and financial services", ["End user"],
                    ['["office"="financial"]', '["amenity"="bank"]'], ["fintech", "data centre", "it infrastructure", "trading platform", "cyber security", "server"]),
    "process": _seg("Chemical, Pharma & Food Processing", "Process plants and laboratories", ["Manufacturer", "End user"],
                    ['["man_made"="works"]', '["industrial"="factory"]'], ["process control", "scada", "automation", "production line", "laboratory", "traceability"],
                    ("Engineering Manager", "Procurement Manager", "IT Manager")),
    "construction": _seg("Construction & Smart Buildings", "Contractors, smart home and building system installers", ["System integrator", "End user"],
                         ['["office"="construction_company"]', '["craft"="electrician"]'], ["bim", "smart building", "building management", "smart home", "cctv", "access control"]),
    "gaming": _seg("Gaming & Esports", "Game studios, esports venues and PC builders", ["End user", "OEM"],
                   ['["leisure"="amusement_arcade"]', '["office"="it"]'], ["game development", "esports", "gaming lounge", "custom pc", "rendering"]),
    "government": _seg("Government & Public Sector", "Councils and public bodies (check tender rules)", ["End user"],
                       ['["office"="government"]', '["amenity"="townhall"]'], ["tender", "procurement", "ict", "public sector", "digital services"]),
    "energy": _seg("Energy, Oil, Gas & Mining", "Utilities, energy, petrochemical and mining operators", ["End user", "System integrator"],
                   ['["office"="energy_supplier"]', '["industrial"="oil"]', '["power"="plant"]'], ["scada", "remote monitoring", "control system", "substation", "offshore", "automation"],
                   ("Engineering Manager", "Procurement Manager", "IT Manager")),
})

# words found in a PONDESK industry name -> segment
_INDUSTRY_WORDS = [
    ("marine", "marine"), ("telecom", "telecom"), ("data center", "data_centres"), ("aerospace", "aerospace"), ("space", "aerospace"),
    ("military", "aerospace"), ("agricult", "agriculture"), ("bank", "finance"), ("chemical", "process"), ("pharma", "process"),
    ("food", "process"), ("construction", "construction"), ("smart home", "construction"), ("gaming", "gaming"),
    ("government", "government"), ("oil", "energy"), ("power", "energy"), ("mining", "energy"), ("education", "education"),
    ("medical", "healthcare"), ("health", "healthcare"), ("surveillance", "security"), ("automotive", "logistics"),
    ("vehicle", "logistics"), ("retail", "logistics"), ("media", "creative"), ("animation", "creative"), ("film", "creative"),
    ("broadcast", "creative"), ("publication", "creative"), ("ar/vr", "creative"), ("industrial", "manufacturing"),
    ("manufactur", "manufacturing"), ("robot", "manufacturing"), ("iot", "manufacturing"), ("network", "integrators"),
    ("consumer", "gaming"), ("automation", "manufacturing"),
]


def industry_segment(name):
    n = name.lower()
    return next((seg for word, seg in _INDUSTRY_WORDS if word in n), "enterprise_it")


MIDDLE_EAST = ["United Arab Emirates", "Saudi Arabia", "Oman", "Qatar", "Turkey", "Bahrain"]
COUNTRIES = {  # name: (ISO, dial code, postcode label, cold-email note)
    "United Kingdom": ("GB", "44", "Postcode", ""), "United States": ("US", "1", "ZIP code", ""),
    "United Arab Emirates": ("AE", "971", "P.O. Box", ""), "Saudi Arabia": ("SA", "966", "Postal code", "consent"),
    "Oman": ("OM", "968", "Postal code", ""), "Qatar": ("QA", "974", "P.O. Box", ""),
    "Turkey": ("TR", "90", "Posta kodu", "consent"), "Bahrain": ("BH", "973", "Postal code", ""),
    "Germany": ("DE", "49", "PLZ", "consent"), "France": ("FR", "33", "Code postal", ""),
    "Netherlands": ("NL", "31", "Postcode", ""), "Spain": ("ES", "34", "Código postal", "consent"),
    "Italy": ("IT", "39", "CAP", "consent"), "Ireland": ("IE", "353", "Eircode", ""),
    "Belgium": ("BE", "32", "Postcode", ""), "Poland": ("PL", "48", "Kod pocztowy", "consent"),
    "Austria": ("AT", "43", "PLZ", "consent"), "Sweden": ("SE", "46", "Postnummer", ""),
    "Denmark": ("DK", "45", "Postnummer", "consent"), "Switzerland": ("CH", "41", "PLZ", ""),
    "Norway": ("NO", "47", "Postnummer", ""), "Finland": ("FI", "358", "Postinumero", ""),
    "Portugal": ("PT", "351", "Código postal", ""), "Czechia": ("CZ", "420", "PSČ", "consent"),
    "Greece": ("GR", "30", "Postal code", "consent"), "Romania": ("RO", "40", "Cod poștal", "consent"),
    "Hungary": ("HU", "36", "Irányítószám", "consent"),
}


def region(country):
    if country == "United Kingdom":
        return "UK (primary)"
    if country == "United States":
        return "USA"
    return "Middle East & Turkey" if country in MIDDLE_EAST else "Europe"


def product_type(text):
    import re
    t = text.lower()
    for keys, *rest in PRODUCT_TYPES:
        if any((k in t) if "/" in k else re.search(r"\b" + re.escape(k), t) for k in keys):
            return rest
    return list(DEFAULT_TYPE)


# searched in turn when the user leaves city and postcode empty
CITIES = {
    "United Kingdom": ["London", "Manchester", "Birmingham", "Reading", "Cambridge", "Bristol", "Leeds"],
    "United States": ["New York", "San Jose", "Austin", "Chicago", "Boston"],
    "United Arab Emirates": ["Dubai", "Abu Dhabi", "Sharjah"], "Saudi Arabia": ["Riyadh", "Jeddah", "Dammam"],
    "Oman": ["Muscat", "Sohar", "Salalah"], "Qatar": ["Doha", "Al Rayyan"], "Turkey": ["Istanbul", "Ankara", "Izmir"],
    "Bahrain": ["Manama", "Riffa"], "Germany": ["Berlin", "Munich", "Hamburg", "Frankfurt"],
    "France": ["Paris", "Lyon", "Toulouse"], "Netherlands": ["Amsterdam", "Rotterdam", "Eindhoven"],
    "Spain": ["Madrid", "Barcelona", "Valencia"], "Italy": ["Milan", "Rome", "Turin"], "Ireland": ["Dublin", "Cork"],
    "Belgium": ["Brussels", "Antwerp"], "Poland": ["Warsaw", "Krakow", "Wroclaw"], "Austria": ["Vienna", "Linz"],
    "Sweden": ["Stockholm", "Gothenburg"], "Denmark": ["Copenhagen", "Aarhus"], "Switzerland": ["Zurich", "Geneva"],
    "Norway": ["Oslo", "Bergen"], "Finland": ["Helsinki", "Tampere"], "Portugal": ["Lisbon", "Porto"],
    "Czechia": ["Prague", "Brno"], "Greece": ["Athens", "Thessaloniki"], "Romania": ["Bucharest", "Cluj-Napoca"],
    "Hungary": ["Budapest"],
}
