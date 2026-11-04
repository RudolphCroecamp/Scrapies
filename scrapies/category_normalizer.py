import re
from unidecode import unidecode

CANONICAL_TAXONOMY = {
    'Food Cupboard': [
        'food cupboard', 'pantry', 'canned', 'rice', 'pasta', 'pastas', 'baking', 'flour', 'flours', 
        'sauce', 'sauces', 'condiments', 'spices', 'oil', 'oils', 'sugar', 'sugars', 'beans', 'soup', 
        'soups', 'cereal', 'cereals', 'porridge', 'jam', 'jams', 'honey', 'spreads', 'grains', 'legumes', 
        'atchar', 'pickle', 'relish', 'biscuit', 'biscuits', 'cracker', 'crackers', 'rusk', 'rusks', 
        'sweeteners', 'vinegar', 'vinegars', 'bread crumbs', 'meal kits', 'gravy', 'gravies', 'stocks', 
        'cans', 'tins', 'pour over', 'dried fruits', 'marinade', 'marinades', 'olive oil', 'cooking oil', 
        'salt', 'pepper', 'curry', 'marmalade', 'couscous', 'cook in', 'custard', 'custards', 'popcorn'
    ],
    'Milk, Dairy & Eggs': [
        'milk', 'dairy', 'eggs', 'cheese', 'butter', 'margarine', 'yogurt', 'yoghurts', 'cream', 'creams', 
        'cottage cheese', 'feta', 'dairy snacks', 'drinking yoghurts', 'milk alternatives', 'custard', 'uht'
    ],
    'Fresh Fruit & Vegetables': [
        'fruit', 'fruits', 'vegetable', 'vegetables', 'fresh fruit', 'produce', 'berries', 'bananas', 
        'apples', 'pears', 'citrus', 'tomatoes', 'potatoes', 'carrots', 'herbs', 'garlic', 'ginger', 
        'mushrooms', 'salad', 'salads', 'spinach', 'kale', 'onions', 'peppers', 'grapes', 'mango', 
        'exotic fruit', 'dates', 'figs', 'avocados', 'butternut', 'pumpkin', 'squash', 'marrows', 
        'brinjals', 'celery', 'leeks', 'broccoli', 'cauliflower', 'peaches', 'nectarines', 'apricots'
    ],
    'Fresh Meat, Poultry & Seafood': [
        'meat', 'poultry', 'seafood', 'beef', 'chicken', 'pork', 'lamb', 'braai', 'mince', 'steak', 
        'bacon', 'viennas', 'sausages', 'fish', 'prawns', 'salmon', 'mussels', 'liver', 'offal', 
        'venison', 'russians', 'frankfurters', 'polonies'
    ],
    'Beverages': [
        'beverages', 'soft drinks', 'juices', 'water', 'waters', 'energy drinks', 'sports drinks', 
        'cordials', 'squash', 'squashes', 'soda', 'flavoured water', 'concentrates', 'powdered drinks'
    ],
    'Coffee, Tea & Hot Drinks': [
        'coffee', 'coffees', 'tea', 'teas', 'hot drinks', 'cocoa', 'hot chocolate', 'creamer', 
        'rooibos', 'iced tea', 'iced teas', 'iced coff'
    ],
    'Chocolates, Chips & Snacks': [
        'chocolates', 'chocolate', 'chips', 'snacks', 'sweets', 'candy', 'biltong', 'droewors', 'nuts', 
        'popcorn', 'pretzels', 'crispbreads', 'rice cakes', 'gums', 'jellies', 'mints', 'lozenges', 
        'chewing gum', 'lollipops', 'nougat', 'toffees', 'marshmallows', 'liquourice', 'slabs', 'chews'
    ],
    'Frozen Food': [
        'frozen', 'ice cream', 'frozen vegetables', 'frozen meals', 'frozen pizza', 'frozen chips', 
        'frozen meat', 'frozen poultry', 'frozen fish', 'frozen desserts', 'frozen pies', 'frozen burgers', 
        'pizza', 'pizzas'
    ],
    'Bakery': [
        'bakery', 'bread', 'scones', 'muffins', 'croissants', 'rolls', 'wraps', 'bagels', 'cakes', 
        'tarts', 'cupcakes', 'confectionary'
    ],
    'Ready Meals & Desserts': [
        'ready meals', 'heat and eat', 'prepared meals', 'desserts', 'puddings', 'quiches', 'subs', 
        'sandwiches', 'food to go', 'pies', 'ready to cook'
    ],
    'Deli & Party': [
        'deli', 'charcuterie', 'antipasto', 'meze', 'dips', 'pate', 'olives', 'pickles', 'polonies', 
        'cold meats', 'ham', 'hummus', 'entertaining'
    ],
    'Baby': [
        'baby', 'nappies', 'infant', 'maternity', 'mom', 'teethers', 'strollers', 'car seats', 'baby food', 
        'formula', 'baby oil', 'baby soap', 'changing', 'ante natal', 'breastfeeding', 'soothers', 
        'sippers', 'toddler', 'bouncers', 'swings', 'walkers', 'bottles', 'teats', 'sterilising', 'nursing'
    ],
    'Personal Care & Hygiene': [
        'personal care', 'hygiene', 'hair care', 'body care', 'skincare', 'shampoo', 'conditioner', 
        'soap', 'deodorant', 'dental', 'bath'
    ],
    'Health & Wellness': [
        'health & wellness', 'health', 'wellness', 'supplements', 'vitamins', 'protein', 'energy bars', 
        'diet', 'nutrition'
    ],
    'Household & Cleaning': [
        'household', 'cleaning', 'dishwash', 'laundry', 'bleach', 'disinfectants', 'air fresheners', 
        'paper plates', 'foil', 'plastic bags', 'dustbins', 'mops', 'brooms', 'drain cleaner', 
        'polish', 'polishers', 'scourers', 'steel wool', 'buckets', 'shoe polish', 'washing powder', 
        'detergent', 'detergents', 'carpet', 'window', 'oven', 'fabric softener', 'softeners', 'drain'
    ],
    'Pet Care': [
        'pet care', 'dog food', 'cat food', 'pet', 'grooming', 'bird', 'fowl'
    ],
    'Liquor Store': [
        'liquor', 'wine', 'bubbly', 'beer', 'cider', 'spirits', 'whiskey', 'whisky', 'vodka', 'gin', 
        'rum', 'brandy', 'liqueur'
    ],
    'Home & Appliances': [
        'home & appliances', 'homeware', 'appliances', 'kitchen', 'tools', 'gadgets', 'tableware'
    ],
    'Outdoor & DIY': [
        'outdoor', 'diy', 'hardware', 'electrical', 'lighting', 'batteries', 'pest control'
    ],
    'Stationery & Office': [
        'stationery', 'office', 'office equipment', 'toys', 'games'
    ]
}

def normalize_category(raw_category):
    """
    Standardizes raw category strings (breadcrumbs or flat names)
    into a canonical tuple: (Main_Category, Sub_Category)
    """
    if not raw_category or not str(raw_category).strip() or str(raw_category).lower() == 'none':
        return 'Food Cupboard', 'General'

    raw_clean = unidecode(str(raw_category)).strip()

    # Case 1: Breadcrumb Trail (e.g. "All Products > Food Cupboard > Biscuits")
    if '>' in raw_clean:
        parts = [p.strip() for p in raw_clean.split('>')]
        if parts[0].lower() == 'all products':
            parts = parts[1:]

        if not parts:
            return 'Food Cupboard', 'General'

        l1_raw = parts[0]
        l2_raw = parts[1] if len(parts) > 1 else parts[0]

        # Match against canonical taxonomy
        for main_cat, keywords in CANONICAL_TAXONOMY.items():
            if any(re.search(rf'\b{re.escape(kw)}\b', l1_raw.lower()) for kw in keywords):
                return main_cat, l2_raw.title()

        return l1_raw.title(), l2_raw.title()

    # Case 2: Flat category name (e.g. "Frozen Vegetables")
    lower_raw = raw_clean.lower()
    for main_cat, keywords in CANONICAL_TAXONOMY.items():
        if any(re.search(rf'\b{re.escape(kw)}\b', lower_raw) for kw in keywords):
            return main_cat, raw_clean.title()

    return 'Food Cupboard', raw_clean.title()