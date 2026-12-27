"""'What this company does, in simple words' for any searched stock.

Three layers, best first:
  1. KNOWN: a hand-written note for well-known listed companies, with the brands people see every day
     (Radico Khaitan -> Magic Moments, 8PM; Emami -> Navratna, Zandu; Redington -> distributes Apple...).
  2. Key points from the company's screener.in page (often lists brand portfolio and revenue split).
  3. A plain-language line for the company's industry, plus the company's own description with the
     heavy business words swapped for everyday words.
So every company gets an answer, and popular ones get the brand names too.
"""
from __future__ import annotations

import re

# symbol -> (what they do, in simple words; brands / things you may know; optional "good to know")
KNOWN: dict[str, tuple] = {
    # ---------------- everyday household products (FMCG)
    "HINDUNILVR": ("Makes soaps, shampoos, detergents, tea, coffee and food items used in almost every Indian home.",
                   "Surf Excel, Rin, Wheel, Lux, Lifebuoy, Dove, Pears, Pond's, Glow & Lovely, Vim, Domex, Clinic Plus, "
                   "Sunsilk, Close-Up, Pepsodent, Brooke Bond Red Label, Taj Mahal tea, Bru coffee, Horlicks, Boost, "
                   "Kissan, Knorr", "Part of Unilever (UK). The ice cream business (Kwality Wall's) was split into a "
                   "separate company."),
    "ITC": ("Best known for cigarettes, but also sells packaged food, notebooks and soaps, and makes paper and "
            "packaging. Also a big buyer and exporter of farm produce.",
            "Gold Flake, Classic, Navy Cut (cigarettes); Aashirvaad atta, Sunfeast biscuits, Bingo!, Yippee! noodles, "
            "Dark Fantasy, B Natural juices, Classmate notebooks, Savlon, Fiama, Engage, Mangaldeep agarbatti",
            "The hotels business was split out into ITC Hotels in January 2025."),
    "ITCHOTELS": ("Runs luxury and business hotels across India.", "ITC Grand Chola, ITC Maurya, ITC Maratha, Welcomhotel, "
                  "Storii, Fortune Hotels", "Split out of ITC in January 2025; ITC still owns a large share."),
    "NESTLEIND": ("Makes packaged food, coffee, chocolates and baby food.",
                  "Maggi, KitKat, Munch, Milkybar, Bar-One, Nescafé, Cerelac, Lactogen, Nestlé a+ milk, Everyday dairy "
                  "whitener", "Indian arm of Nestlé (Switzerland)."),
    "BRITANNIA": ("Makes biscuits, bread, cakes, rusk and cheese.",
                  "Good Day, Marie Gold, Tiger, NutriChoice, 50-50, Milk Bikis, Bourbon, Treat, Little Hearts, "
                  "Britannia Cake, Britannia Cheese, Winkin' Cow"),
    "TATACONSUM": ("Sells tea, coffee, salt, pulses, spices, ready-to-cook food and packaged water.",
                   "Tata Tea (Premium, Agni, Gold), Tetley, Tata Salt, Tata Sampann, Tata Gluco+, Himalayan water, "
                   "Ching's Secret, Smith & Jones, Organic India, Soulfull; runs Starbucks cafés in India with Starbucks"),
    "DABUR": ("Makes Ayurvedic health products, hair oils, toothpaste, juices and home care items.",
              "Dabur Chyawanprash, Dabur Honey, Dabur Red toothpaste, Meswak, Vatika, Dabur Amla hair oil, Hajmola, "
              "Pudin Hara, Real juices, Honitus, Odomos, Odonil, Sanifresh"),
    "MARICO": ("Makes hair oils, edible oils, oats and men's grooming products.",
               "Parachute, Saffola oil and oats, Nihar Naturals, Hair & Care, Livon, Set Wet, Mediker, Beardo, "
               "True Elements, Plix"),
    "GODREJCP": ("Makes mosquito repellents, soaps, hair colour and air fresheners.",
                 "Good Knight, HIT, Cinthol, Godrej No.1 soap, Godrej Expert hair colour, Godrej aer, Ezee, Protekt"),
    "COLPAL": ("Makes toothpaste, toothbrushes and personal care products.",
               "Colgate (Strong Teeth, MaxFresh, Visible White), Palmolive", "Indian arm of Colgate-Palmolive (USA)."),
    "EMAMILTD": ("Makes Ayurvedic and personal care products: pain balms, cooling oils, creams and hair oils.",
              "Navratna oil and talc, Zandu Balm, Zandu Pancharishta, Zandu Kesari Jivan, BoroPlus, Kesh King, "
              "Mentho Plus, Fast Relief, Dermicool, Emami Smart & Handsome, The Man Company"),
    "JYOTHYLAB": ("Makes fabric whiteners, dishwash bars, detergents, soaps and mosquito coils.",
                  "Ujala, Exo, Pril, Henko, Mr. White, Margo, Maxo, Prill"),
    "PGHH": ("Makes sanitary pads and cold-relief rubs.", "Whisper, Vicks (VapoRub, cough drops)",
             "Indian arm of Procter & Gamble (USA)."),
    "GILLETTE": ("Makes shaving razors, blades and toothbrushes.", "Gillette, Oral-B, Venus",
                 "Part of Procter & Gamble (USA)."),
    "BAJAJCON": ("Makes hair oils.", "Bajaj Almond Drops, Bajaj Brahmi Amla, Nomarks"),
    "HONASA": ("Sells skincare and beauty products, mostly online.",
               "Mamaearth, The Derma Co, Aqualogica, Dr. Sheth's, BBlunt, Staze"),
    "ZYDUSWELL": ("Makes health drinks, sugar substitutes and personal care products.",
                  "Complan, Glucon-D, Sugar Free, Nycil, Everyuth, Nutralite"),
    "PATANJALI": ("Makes edible oils, soya chunks and packaged food.",
                  "Ruchi Gold, Nutrela soya chunks, Mahakosh, Patanjali foods (biscuits, ghee, noodles)",
                  "Formerly Ruchi Soya; now part of Baba Ramdev's Patanjali group."),
    "AWL": ("Sells cooking oil, atta, rice, pulses and soya.", "Fortune oil and atta, Kohinoor rice, Raag, Bullet",
            "Formerly Adani Wilmar."),
    "HATSUN": ("Sells milk, curd, ghee and ice creams in South India.", "Arun Icecreams, Arokya milk, Hatsun curd, "
               "Ibaco, Hap Daily"),
    "HERITGFOOD": ("Sells milk, curd, paneer, ghee and ice cream, mainly in South India.", "Heritage"),
    "DODLA": ("Sells milk and dairy products in South India.", "Dodla Dairy, Dodla curd and ghee"),
    "BIKAJI": ("Makes namkeen, bhujia, sweets and papad.", "Bikaji Bhujia, Bikaji namkeen, rasgulla"),
    "VBL": ("Bottles and sells PepsiCo soft drinks, juices and water in India and some African countries. It does "
            "not own the brands; it makes and distributes them for PepsiCo.",
            "Pepsi, 7UP, Mountain Dew, Mirinda, Slice, Tropicana, Sting energy drink, Aquafina, Gatorade",
            "India's biggest PepsiCo bottler."),
    "TATACHEM": ("Makes soda ash, salt and chemicals used in glass, detergents and medicines.", "Soda ash (main), "
                 "Tata Salt is made here but sold by Tata Consumer"),
    "ADANIENT": ("The Adani group's main company: runs airports, makes solar panels, mines coal and builds roads.",
                 "Mumbai, Ahmedabad and other airports; Adani Solar; Navi Mumbai airport"),
    "RELIANCE": ("India's largest company: oil refining, Jio mobile and broadband, and Reliance Retail stores.",
                 "Jio, JioCinema/JioHotstar, JioMart, Reliance Digital, Reliance Fresh/Smart Bazaar, Trends, Ajio, "
                 "Campa Cola, Reliance petrol pumps (Jio-bp)"),
    "JIOFIN": ("Reliance's finance arm: loans, payments, insurance broking and mutual funds.",
               "JioFinance app, Jio Payments Bank, Jio BlackRock mutual fund"),
    "KWIL": ("Makes and sells ice creams and frozen desserts.", "Kwality Wall's, Cornetto, Magnum, Feast, Max",
             "Split out of Hindustan Unilever in 2025."),
    "ICICIAMC": ("Runs mutual funds.", "ICICI Prudential Mutual Fund"),
    "HINDZINC": ("Mines zinc, lead and silver; one of the world's biggest zinc makers.", "Zinc, silver",
                 "Part of Vedanta group."),

    # ---------------- liquor and beverages
    "RADICO": ("Makes and sells liquor: whisky, vodka, rum, gin and brandy.",
               "Magic Moments vodka, 8PM whisky, 8PM Premium Black, Royal Ranthambore whisky, Rampur single malt, "
               "Jaisalmer gin, Contessa rum, After Dark, Spirit of Kashmyr, Sangam whisky"),
    "UNITDSPR": ("India's biggest liquor company (Diageo India): whisky, vodka, rum.",
                 "McDowell's No.1, Royal Challenge, Signature, Antiquity, Black Dog, Johnnie Walker, Black & White, "
                 "Smirnoff, Captain Morgan; owns RCB cricket team", "Part of Diageo (UK)."),
    "UBL": ("India's biggest beer maker.", "Kingfisher, Kingfisher Ultra, Heineken, Amstel",
            "Controlled by Heineken (Netherlands)."),
    "ABDL": ("Makes whisky and other liquor.", "Officer's Choice, Sterling Reserve, ICONiQ White"),
    "TI": ("Makes brandy and other liquor.", "Mansion House brandy, Courrier Napoleon, Imperial Blue (bought from Pernod "
           "Ricard in 2025)"),
    "SULA": ("India's biggest wine maker, with vineyards and a wine resort in Nashik.", "Sula, RASA, Dindori, "
             "The Source, Satori"),
    "GLOBUSSPR": ("Makes grain alcohol and liquor brands.", "Terai gin, Doodh Sagar, Governor's Reserve"),

    # ---------------- shopping, food delivery, internet
    "DMART": ("Runs DMart supermarkets selling groceries and household items at low prices.", "DMart, DMart Ready"),
    "TRENT": ("Tata group's clothing stores.", "Westside, Zudio, Star Bazaar, Samoh, Utsa"),
    "VMM": ("Runs value stores selling clothes and groceries in smaller towns.", "Vishal Mega Mart"),
    "VMART": ("Runs low-price clothing stores in smaller towns.", "V-Mart, Unlimited"),
    "ETERNAL": ("Food delivery and 10-minute grocery delivery apps.", "Zomato, Blinkit, District (movies & events), "
                "Hyperpure", "Was called Zomato Ltd until 2025."),
    "SWIGGY": ("Food delivery and quick grocery delivery apps.", "Swiggy, Instamart, Dineout, Swiggy Scenes"),
    "NYKAA": ("Online and offline store for beauty products and fashion.", "Nykaa, Nykaa Fashion, Kay Beauty, "
              "Dot & Key, Nykaa Man"),
    "INDIAMART": ("Online marketplace where businesses find suppliers.", "IndiaMART, Busy accounting software"),
    "POLICYBZR": ("Websites to compare and buy insurance and loans.", "Policybazaar, Paisabazaar"),
    "PAYTM": ("Payments app, UPI, QR codes and card machines for shops.", "Paytm, Paytm Soundbox"),
    "NAUKRI": ("Runs job, property and matrimony websites.", "Naukri.com, 99acres, Jeevansathi, Shiksha; owns a stake in "
               "Zomato (Eternal) and Policybazaar", "Company name: Info Edge (India)."),
    "FIRSTCRY": ("Sells baby and kids products online and in stores.", "FirstCry, BabyHug"),
    "LENSKART": ("Sells spectacles, sunglasses and contact lenses online and in its own stores.",
                 "Lenskart, John Jacobs, Vincent Chase, Owndays"),
    "MEESHO": ("Low-price online shopping app, popular in smaller towns.", "Meesho"),
    "URBANCO": ("App to book home services: cleaning, salons, repairs, AC service.", "Urban Company, Native water purifier"),
    "NAZARA": ("Mobile games and gaming / esports companies.", "Kiddopia, Animal Jam, Nodwin Gaming, Sportskeeda"),
    "IRCTC": ("Indian Railways' arm for online train tickets, train food and Rail Neer water.",
              "IRCTC app/website, Rail Neer, Bharat Gaurav tourist trains, tejas trains"),
    "GROWW": ("Online app to buy shares and mutual funds.", "Groww"),
    "ANGELONE": ("Online stock broker app.", "Angel One"),

    # ---------------- restaurants and hotels
    "JUBLFOOD": ("Runs pizza and fast food chains in India.", "Domino's Pizza, Popeyes, Dunkin', Hong's Kitchen",
                 "Holds the India franchise; the brands belong to foreign owners."),
    "DEVYANI": ("Runs fast food chains in India.", "KFC, Pizza Hut, Costa Coffee, Biryani by Kilo",
                "Franchise partner of Yum! Brands."),
    "SAPPHIRE": ("Runs fast food chains in South/West India and Sri Lanka.", "KFC, Pizza Hut",
                 "Franchise partner of Yum! Brands."),
    "WESTLIFE": ("Runs McDonald's restaurants in West and South India.", "McDonald's"),
    "RBA": ("Runs Burger King restaurants in India.", "Burger King, BK Café"),
    "INDHOTEL": ("Tata group's hotels.", "Taj, Vivanta, SeleQtions, Ginger, Qmin, Taj SATS flight catering"),
    "EIHOTEL": ("Runs luxury hotels.", "The Oberoi, Trident"),
    "LEMONTREE": ("Runs mid-priced hotels.", "Lemon Tree, Red Fox, Keys"),
    "CHALET": ("Owns big hotels and offices in Mumbai, Hyderabad, Bengaluru.", "JW Marriott, Westin, Four Points "
               "hotels (owned by Chalet, run by Marriott)"),
    "PVRINOX": ("India's biggest cinema chain.", "PVR, INOX, Cinepolis is a rival"),
    "WONDERLA": ("Runs amusement and water parks.", "Wonderla parks in Kochi, Bengaluru, Hyderabad, Bhubaneswar, Chennai"),

    # ---------------- fashion, footwear, jewellery, lifestyle
    "TITAN": ("Tata group company selling jewellery, watches and eyewear.",
              "Tanishq, Mia, Zoya, CaratLane, Titan watches, Fastrack, Sonata, Titan Eye+, Taneira sarees, Skinn perfume"),
    "KALYANKJIL": ("Jewellery stores selling gold and diamond jewellery.", "Kalyan Jewellers, Candere"),
    "SENCO": ("Jewellery stores, mainly in East India.", "Senco Gold & Diamonds, Everlite"),
    "PCJEWELLER": ("Jewellery stores.", "PC Jeweller"),
    "THANGAMAYL": ("Jewellery stores in Tamil Nadu.", "Thangamayil"),
    "PAGEIND": ("Makes innerwear and swimwear under licence.", "Jockey, Speedo"),
    "VEDL": ("Mines and makes zinc, aluminium, copper, iron ore, and produces oil (Cairn).", "Vedanta, Hindustan Zinc, "
             "BALCO, Cairn Oil & Gas", "Anil Agarwal's group."),
    "BATAINDIA": ("Sells shoes and sandals through its own stores.", "Bata, Hush Puppies, Power, North Star, Scholl"),
    "RELAXO": ("Makes low and mid-price slippers, sandals and shoes.", "Sparx, Flite, Bahamas, Relaxo"),
    "METROBRAND": ("Footwear stores.", "Metro, Mochi, Walkway, Crocs and Skechers stores"),
    "CAMPUS": ("Makes sports shoes.", "Campus"),
    "ABFRL": ("Clothing stores and fashion brands (Aditya Birla group).", "Pantaloons, Style Up, W, Aurelia, Jaypore, "
              "Tasva, Sabyasachi (stake)", "Louis Philippe, Van Heusen, Allen Solly and Peter England moved to "
              "Aditya Birla Lifestyle Brands in 2025."),
    "ABLBL": ("Sells branded men's and women's clothing.", "Louis Philippe, Van Heusen, Allen Solly, Peter England, "
              "American Eagle, Reebok (India)"),
    "ARVINDFASN": ("Sells branded clothing under licence and its own brands.", "U.S. Polo Assn., Arrow, Flying Machine, "
                   "Tommy Hilfiger and Calvin Klein (India JV)"),
    "ARVIND": ("Makes denim and shirting fabric and garments for global brands.", "Arvind fabrics"),
    "RAYMOND": ("Raymond group: real estate in Thane plus engineering parts.", "Raymond Realty",
                "The suiting and clothing brands are now in Raymond Lifestyle."),
    "RAYMONDLSL": ("Makes suiting fabric and branded clothing.", "Raymond, Park Avenue, ColorPlus, Parx, "
                   "Raymond Ready to Wear, Ethnix"),
    "MANYAVAR": ("Wedding and festive wear stores.", "Manyavar, Mohey, Twamev, Mebaz", "Company name: Vedant Fashions."),
    "GOCOLORS": ("Sells women's leggings and bottom wear.", "Go Colors"),
    "KPRMILL": ("Makes yarn, fabric and garments; also sugar and ethanol.", "FASO innerwear"),
    "WELSPUNLIV": ("Makes towels, bedsheets and rugs for big global stores.", "Welspun, Spaces, Christy"),
    "VIPIND": ("Makes suitcases, bags and backpacks.", "VIP, Skybags, Carlton, Aristocrat, Caprese, Alfa"),
    "SAFARI": ("Makes suitcases and backpacks.", "Safari, Genie, Magnum"),

    # ---------------- paints, home, building
    "ASIANPAINT": ("India's largest paint company; also kitchen and bath fittings.",
                   "Asian Paints Royale, Apex, Tractor Emulsion, Apcolite, Ace, SmartCare; Sleek kitchens, Ess Ess bath"),
    "BERGEPAINT": ("Makes house paints.", "Berger Silk, WeatherCoat, Easy Clean, Bison"),
    "KANSAINER": ("Makes house paints and car paints.", "Nerolac Impressions, Excel, Beauty"),
    "INDIGOPNTS": ("Makes house paints.", "Indigo Paints"),
    "PIDILITIND": ("Makes glues, sealants and waterproofing products.", "Fevicol, Fevikwik, Fevistik, M-Seal, "
                   "Dr. Fixit, Araldite, Fevicryl, Roff"),
    "HAVELLS": ("Makes wires, switches, fans, lights, ACs and kitchen appliances.", "Havells, Lloyd ACs and TVs, "
                "Crabtree switches, Standard, Reo"),
    "CROMPTON": ("Makes fans, lights, water heaters, pumps and kitchen appliances.", "Crompton, Butterfly mixers and stoves"),
    "VOLTAS": ("Tata group's AC, cooler and fridge maker.", "Voltas ACs, Voltas Beko fridges and washing machines"),
    "BLUESTARCO": ("Makes ACs, water purifiers and commercial cooling.", "Blue Star"),
    "WHIRLPOOL": ("Makes fridges, washing machines and ACs.", "Whirlpool", "Indian arm of Whirlpool (USA)."),
    "BAJAJELEC": ("Makes fans, lights, kitchen appliances and water heaters.", "Bajaj, Morphy Richards, Nirlep"),
    "TTKPRESTIG": ("Makes pressure cookers, cookware and kitchen appliances.", "Prestige, Judge, Ultrafresh kitchens"),
    "HAWKINCOOK": ("Makes pressure cookers and cookware.", "Hawkins, Futura, Contura"),
    "VGUARD": ("Makes stabilizers, wires, fans, water heaters and kitchen appliances.", "V-Guard, Sunflame, Simon switches"),
    "SYMPHONY": ("Makes air coolers.", "Symphony"),
    "ORIENTELEC": ("Makes fans, lights and appliances.", "Orient Electric"),
    "POLYCAB": ("India's biggest maker of electric wires and cables; also fans and lights.", "Polycab"),
    "FINCABLES": ("Makes electric wires and cables.", "Finolex Cables"),
    "KEI": ("Makes electric wires and power cables.", "KEI"),
    "ASTRAL": ("Makes plastic pipes for water and plumbing; also glues and paints.", "Astral pipes, Resinova, Gem Paints"),
    "SUPREMEIND": ("Makes plastic pipes, furniture and packaging.", "Supreme pipes, Supreme chairs"),
    "PRINCEPIPE": ("Makes plastic pipes and bathware.", "Prince Pipes, Trubore, Aquel"),
    "FINPIPE": ("Makes PVC pipes for farms and homes.", "Finolex Pipes"),
    "APLAPOLLO": ("India's biggest maker of steel pipes and tubes used in buildings.", "APL Apollo"),
    "KAJARIACER": ("India's biggest tile maker.", "Kajaria tiles, Kerovit bathware"),
    "SOMANYCERA": ("Makes floor and wall tiles and bathware.", "Somany"),
    "CERA": ("Makes bathroom fittings: toilets, wash basins, taps.", "Cera, Senator"),
    "CENTURYPLY": ("Makes plywood, laminates and boards.", "CenturyPly, Sainik, CenturyLaminates"),
    "GREENPLY": ("Makes plywood.", "Greenply, Ecotec"),
    "GREENLAM": ("Makes laminates for furniture.", "Greenlam"),
    "SHANKARA": ("Makes steel pipes, roofing sheets and steel strips used in buildings.",
                 "", "Its building-materials shops (the old Shankara Buildpro stores) were split out into Shankara "
                 "Buildpro Ltd, listed in January 2026."),
    "BUILDPRO": ("A big shop for building and home-improvement material. It does not make these products; it "
                 "buys them from well-known makers and sells them to people building or repairing homes and to "
                 "contractors, through its own showrooms (mainly in South and West India).",
                 "Sells steel pipes and TMT bars, roofing sheets, cement, tiles, sanitaryware, taps, plumbing and "
                 "electrical items, paints from popular brands",
                 "Split out of Shankara Building Products and listed in January 2026."),
    "ULTRACEMCO": ("India's biggest cement company.", "UltraTech Cement, UltraTech Building Solutions", "Aditya Birla group."),
    "AMBUJACEM": ("Makes cement.", "Ambuja Cement, ACC, Sanghi, Penna (all Adani group)"),
    "ACC": ("Makes cement and ready-mix concrete.", "ACC Gold, ACC Suraksha", "Adani group (via Ambuja)."),
    "SHREECEM": ("Makes cement.", "Shree Jung Rodhak, Bangur, Rockstrong"),
    "DALBHARAT": ("Makes cement.", "Dalmia Cement, Konark"),
    "JKCEMENT": ("Makes grey and white cement and wall putty.", "JK Cement, JK White, JK WallMaxX"),
    "RAMCOCEM": ("Makes cement, mainly in South India.", "Ramco Supergrade"),

    # ---------------- cars, bikes, tyres
    "MARUTI": ("India's biggest car maker.", "Alto, WagonR, Swift, Dzire, Baleno, Brezza, Ertiga, Fronx, Grand Vitara, "
               "e Vitara", "Controlled by Suzuki (Japan)."),
    "M&M": ("Makes SUVs, tractors and electric cars.", "Scorpio, Thar, XUV700, XUV 3XO, Bolero, BE 6, XEV 9e; Mahindra "
            "and Swaraj tractors"),
    "TMPV": ("Tata Motors' car business: Tata cars and Jaguar Land Rover.", "Nexon, Punch, Tiago, Altroz, Harrier, Safari, "
             "Curvv; Jaguar, Range Rover, Defender", "Tata Motors was split in two in 2025; trucks and buses went to "
             "Tata Motors (TMCV)."),
    "TMCV": ("Tata's trucks and buses business.", "Tata trucks, Tata Ace, Tata buses"),
    "HYUNDAI": ("Makes cars in India.", "Creta, Venue, i20, Verna, Exter, Alcazar, Aura", "Indian arm of Hyundai (Korea)."),
    "BAJAJ-AUTO": ("Makes motorcycles, scooters and auto-rickshaws.", "Pulsar, Platina, Dominar, Avenger, Chetak electric "
                   "scooter, Bajaj RE auto; KTM and Triumph bikes in India"),
    "HEROMOTOCO": ("India's biggest motorcycle maker.", "Splendor, HF Deluxe, Passion, Glamour, Xtreme, Destini, Vida "
                   "electric, Harley-Davidson X440 (with Harley)"),
    "TVSMOTOR": ("Makes motorcycles and scooters.", "Apache, Jupiter, Ntorq, Raider, XL100, iQube electric, Norton"),
    "EICHERMOT": ("Makes Royal Enfield bikes, and Eicher trucks and buses.", "Royal Enfield Classic 350, Bullet, Hunter, "
                  "Himalayan, Meteor; Eicher trucks; Volvo buses in India (JV)"),
    "ASHOKLEY": ("Makes trucks and buses.", "Ashok Leyland trucks and buses, Dost, Bada Dost", "Hinduja group."),
    "OLAELEC": ("Makes electric scooters.", "Ola S1, Roadster electric bike"),
    "ATHERENERG": ("Makes electric scooters.", "Ather 450, Ather Rizta"),
    "ESCORTS": ("Makes tractors and construction machines.", "Farmtrac, Powertrac, Kubota tractors"),
    "FORCEMOT": ("Makes vans, buses and engines.", "Force Traveller, Gurkha, Urbania; engines for Mercedes and BMW"),
    "MRF": ("India's biggest tyre maker.", "MRF tyres; MRF also sponsors cricket bats"),
    "APOLLOTYRE": ("Makes tyres.", "Apollo, Vredestein"),
    "CEATLTD": ("Makes tyres.", "CEAT"),
    "JKTYRE": ("Makes tyres.", "JK Tyre"),
    "EXIDEIND": ("Makes batteries for cars, bikes and inverters.", "Exide"),
    "ARE&M": ("Makes car, bike and inverter batteries.", "Amaron, PowerZone"),
    "MOTHERSON": ("Makes car parts: mirrors, bumpers, wiring for car makers worldwide.", "Supplies Maruti, Hyundai, "
                  "Volkswagen, Mercedes and others"),
    "BOSCHLTD": ("Makes car parts, power tools and home appliances.", "Bosch", "Indian arm of Bosch (Germany)."),

    # ---------------- banks and finance
    "HDFCBANK": ("India's biggest private bank: savings accounts, loans, credit cards.", "HDFC Bank, PayZapp; owns HDFC "
                 "Life, HDFC AMC (mutual funds), HDFC Ergo"),
    "ICICIBANK": ("Large private bank: accounts, loans, cards.", "ICICI Bank, iMobile; owns ICICI Prudential Life, "
                  "ICICI Lombard, ICICI Securities, ICICI Pru AMC"),
    "SBIN": ("India's biggest bank, owned by the government.", "State Bank of India, YONO app; owns SBI Card, SBI Life, "
             "SBI General, SBI Mutual Fund"),
    "KOTAKBANK": ("Private bank with broking, insurance and mutual funds.", "Kotak 811, Kotak Securities, Kotak Mutual Fund"),
    "AXISBANK": ("Large private bank.", "Axis Bank, Axis Mutual Fund, Axis Max Life (stake)"),
    "INDUSINDBK": ("Private bank, big in vehicle loans.", "IndusInd Bank", "Hinduja group."),
    "BANKBARODA": ("Government-owned bank.", "Bank of Baroda, bob World app"),
    "PNB": ("Government-owned bank.", "Punjab National Bank"),
    "CANBK": ("Government-owned bank.", "Canara Bank"),
    "UNIONBANK": ("Government-owned bank.", "Union Bank of India"),
    "IDFCFIRSTB": ("Private bank.", "IDFC FIRST Bank"),
    "FEDERALBNK": ("Private bank from Kerala.", "Federal Bank"),
    "YESBANK": ("Private bank.", "Yes Bank"),
    "AUBANK": ("Small finance bank, now a universal bank candidate.", "AU Small Finance Bank"),
    "BANDHANBNK": ("Bank that grew from small loans to women in villages.", "Bandhan Bank"),
    "BAJFINANCE": ("Gives consumer loans for phones, TVs and appliances (No Cost EMI), and personal, home and business loans.",
                   "Bajaj Finserv EMI card, Bajaj Finserv app, Bajaj Housing Finance"),
    "BAJAJFINSV": ("Holding company of Bajaj group's finance and insurance businesses.", "Bajaj Finance, Bajaj General "
                   "Insurance, Bajaj Life Insurance, Bajaj Finserv mutual fund"),
    "SHRIRAMFIN": ("Gives loans for used trucks, vehicles and small businesses.", "Shriram Finance"),
    "CHOLAFIN": ("Gives vehicle, home and business loans.", "Chola", "Murugappa group."),
    "MUTHOOTFIN": ("Gives gold loans (loans against your gold jewellery).", "Muthoot Finance"),
    "MANAPPURAM": ("Gives gold loans.", "Manappuram Finance"),
    "LICI": ("India's biggest life insurance company, owned by the government.", "LIC policies (Jeevan Anand, Jeevan "
             "Labh, etc.)"),
    "SBILIFE": ("Life insurance.", "SBI Life"),
    "HDFCLIFE": ("Life insurance.", "HDFC Life"),
    "ICICIPRULI": ("Life insurance.", "ICICI Prudential Life"),
    "ICICIGI": ("Car, health and home insurance.", "ICICI Lombard"),
    "STARHEALTH": ("Health insurance.", "Star Health"),
    "GODIGIT": ("Car and health insurance sold online.", "Digit Insurance"),
    "NIVABUPA": ("Health insurance.", "Niva Bupa"),
    "HDFCAMC": ("Runs mutual funds.", "HDFC Mutual Fund"),
    "NAM-INDIA": ("Runs mutual funds.", "Nippon India Mutual Fund"),
    "BSE": ("Runs the Bombay Stock Exchange, where shares and options trade.", "BSE, Sensex, BSE StAR MF"),
    "MCX": ("Runs India's commodity exchange (gold, silver, crude oil trading).", "MCX"),
    "CDSL": ("Holds shares in electronic form (demat) for investors.", "CDSL, easi/easiest"),
    "NSDL": ("Holds shares in electronic form (demat) for investors.", "NSDL"),
    "CAMS": ("Back-office record keeper for mutual funds.", "CAMS, MFCentral"),
    "IRFC": ("Borrows money and lends it to Indian Railways to buy trains and wagons.", "Indian Railway Finance Corporation"),
    "RECLTD": ("Government lender to power companies.", "REC"),
    "PFC": ("Government lender to power companies.", "Power Finance Corporation"),

    # ---------------- IT and telecom
    "TCS": ("India's biggest IT company: builds and runs software and computer systems for banks and big firms worldwide.",
            "Tata Consultancy Services, TCS iON (exam platform)", "Tata group."),
    "INFY": ("Large IT company doing software work for big foreign clients.", "Infosys, Finacle banking software"),
    "WIPRO": ("IT company doing software work for big foreign clients.", "Wipro",
              "The soaps and consumer business (Santoor) is a separate unlisted company."),
    "HCLTECH": ("IT company doing software work and its own software products.", "HCLTech, HCLSoftware"),
    "TECHM": ("IT company, big in telecom clients.", "Tech Mahindra", "Mahindra group."),
    "LTIM": ("IT company doing software work for big foreign clients.", "LTIMindtree", "L&T group."),
    "BHARTIARTL": ("India's second-biggest mobile network; also broadband and DTH.", "Airtel, Airtel Xstream, "
                   "Airtel Payments Bank, Airtel Africa"),
    "IDEA": ("Mobile network.", "Vi (Vodafone Idea)"),
    "INDUSTOWER": ("Owns mobile towers and rents them to Airtel, Vi and Jio.", "Indus Towers"),
    "REDINGTON": ("A big distributor (wholesaler) of phones, laptops and IT products. It buys from brands and "
                  "supplies to shops and resellers across India, Middle East and Africa.",
                  "Distributes Apple iPhones/MacBooks/iPads, HP, Dell, Lenovo, Samsung, Microsoft and more"),
    "DIXON": ("Makes phones, TVs, washing machines and lighting for other brands (contract manufacturer).",
              "Makes for Samsung, Xiaomi, Motorola, Google and others; you won't see 'Dixon' on the product"),
    "AMBER": ("Makes ACs and AC parts for brands that sell them.", "Makes for Voltas, Daikin, LG and others"),
    "KAYNES": ("Makes electronic circuit boards and systems for cars, rail, defence and industry.", ""),

    # ---------------- energy, oil, power
    "ONGC": ("Government company that finds and produces crude oil and gas.", "ONGC; owns HPCL and ONGC Videsh"),
    "IOC": ("Refines crude oil and runs petrol pumps and cooking gas supply.", "Indian Oil petrol pumps, Indane gas, Servo oil"),
    "BPCL": ("Refines crude oil and runs petrol pumps and cooking gas supply.", "Bharat Petroleum pumps, Bharatgas, MAK oil"),
    "HINDPETRO": ("Refines crude oil and runs petrol pumps and cooking gas supply.", "HP petrol pumps, HP Gas"),
    "GAIL": ("Transports and sells natural gas through pipelines.", "GAIL"),
    "IGL": ("Supplies CNG for vehicles and piped gas to homes in Delhi-NCR.", "IGL CNG"),
    "MGL": ("Supplies CNG and piped gas in Mumbai.", "MGL"),
    "CASTROLIND": ("Makes engine oil for cars and bikes.", "Castrol GTX, Activ, Edge, Magnatec"),
    "GULFOILLUB": ("Makes engine oil.", "Gulf"),
    "COALINDIA": ("World's biggest coal miner, owned by the government.", "Coal for power plants"),
    "NTPC": ("India's biggest electricity producer, government-owned.", "NTPC, NTPC Green"),
    "POWERGRID": ("Runs the high-voltage power lines that carry electricity across India.", "Power Grid"),
    "TATAPOWER": ("Generates and supplies electricity; also rooftop solar and EV chargers.", "Tata Power, Tata Power "
                  "Solar, EZ Charge"),
    "ADANIPOWER": ("Generates electricity, mainly from coal.", "Adani Power"),
    "ADANIGREEN": ("Generates solar and wind power.", "Adani Green Energy"),
    "ADANIPORTS": ("India's biggest port operator.", "Mundra port and 15+ other ports"),
    "JSWENERGY": ("Generates electricity from thermal, hydro, wind and solar.", "JSW Energy"),
    "SUZLON": ("Makes and installs wind turbines.", "Suzlon"),
    "WAAREEENER": ("Makes solar panels.", "Waaree"),
    "PREMIERENE": ("Makes solar panels and cells.", "Premier Energies"),

    # ---------------- metals, mining
    "TATASTEEL": ("Makes steel.", "Tata Tiscon rebars, Tata Shaktee roofing, Tata Structura, Tata Wiron"),
    "JSWSTEEL": ("India's biggest steel maker.", "JSW Neosteel, JSW Colouron+, JSW Radiance"),
    "SAIL": ("Government steel maker.", "SAIL TMT"),
    "JINDALSTEL": ("Makes steel.", "Jindal Panther TMT"),
    "HINDALCO": ("Makes aluminium and copper; its Novelis unit makes cans for Coca-Cola, Pepsi and beer.",
                 "Hindalco, Novelis, Eternia windows", "Aditya Birla group."),
    "NATIONALUM": ("Government aluminium maker.", "NALCO"),
    "NMDC": ("India's biggest iron ore miner, government-owned.", "Iron ore"),

    # ---------------- pharma and health
    "SUNPHARMA": ("India's biggest medicine maker; sells in India and the US.", "Revital, Volini, Abzorb, Suncros"),
    "CIPLA": ("Makes medicines, inhalers for asthma, and consumer health products.", "Nicotex, Omnigel, Cipladine, "
              "Asthalin inhalers"),
    "DRREDDY": ("Makes medicines for India and the world.", "Dr. Reddy's, Nicotinell"),
    "MANKIND": ("Makes medicines and consumer products.", "Manforce, Prega News, Unwanted-72, Gas-O-Fast, AcneStar, "
                "Health OK"),
    "TORNTPHARM": ("Makes medicines.", "Shelcal, Unienzyme, Chymoral"),
    "ALKEM": ("Makes medicines.", "Pan-D, Clavam, Taxim-O"),
    "ABBOTINDIA": ("Makes medicines.", "Digene, Thyronorm, Duphalac, Cremaffin", "Indian arm of Abbott (USA)."),
    "LUPIN": ("Makes medicines for India and the US.", "Lupin, Softovac"),
    "BIOCON": ("Makes insulin and biotech medicines (biosimilars).", "Biocon"),
    "DIVISLAB": ("Makes ingredients (APIs) that other drug companies use to make tablets.", "Supplies global drug makers"),
    "ZYDUSLIFE": ("Makes medicines; owns most of Zydus Wellness.", "Zydus"),
    "APOLLOHOSP": ("India's biggest hospital chain, plus pharmacies.", "Apollo Hospitals, Apollo Pharmacy, Apollo 24|7"),
    "MAXHEALTH": ("Runs hospitals.", "Max Hospitals"),
    "FORTIS": ("Runs hospitals.", "Fortis Hospitals; Agilus diagnostics"),
    "NH": ("Runs low-cost heart and multispeciality hospitals.", "Narayana Health"),
    "MEDANTA": ("Runs hospitals.", "Medanta"),
    "KIMS": ("Runs hospitals, mainly in Andhra Pradesh and Telangana.", "KIMS Hospitals"),
    "LALPATHLAB": ("Runs pathology labs (blood tests).", "Dr Lal PathLabs"),
    "METROPOLIS": ("Runs pathology labs.", "Metropolis"),

    # ---------------- airlines, travel, media
    "INDIGO": ("India's biggest airline.", "IndiGo", "Company name: InterGlobe Aviation."),
    "ZEEL": ("TV channels and a streaming app.", "Zee TV, Zee Telugu, Zee Cinema, Zee5"),
    "SUNTV": ("TV channels and a streaming app, strong in South India.", "Sun TV, Gemini TV, Sun NXT; owns Sunrisers "
              "Hyderabad (IPL)"),
    "SAREGAMA": ("Owns old and new film music; also makes films.", "Saregama, Carvaan music player, Yoodlee Films"),
    "TIPSMUSIC": ("Owns film music rights.", "Tips Music"),

    # ---------------- builders, defence, railways, capital goods
    "LT": ("India's biggest construction and engineering company: builds metros, roads, plants, defence equipment.",
           "Larsen & Toubro; owns LTIMindtree, L&T Finance"),
    "DLF": ("India's biggest real estate developer: homes, offices and malls.", "DLF, DLF Cyber City, Mall of India"),
    "GODREJPROP": ("Builds homes and apartments.", "Godrej Properties"),
    "LODHA": ("Builds homes, mainly in Mumbai and Pune.", "Lodha", "Company name: Macrotech Developers."),
    "PRESTIGE": ("Builds homes, offices and malls, mainly in Bengaluru.", "Prestige"),
    "PHOENIXLTD": ("Owns big shopping malls.", "Phoenix Marketcity, Palladium, Phoenix Mall of Asia"),
    "HAL": ("Government company that makes fighter jets and helicopters.", "Tejas, Dhruv, Prachand helicopters"),
    "BEL": ("Government company that makes radars and defence electronics.", "Akash missile system electronics, EVMs"),
    "MAZDOCK": ("Builds warships and submarines.", "Mazagon Dock"),
    "COCHINSHIP": ("Builds and repairs ships.", "Built INS Vikrant aircraft carrier"),
    "BDL": ("Makes missiles.", "Akash, Astra missiles"),
    "SIEMENS": ("Makes electrical and automation equipment for factories, rail and power.", "Siemens",
                "Indian arm of Siemens (Germany)."),
    "ABB": ("Makes electrical and automation equipment.", "ABB", "Indian arm of ABB (Switzerland)."),
    "BHEL": ("Government company that makes power plant equipment.", "BHEL"),
    "CUMMINSIND": ("Makes engines and generators.", "Cummins DG sets"),
    "RVNL": ("Government company that builds railway lines and projects.", "Rail Vikas Nigam"),
    "TITAGARH": ("Makes railway wagons, metro coaches and Vande Bharat trains.", "Titagarh"),
    "BEML": ("Makes mining machines and metro coaches.", "BEML"),
    "UPL": ("Makes crop protection chemicals (pesticides) and seeds.", "UPL, Advanta seeds"),
    "PIIND": ("Makes crop protection chemicals.", "PI Industries"),
    "COROMANDEL": ("Makes fertilisers and pesticides.", "Gromor, Paramfos", "Murugappa group."),
    "CHAMBLFERT": ("Makes urea and fertilisers.", "Uttam"),
    "RALLIS": ("Tata group's pesticides and seeds company.", "Rallis, Taqat, Dhaan seeds"),
    "BALRAMCHIN": ("Makes sugar, ethanol and power.", "Balrampur sugar"),
}

# industry (Yahoo Finance names, as used in the app) -> a plain line about what such companies do
INDUSTRY_PLAIN = {
    "Aerospace & Defense": "makes defence equipment, aircraft parts or weapons systems, mostly for the armed forces",
    "Agricultural Inputs": "makes things farmers buy: fertilisers, pesticides or seeds",
    "Medical Distribution": "buys medicines and medical supplies in bulk and delivers them to chemists and hospitals",
    "Paper & Paper Products": "makes paper, packaging board or paper products",
    "Tools & Accessories": "makes hand tools, cutting tools or small parts used in factories and homes",
    "Airlines": "runs passenger flights",
    "Airports & Air Services": "runs airports or airport services",
    "Aluminum": "makes aluminium metal and products",
    "Apparel Manufacturing": "makes clothes, often for other brands and exporters",
    "Apparel Retail": "runs clothing stores",
    "Asset Management": "manages people's money in mutual funds or investment schemes",
    "Auto Manufacturers": "makes cars, bikes, trucks or tractors",
    "Auto Parts": "makes parts that go into cars, bikes and trucks, and sells them to vehicle makers",
    "Banks - Regional": "is a bank: takes deposits and gives loans",
    "Beverages - Non-Alcoholic": "makes soft drinks, juices, tea, coffee or packaged water",
    "Beverages - Wineries & Distilleries": "makes liquor (whisky, rum, vodka, beer or wine) or industrial alcohol",
    "Biotechnology": "makes medicines or products using biology and lab research",
    "Broadcasting": "runs TV channels or radio",
    "Building Materials": "makes cement, tiles, glass or other building material",
    "Building Products & Equipment": "makes things used in houses and buildings, like pipes, plywood, sanitaryware or doors",
    "Capital Markets": "works in the share market: broking, exchanges or investment services",
    "Chemicals": "makes chemicals used by other industries",
    "Communication Equipment": "makes telecom and networking equipment",
    "Computer Hardware": "makes computers or computer parts",
    "Confectioners": "makes sweets, chocolates or snacks",
    "Conglomerates": "runs many different businesses under one group",
    "Consumer Electronics": "makes TVs, phones, ACs or other electronics for homes",
    "Copper": "makes copper metal and products",
    "Credit Services": "gives loans (NBFC): to people, vehicles, homes or small businesses",
    "Department Stores": "runs big retail stores",
    "Diagnostics & Research": "runs testing labs (blood tests, scans) or research services",
    "Discount Stores": "runs low-price supermarkets",
    "Drug Manufacturers - General": "makes medicines",
    "Drug Manufacturers - Specialty & Generic": "makes medicines, often cheaper copies (generics) of old brand-name drugs, "
                                                 "sold in India and abroad",
    "Education & Training Services": "runs schools, coaching or training courses",
    "Electrical Equipment & Parts": "makes electrical equipment like cables, transformers, motors or switches",
    "Electronic Components": "makes electronic parts and circuit boards",
    "Electronic Gaming & Multimedia": "makes games or digital entertainment",
    "Electronics & Computer Distribution": "is a wholesaler: buys phones, laptops and IT products from brands and supplies "
                                           "them to shops",
    "Engineering & Construction": "builds roads, bridges, buildings, plants or other projects",
    "Entertainment": "makes films or music, or runs cinemas",
    "Farm & Heavy Construction Machinery": "makes tractors, earth movers or heavy machines",
    "Farm Products": "grows, processes or trades farm produce like rice, tea, sugar or edible oil",
    "Financial Conglomerates": "runs several finance businesses (loans, insurance, investments) together",
    "Financial Data & Stock Exchanges": "runs a stock exchange or depository, or sells market data",
    "Footwear & Accessories": "makes or sells shoes, bags and accessories",
    "Furnishings, Fixtures & Appliances": "makes home appliances, furniture or kitchen products",
    "Health Information Services": "provides health technology or medical data services",
    "Household & Personal Products": "makes everyday products like soap, shampoo, detergent, toothpaste or creams",
    "Industrial Distribution": "is a trader/distributor of industrial goods",
    "Information Technology Services": "does IT work: builds and runs software and computer systems for other companies, "
                                       "many of them abroad",
    "Infrastructure Operations": "runs infrastructure like toll roads, ports or towers",
    "Insurance - Diversified": "sells insurance (car, health, home and more)",
    "Insurance - Life": "sells life insurance",
    "Insurance Brokers": "helps people compare and buy insurance",
    "Integrated Freight & Logistics": "moves goods by road, rail, sea or air, and runs warehouses",
    "Internet Content & Information": "runs websites or apps",
    "Internet Retail": "sells products online",
    "Lodging": "runs hotels",
    "Luxury Goods": "makes or sells jewellery, watches or premium items",
    "Marine Shipping": "runs cargo ships",
    "Medical Care Facilities": "runs hospitals or clinics",
    "Medical Instruments & Supplies": "makes medical devices and hospital supplies",
    "Metal Fabrication": "makes metal parts and structures",
    "Mortgage Finance": "gives home loans",
    "Oil & Gas E&P": "finds and produces crude oil and natural gas",
    "Oil & Gas Equipment & Services": "provides equipment and services to oil and gas companies",
    "Oil & Gas Integrated": "produces, refines and sells oil and gas",
    "Oil & Gas Refining & Marketing": "refines crude oil into petrol, diesel and LPG and sells them",
    "Other Industrial Metals & Mining": "mines or makes metals like iron ore, zinc or manganese",
    "Other Precious Metals & Mining": "deals in gold, silver or other precious metals",
    "Packaged Foods": "makes packaged food like biscuits, snacks, atta, oil, dairy or ready-to-eat items",
    "Packaging & Containers": "makes packaging: boxes, bottles, films or cans",
    "Publishing": "publishes newspapers, magazines or books",
    "Railroads": "works for railways: builds lines, makes coaches/wagons or runs rail services",
    "Real Estate - Development": "builds and sells homes, offices or malls",
    "Real Estate - Diversified": "owns, builds and rents properties",
    "Real Estate Services": "provides property services",
    "Resorts & Casinos": "runs resorts, amusement parks or gaming",
    "Restaurants": "runs restaurants or fast food chains",
    "Software - Application": "makes software products or apps used by businesses",
    "Software - Infrastructure": "makes software that runs computer systems, networks or security",
    "Solar": "makes solar panels or builds solar power plants",
    "Specialty Business Services": "provides services to other businesses",
    "Specialty Chemicals": "makes special chemicals used in medicines, paints, farming, plastics and more",
    "Specialty Industrial Machinery": "makes machines and equipment used in factories and projects",
    "Staffing & Employment Services": "provides staff and hiring services to companies",
    "Steel": "makes steel or steel products",
    "Telecom Services": "runs mobile, internet or broadband networks",
    "Textile Manufacturing": "makes yarn, fabric or textiles",
    "Thermal Coal": "mines coal",
    "Tobacco": "makes cigarettes or tobacco products",
    "Travel Services": "sells travel bookings or tour services",
    "Trucking": "runs trucks to move goods",
    "Utilities - Independent Power Producers": "generates and sells electricity",
    "Utilities - Regulated Electric": "generates, carries or distributes electricity",
    "Utilities - Regulated Gas": "supplies natural gas, CNG or piped gas",
    "Utilities - Renewable": "generates power from solar, wind or water",
    "Waste Management": "collects, recycles or treats waste",
}

# heavy business words -> everyday words (applied to the company's own description)
_PLAIN = [
    (r"\bis (?:primarily |mainly |principally )?engaged in (?:the )?(?:business of )?", "mainly does: "),
    (r"\bare (?:primarily |mainly )?engaged in (?:the )?(?:business of )?", "mainly do: "),
    (r"\bengaged in (?:the )?(?:business of )?", "doing "),
    (r"\bmanufactur(?:e|es|ing) and market(?:s|ing)?(?: of)?\b", "making and selling"),
    (r"\bmanufacturer of\b", "maker of"),
    (r"\bmanufactur(?:es|e)\b", "makes"),
    (r"\bmanufacturing\b", "making"),
    (r"\bretail(?:ing)? of\b", "selling (through shops) of"),
    (r"\bretailing\b", "selling through shops"),
    (r"\bFMCG\b", "everyday household products (FMCG)"),
    (r"\bfast[- ]moving consumer goods\b", "everyday household products"),
    (r"\bB2B\b", "selling to other businesses (B2B)"),
    (r"\bB2C\b", "selling directly to people (B2C)"),
    (r"\bAPIs?\b", "medicine ingredients (APIs)"),
    (r"\bformulations\b", "finished medicines (formulations)"),
    (r"\bNBFC\b", "loan company (NBFC)"),
    (r"\bEPC\b", "build-and-deliver project (EPC)"),
    (r"\bOEMs?\b", "vehicle/equipment makers (OEMs)"),
    (r"\bhome improvement\b", "home repair and renovation"),
    (r"\bdiversified\b", "spread across many businesses"),
    (r"\bconglomerate\b", "group of many businesses"),
    (r"\bvertically integrated\b", "does every step itself"),
    (r"\bsubsidiar(?:y|ies)\b", "group company"),
]


def plain_text(text: str, max_sent: int = 2) -> str:
    """The company's own description, shortened and with business jargon swapped for everyday words."""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s or s.lower() == "nan":
        return ""
    s = re.sub(r"^(Incorporated|Established|Founded|Set up)( in)?( the year)? \d{4},?\s*", "", s, flags=re.I)
    for pat, rep in _PLAIN:
        s = re.sub(pat, rep, s, flags=re.I)
    s = re.sub(r"\s*\((?:[A-Z]{2,6})\)", "", s)                           # drop "(XYZ)" abbreviations of the name
    sents = re.split(r"(?<=[a-z0-9\)])\.\s+(?=[A-Z])", s)
    out = ". ".join(x.strip().rstrip(".") for x in sents[:max_sent] if x.strip())
    out = out[0].upper() + out[1:] if out else out
    return out + "." if out else ""


_BRAND_LINE = re.compile(r"brand|portfolio|product(?:s)? (?:mix|portfolio)|key products|flagship", re.I)


def brands_from_points(points: str | list[str]) -> str:
    """Pull the brand / product-portfolio line out of screener.in 'Key Points'."""
    raw = points if isinstance(points, list) else [str(points or "")]
    items = [x for r in raw for x in re.split(r"\n+|(?<=[.\]])\s+(?=[A-Z][A-Za-z &/\-]{2,30}:)", str(r))]
    for it in items:
        it = re.sub(r"\s*\[\d+\]", "", re.sub(r"\s+", " ", it)).strip()
        if _BRAND_LINE.search(it[:80]) and len(it) > 20:
            it = re.sub(r"^[^:]{2,40}:\s*", "", it)
            return it if len(it) <= 320 else it[:319].rsplit(" ", 1)[0] + "…"
    return ""


def explain(symbol: str, name: str = "", sector: str | None = None, industry: str | None = None,
            brief: str | None = None, key_points: str | list[str] | None = None) -> dict:
    """{'what', 'brands', 'note', 'source'}: what the company does in simple words, for anyone searching it."""
    sym = str(symbol or "").upper().split(".")[0]
    nm = (name or sym).replace(" Limited", "").replace(" Ltd.", "").replace(" Ltd", "").strip()
    if sym in KNOWN:
        k = KNOWN[sym]
        return {"what": k[0], "brands": k[1] if len(k) > 1 else "", "note": k[2] if len(k) > 2 else "",
                "source": "known"}
    ind_line = INDUSTRY_PLAIN.get(str(industry or ""), "")
    what = f"{nm} {ind_line}." if ind_line else ""
    detail = plain_text(brief)
    brands = brands_from_points(key_points) if key_points else ""
    if not what and not detail:
        return {}
    return {"what": what or detail, "brands": brands, "note": detail if what else "", "source": "auto"}
