"""Hand-maintained grouping of provider stops into the locations users type.

ALP names stops by city (from its route URLs). Ferizy names them by port. A location
groups the stops of one city or island, so ``ORIGIN=Lombok`` reaches ALP's ``Lombok``
(Gili Mas) as well as Ferizy's Lembar, Peltra Lembar and Kayangan.

Any provider stop not listed here becomes a location under its own name, so every route
in ``routes.json`` stays reachable. Typing a port name (e.g. ``Padang Bai``) selects
just that port, not the whole location.
"""

from __future__ import annotations

# location -> {provider: [stop names exactly as in routes.json]}
GROUPS: dict[str, dict[str, list[str]]] = {
    "Banyuwangi": {"alp": ["Banyuwangi"], "ferizy": ["Tanjung Wangi"]},
    "Lombok": {"alp": ["Lombok"], "ferizy": ["Lembar", "Peltra Lembar", "Kayangan"]},
    "Bali": {"ferizy": ["Padang Bai", "Celukan Bawang"]},
    "Surabaya": {"alp": ["Surabaya"], "ferizy": ["Ujung"]},
    "Madura": {"ferizy": ["Kamal", "Kalianget"]},
    "Sumbawa": {"ferizy": ["Pototano", "Sape"]},
    "Makassar": {"alp": ["Makassar"]},
    "Bitung": {"alp": ["Bitung"], "ferizy": ["Bitung"]},
    "Ternate": {"alp": ["Ternate"], "ferizy": ["Bastiong", "Ternate"]},
    "Sofifi": {"alp": ["Sofifi"], "ferizy": ["Sofifi"]},
    "Cilegon": {"alp": ["Cilegon"]},
    "Lampung": {"alp": ["Lampung"]},
    "Ambon": {"ferizy": ["Galala", "Hunimua"]},
    "Batam": {"ferizy": ["Telaga Punggur"]},
    "Bintan": {"ferizy": ["Tanjung Uban"]},
    "Bangka": {"ferizy": ["Tanjung Kalian"]},
    "Palembang": {"ferizy": ["Tanjung Api Api"]},
    "Banda Aceh": {"ferizy": ["Ulee Lheue"]},
    "Sabang": {"ferizy": ["Balohan"]},
    "Pontianak": {"ferizy": ["Dwikora Pontianak"]},
    "Situbondo": {"ferizy": ["Jangkar"]},
    "Nias": {"ferizy": ["Gunungsitoli"]},
    "Samosir": {"ferizy": ["Ambarita"]},
    "Toba": {"ferizy": ["Ajibata"]},
    "Selayar": {"ferizy": ["Pamatata"]},
    "Bulukumba": {"ferizy": ["Bira"]},
}
