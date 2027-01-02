"""Venues whose point was checked by hand, for the map.

geocode.py finds most places on its own: by street address first, by name
second. What is listed here is what it cannot find (OpenStreetMap has never
heard of the name and no listing gives a street) or what it once found in the
wrong place. On 2 Jan 2027 the Palais Nikaïa was pinned eight kilometres from
the Palais Nikaïa, and OcéaNice sat in the middle of Nice instead of the port.

Each point comes from the venue's own page on nice.fr, cotedazurfrance.fr or
explorenicecotedazur.com, or from Overture Maps / OpenStreetMap where the name
and the town both agree. Nothing here is a guess: a venue nobody could confirm
is left to the town centre, which the map marks as approximate.

A venue that moves house has to be changed here, because this list wins.
"""
from __future__ import annotations

from typing import Optional

from .venues import key

_POINTS: dict[str, dict[tuple[str, ...], tuple[float, float]]] = {
    "Nice": {
        ("OcéaNice Centre de Congrès", "OcéaNice", "OcéaNice Centre des Congrès",
         "Centre de Congrès OcéaNice", "Palais des Congrès OcéaNice",
         "Rooftop du Palais des Congrès OcéaNice"): (43.69349, 7.284365),
        ("Palais Nikaïa",): (43.678722, 7.199919),
        ("Théâtre National de Nice - La Cuisine",): (43.676588, 7.199784),
        ("Cinémathèque de Nice",): (43.70096, 7.281078),
        ("Le Dix-Huit",): (43.703712, 7.275641),
        ("Café-théâtre le Bouff'Scène", "Le Bouff'Scène"): (43.706009, 7.282762),
        ("L'Entre-Pont",): (43.716545, 7.284306),
        ("Archives - Palais de Marbre", "Palais de Marbre"): (43.687862, 7.234576),
        ("Bibliothèque de Cimiez", "Salle Grappelli", "Espace Grappelli",
         "Centre AnimaNice Cimiez"): (43.725407, 7.270745),
        ("Bibliothèque Les Moulins - Alain Lefeuvre",): (43.672998, 7.208729),
        ("Bibliothèque Ariane - Léonard de Vinci",): (43.737764, 7.297086),
        ("Salle Lou Mesclun", "La Maioun dóu Rai"): (43.727924, 7.255467),
        ("Salle Black Box",): (43.723402, 7.289845),
        ("L'énergie du souffle",): (43.707363, 7.259715),
        ("Théâtre de la Semeuse",): (43.696625, 7.278165),
        ("Auditorium Joseph Kosma - Conservatoire", "Auditorium Joseph Kosma"): (43.725513, 7.272582),
        ("Théâtre de la Tour", "Centre AnimaNice Gorbella"): (43.72366, 7.255994),
        ("L'Artistique - Centre d'Arts et de Culture & Espace Ferrero",
         "L'Artistique - Centre d'Arts et de Culture", "L'Artistique"): (43.701307, 7.270701),
        ("LAEP - l'Ile des enfants",): (43.703553, 7.265726),
        ("L'Office Municipal Niçois des Seniors",): (43.701448, 7.276134),
        ("Galerie Lou Babazouk 1 - Loge",): (43.697853, 7.27732),
        ("Galerie Lou Babazouk 2 - Bunico",): (43.69781, 7.277034),
        ("Galerie Lou Babazouk 3 - Angleterre",): (43.703602, 7.264761),
        ("Le Quartier du Poulpe",): (43.713482, 7.258944),
        ("Frigo 16",): (43.716549, 7.284307),
        ("Partie Est du cours Saleya",): (43.695431, 7.276819),
        ("The One - Coffee Shop, Bar Tapas & Lounge in Nice",): (43.701475, 7.273122),
        ("La Crypte",): (43.700417, 7.278703),
        ("Lycée hôtelier Jeanne et Paul Augier",): (43.668373, 7.21158),
        ("Bobar Comedy Club",): (43.696877, 7.276852),
        ("La Chapa",): (43.695206, 7.274491),
        ("Palais des Rois Sardes",): (43.696402, 7.27509),
        ("Kind and Co",): (43.701523, 7.276457),
        ("Malongo Atelier Barista",): (43.708874, 7.26083),
        ("Centre de Supervision Urbain",): (43.710501, 7.261865),
        ("Immeuble Palladium",): (43.702921, 7.255544),
        ("Maison du don",): (43.702957, 7.271705),
        ("Gare des Chemins de fer de Provence",): (43.709284, 7.259745),
        ("Musée départemental des arts asiatiques",): (43.667988, 7.216029),
        ("Cinéma Megarama Vauban",): (43.709583, 7.2874),
        ("Offjazz",): (43.699657, 7.282318),
        ("Théâtre Magica",): (43.699585, 7.278369),
        ("Sundesk",): (43.667269, 7.210881),
        ("Plage du Centenaire",): (43.694616, 7.267206),
        ("Hôtel Le Negresco", "Le Negresco"): (43.69471, 7.258003),
        ("Anantara Plaza Nice Hotel",): (43.696705, 7.268176),
        ("Centre Bahá'í",): (43.698837, 7.264761),
        ("Centre AnimaNice Fabron",): (43.687721, 7.212227),
        ("Jardin Albert 1er et Place Masséna",): (43.696133, 7.268287),
        ("Maison des Associations 12ter Pl. Garibaldi",
         "Maison des Associations Garibaldi"): (43.701094, 7.280788),
        ("Place Saint-Roch",): (43.712488, 7.29197),
        ("Nice Port", "Port de Nice"): (43.69673, 7.286119),
        ("IUT Nice Côte d'Azur",): (43.687237, 7.227919),
        ("Fleur de Vie",): (43.699631, 7.271515),
        ("Observatoire de la Côte d'Azur",): (43.727453, 7.299116),
        ("UFR de Médecine - salles ED 6-7-8", "Faculté de Médecine"): (43.725582, 7.281194),
        ("UFR Droit", "Faculté de Droit"): (43.695234, 7.245644),
    },
    "Cannes": {
        ("Théâtre Croisette",): (43.550036, 7.025333),
        ("Archives municipales de Cannes, espace Calmette",): (43.557047, 7.02133),
        ("Archives municipales de Cannes, Villa Montrose",): (43.562725, 7.02667),
        ("Gare Croisette, Pop Up culturel dans la Gare Maritime de Cannes",
         "Gare Maritime"): (43.55127, 7.016159),
        ("Palais des Festivals Hall méditerranée",): (43.550964, 7.018353),
        ("Plage du Palais des Festivals",): (43.550219, 7.021879),
        ("Théâtre de la Licorne",): (43.549232, 6.981344),
        ("Echo Fine Arts",): (43.552454, 7.010819),
        ("Charlys Wine Bar, Cannes Kate & Charly",): (43.551643, 7.010353),
        ("V and B Cannes - Cave et Bar",): (43.550085, 6.970585),
        ("Barracuda Cannes",): (43.550999, 7.023657),
    },
    "Antibes": {
        ("La Fourmilière",): (43.579821, 7.123202),
        ("Ilot Espace Croix Rouge, salle A", "Ilot Espace Croix Rouge"): (43.595774, 7.090848),
        ("Espace du fort carré",): (43.585182, 7.12093),
        ("Plage Du Ponteil",): (43.573603, 7.125178),
    },
    "Auron": {
        ("Patinoire",): (44.225101, 6.931733),
        ("Cinéma le riounet",): (44.226559, 6.931735),
        ("Station d'Auron", "Centre de la station"): (44.225262, 6.931798),
    },
    "Beaulieu-sur-Mer": {
        ("Jardin de l'Olivaie rue Jean Bracco", "Jardin de l'Olivaie"): (43.710091, 7.334316),
        ("Villa Kérylos",): (43.703302, 7.333873),
        ("Tennis Club de Beaulieu",): (43.705097, 7.331464),
    },
    "Biot": {
        ("Avina Hlc", "Keller Williams Hlc"): (43.622997, 7.06912),
    },
    "Cagnes-sur-Mer": {
        ("Château Musée Grimaldi", "Château-Musée Grimaldi et Musée du Bijou Contemporain"):
            (43.667051, 7.145488),
        ("Musée du Bijou Contemporain - Espace Solidor",): (43.667566, 7.145986),
        ("Centre commercial Shopping Promenade Riviera",): (43.665258, 7.127924),
        ("Hippodrome de la Côte d'Azur",): (43.654503, 7.151255),
    },
    "Cap-d'Ail": {
        ("Musée Villa les Camélias", "Villa Les Camélias"): (43.720631, 7.397854),
    },
    "Carros": {
        ("Espace Jacques Prévert", "Forum Jacques Prévert"): (43.772497, 7.191598),
    },
    "Colomars": {("Auberge du Rédier",): (43.765892, 7.224555)},
    "Drap": {("Espace Jean Ferrat", "Salle Jean Ferrat"): (43.753511, 7.320692)},
    "Gilette": {("Musée Lou Ferouil",): (43.841242, 7.18593)},
    "Grasse": {
        ("Palais des Congrès, Salle des Galas", "Palais des Congrès"): (43.657541, 6.920843),
        ("Le Cube Receptions",): (43.62632, 6.9378),
    },
    "Isola 2000": {
        ("Scène du Front de Neige", "Front de Neige"): (44.184118, 7.158914),
        ("Boardercross",): (44.177942, 7.151466),
        ("Office de Tourisme Nice Côte d'Azur - Bureau de la Station d'Isola 2000",):
            (44.185034, 7.160155),
    },
    "La Colmiane": {
        ("Soun Dal Pra St Dalmas", "Soun Dal Pra"): (44.068987, 7.208307),
        ("Station de Ski",): (44.07118, 7.222988),
    },
    "Le Broc": {
        ("Salle des Arts d'Azur", "Complexe les Arts d'Azur", "Complexe les Arts d'Azur – Le Broc"):
            (43.808451, 7.168724),
    },
    "Le Rouret": {("Théâtre Municipal du Rouret",): (43.675177, 7.006667)},
    "Levens": {
        ("Auditorium Joseph Raybaud",): (43.858866, 7.225643),
        ("La Galerie du Portal",): (43.859655, 7.225545),
    },
    "Menton": {
        ("Salon Pays-Bas Palais de l'Europe", "Salon de Grande Bretagne"): (43.77438, 7.497775),
        ("Mail du bastion et parvis du musée jean-cocteau",): (43.774786, 7.50846),
    },
    "Monaco": {
        ("Nouveau Musée National de Monaco · Villa Paloma", "Villa Paloma"): (43.733543, 7.413977),
        ("Salle d'Exposition du Quai Antoine Ier",): (43.732611, 7.423906),
    },
    "Pégomas": {
        ("Salle Mistral", 'Salle des Fêtes "Mistral"'): (43.593781, 6.926105),
    },
    "Roquebillière": {
        ("Place de la Mairie", "Place Corniglion Molinier",
         "Place de la Mairie Place Corniglion Molinier",
         "Place de la Mairie Place du Général Corniglion Molinier"): (44.012646, 7.30795),
        ("Plan d'eau de Roquebillière",): (44.013735, 7.310504),
    },
    "Saint-Étienne-de-Tinée": {("Place de l'église",): (44.255821, 6.925771)},
    "Saint-Jean-Cap-Ferrat": {
        ("Salle Charlie Chaplin",): (43.688236, 7.335024),
        ("Espace Namouna",): (43.691389, 7.332994),
        ("Théâtre sur la Mer", "Espace Les Néréides"): (43.689657, 7.33333),
        ("Jardin de la Paix",): (43.686575, 7.339578),
    },
    "Saint-Laurent-du-Var": {
        ("Salle Ferrière",): (43.675325, 7.192025),
        ("Monkey's",): (43.656773, 7.181908),
        ("Centre commercial CAP3000", "CAP3000"): (43.657925, 7.195907),
    },
    "Saint-Martin-Vésubie": {
        ("Parc Alpha",): (44.112848, 7.295691),
        ("Vesubià Mountain Park",): (44.072025, 7.252714),
    },
    "Tourrette-Levens": {("Mairie de Tourrette-Levens",): (43.787096, 7.276113)},
    "Valbonne": {("Salle Sainte Hélène",): (43.641088, 7.035586)},
    "Valdeblore": {
        ("Médiathèque de Valdeblore", "Salle du Clôt",
         "Médiathèque de Valdeblore Salle du Clôt La Bolline"): (44.070052, 7.167621),
        ("Soun Dal Pra St Dalmas", "Soun Dal Pra"): (44.068987, 7.208307),
        ("Église Ste Croix",): (44.066719, 7.203317),
        ("Chapelle Saint Roch Saint Dalmas",): (44.068943, 7.203269),
        ("La Roche",): (44.070202, 7.175395),
        ("Piscine de Valdeblore La Bolline", "Piscine de La Bolline La Bolline"):
            (44.070578, 7.167952),
    },
    "Vence": {
        ("Musée de Vence",): (43.722929, 7.112624),
        ("Chapelle des Pénitents Blancs",): (43.723116, 7.109648),
    },
    "Villefranche-sur-Mer": {
        ("Port de la Santé",): (43.702948, 7.31236),
        ("Plage des Marinieres",): (43.703468, 7.320029),
        ("IMEV - Bâtiment d'Hébergement Jules Barrois",): (43.694967, 7.306619),
    },
    "Villeneuve-Loubet": {("Salle Joseph Donon",): (43.645603, 7.056258)},
}

POINTS: dict[tuple[str, str], tuple[float, float]] = {
    (key(name, town), town.lower()): point
    for town, rows in _POINTS.items() for names, point in rows.items() for name in names
}


def point(venue: Optional[str], town: Optional[str]) -> Optional[tuple[float, float]]:
    """The checked point of a venue, or None."""
    return POINTS.get((key(venue, town), town.lower())) if venue and town else None
