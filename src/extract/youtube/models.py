"""
Top-selling headphone brands and models to collect YouTube review data for.

Each entry defines the brand, model name, and the YouTube search query that best
surfaces dedicated review videos (not ads or unboxings mixed in).
"""

HEADPHONE_CATALOG: list[dict] = [
    # Sony
    {"brand": "Sony", "model": "WH-1000XM5", "search_query": "Sony WH-1000XM5 review"},
    {"brand": "Sony", "model": "WH-1000XM4", "search_query": "Sony WH-1000XM4 review"},
    {"brand": "Sony", "model": "WF-1000XM5", "search_query": "Sony WF-1000XM5 review"},
    # Bose
    {"brand": "Bose", "model": "QuietComfort 45", "search_query": "Bose QuietComfort 45 review"},
    {"brand": "Bose", "model": "QuietComfort Ultra", "search_query": "Bose QuietComfort Ultra headphones review"},
    {"brand": "Bose", "model": "QuietComfort Earbuds 2", "search_query": "Bose QuietComfort Earbuds 2 review"},
    # Apple
    {"brand": "Apple", "model": "AirPods Pro 2", "search_query": "AirPods Pro 2 review"},
    {"brand": "Apple", "model": "AirPods Max", "search_query": "AirPods Max review"},
    # Beats
    {"brand": "Beats", "model": "Studio Pro", "search_query": "Beats Studio Pro review"},
    {"brand": "Beats", "model": "Solo 4", "search_query": "Beats Solo 4 review"},
    {"brand": "Beats", "model": "Fit Pro", "search_query": "Beats Fit Pro review"},
    # Sennheiser
    {"brand": "Sennheiser", "model": "Momentum 4 Wireless", "search_query": "Sennheiser Momentum 4 Wireless review"},
    {"brand": "Sennheiser", "model": "HD 660S2", "search_query": "Sennheiser HD 660S2 review"},
    # Jabra
    {"brand": "Jabra", "model": "Evolve2 85", "search_query": "Jabra Evolve2 85 review"},
    {"brand": "Jabra", "model": "Elite 10", "search_query": "Jabra Elite 10 review"},
    # Samsung
    {"brand": "Samsung", "model": "Galaxy Buds2 Pro", "search_query": "Samsung Galaxy Buds2 Pro review"},
    # Anker Soundcore
    {"brand": "Anker", "model": "Soundcore Q45", "search_query": "Anker Soundcore Q45 review"},
    {"brand": "Anker", "model": "Soundcore Space Q45", "search_query": "Anker Soundcore Space Q45 review"},
    # Audio-Technica
    {"brand": "Audio-Technica", "model": "ATH-M50xBT2", "search_query": "Audio-Technica ATH-M50xBT2 review"},
    # JBL
    {"brand": "JBL", "model": "Live 770NC", "search_query": "JBL Live 770NC review"},
]
