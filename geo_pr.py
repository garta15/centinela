"""Ubicación aproximada de noticias para el globo (beta).
Busca en el título/resumen un pueblo de PR, un barrio conocido, un estado de EE. UU. o un país;
si no encuentra nada, usa la ubicación del noticiero que la publicó."""
import re, unicodedata, zlib

def _n(t):
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()

MUNICIPIOS = {
 "Adjuntas": (18.163, -66.722), "Aguada": (18.380, -67.188), "Aguadilla": (18.427, -67.154), "Aguas Buenas": (18.257, -66.103),
 "Aibonito": (18.140, -66.266), "Añasco": (18.283, -67.140), "Arecibo": (18.472, -66.716), "Arroyo": (17.966, -66.061),
 "Barceloneta": (18.451, -66.539), "Barranquitas": (18.186, -66.306), "Bayamón": (18.398, -66.156), "Cabo Rojo": (18.087, -67.146),
 "Caguas": (18.234, -66.039), "Camuy": (18.484, -66.845), "Canóvanas": (18.379, -65.901), "Carolina": (18.381, -65.957),
 "Cataño": (18.441, -66.118), "Cayey": (18.112, -66.166), "Ceiba": (18.264, -65.648), "Ciales": (18.336, -66.469),
 "Cidra": (18.176, -66.161), "Coamo": (18.080, -66.358), "Comerío": (18.218, -66.226), "Corozal": (18.341, -66.317),
 "Culebra": (18.303, -65.301), "Dorado": (18.459, -66.268), "Fajardo": (18.326, -65.653), "Guánica": (17.972, -66.908),
 "Guayama": (17.984, -66.114), "Guayanilla": (18.019, -66.792), "Guaynabo": (18.357, -66.111), "Gurabo": (18.254, -65.973),
 "Hatillo": (18.486, -66.825), "Hormigueros": (18.140, -67.127), "Humacao": (18.150, -65.827), "Isabela": (18.501, -67.024),
 "Jayuya": (18.219, -66.592), "Juana Díaz": (18.052, -66.507), "Juncos": (18.228, -65.921), "Lajas": (18.050, -67.059),
 "Lares": (18.295, -66.878), "Las Marías": (18.251, -66.992), "Las Piedras": (18.183, -65.866), "Loíza": (18.431, -65.880),
 "Luquillo": (18.373, -65.717), "Manatí": (18.428, -66.492), "Maricao": (18.181, -66.980), "Maunabo": (18.007, -65.899),
 "Mayagüez": (18.201, -67.140), "Moca": (18.395, -67.113), "Morovis": (18.326, -66.407), "Naguabo": (18.212, -65.735),
 "Naranjito": (18.301, -66.245), "Orocovis": (18.227, -66.391), "Patillas": (18.006, -66.016), "Peñuelas": (18.056, -66.722),
 "Ponce": (18.011, -66.614), "Quebradillas": (18.474, -66.939), "Rincón": (18.340, -67.250), "Río Grande": (18.380, -65.831),
 "Sabana Grande": (18.078, -66.961), "Salinas": (17.977, -66.298), "San Germán": (18.083, -67.045), "San Juan": (18.466, -66.106),
 "San Lorenzo": (18.190, -65.961), "San Sebastián": (18.337, -66.990), "Santa Isabel": (17.966, -66.405), "Toa Alta": (18.388, -66.248),
 "Toa Baja": (18.444, -66.255), "Trujillo Alto": (18.355, -66.007), "Utuado": (18.265, -66.700), "Vega Alta": (18.412, -66.331),
 "Vega Baja": (18.444, -66.387), "Vieques": (18.126, -65.440), "Villalba": (18.127, -66.492), "Yabucoa": (18.050, -65.879),
 "Yauco": (18.035, -66.850),
}   # Florida (PR) se omite: casi siempre la noticia habla del estado de Florida
BARRIOS = {"Río Piedras": "San Juan", "Santurce": "San Juan", "Hato Rey": "San Juan", "Condado": "San Juan", "Viejo San Juan": "San Juan",
           "Old San Juan": "San Juan", "Puerta de Tierra": "San Juan", "Isla Verde": "Carolina", "Levittown": "Toa Baja",
           "Roosevelt Roads": "Ceiba", "Punta Salinas": "Toa Baja", "Muñiz": "Carolina", "Costa Sur": "Guayanilla",
           "Aguirre": "Salinas", "Palo Seco": "Toa Baja", "Fort Buchanan": "Guaynabo", "Ramey": "Aguadilla", "Camp Santiago": "Salinas"}
ESTADOS = {
 "Alabama": (32.8, -86.8), "Alaska": (64.0, -150.0), "Arizona": (34.3, -111.7), "Arkansas": (34.9, -92.4), "California": (37.2, -119.5),
 "Colorado": (39.0, -105.5), "Connecticut": (41.6, -72.7), "Delaware": (39.0, -75.5), "Florida": (28.6, -82.4), "Georgia": (32.7, -83.4),
 "Hawaii": (20.8, -156.3), "Idaho": (44.4, -114.6), "Illinois": (40.0, -89.2), "Indiana": (39.9, -86.3), "Iowa": (42.1, -93.5),
 "Kansas": (38.5, -98.4), "Kentucky": (37.5, -85.3), "Louisiana": (31.1, -92.0), "Maine": (45.4, -69.2), "Maryland": (39.0, -76.8),
 "Massachusetts": (42.3, -71.8), "Michigan": (44.3, -85.4), "Minnesota": (46.3, -94.3), "Mississippi": (32.7, -89.7), "Missouri": (38.4, -92.5),
 "Montana": (47.0, -109.6), "Nebraska": (41.5, -99.8), "Nevada": (39.3, -116.6), "New Hampshire": (43.7, -71.6), "New Jersey": (40.2, -74.7),
 "New Mexico": (34.4, -106.1), "New York": (42.9, -75.5), "Nueva York": (40.71, -74.0), "North Carolina": (35.6, -79.4), "North Dakota": (47.5, -100.5),
 "Ohio": (40.3, -82.8), "Oklahoma": (35.6, -97.5), "Oregon": (43.9, -120.6), "Pennsylvania": (40.9, -77.8), "Pensilvania": (40.9, -77.8),
 "Rhode Island": (41.7, -71.5), "South Carolina": (33.9, -80.9), "South Dakota": (44.4, -100.2), "Tennessee": (35.9, -86.4), "Texas": (31.5, -99.3),
 "Utah": (39.3, -111.7), "Vermont": (44.1, -72.7), "Virginia": (37.5, -78.9), "Washington": (38.9, -77.04), "Wisconsin": (44.6, -89.9),
 "Wyoming": (43.0, -107.6), "Carolina del Norte": (35.6, -79.4), "Carolina del Sur": (33.9, -80.9), "Nuevo México": (34.4, -106.1),
 "Nueva Jersey": (40.2, -74.7), "Washington D.C.": (38.9, -77.04), "Pentagon": (38.87, -77.06), "Pentágono": (38.87, -77.06),
 "Casa Blanca": (38.9, -77.04), "White House": (38.9, -77.04), "Miami": (25.77, -80.19), "Orlando": (28.54, -81.38),
}
PAISES = {
 "Venezuela": (10.5, -66.9), "Cuba": (23.1, -82.4), "Haití": (18.6, -72.3), "Haiti": (18.6, -72.3), "República Dominicana": (18.5, -69.9),
 "Dominican Republic": (18.5, -69.9), "Jamaica": (18.0, -76.8), "México": (19.4, -99.1), "Mexico": (19.4, -99.1), "Colombia": (4.7, -74.1),
 "Panamá": (9.0, -79.5), "Panama": (9.0, -79.5), "Nicaragua": (12.1, -86.3), "Guatemala": (14.6, -90.5), "Honduras": (14.1, -87.2),
 "Islas Vírgenes": (18.34, -64.93), "Virgin Islands": (18.34, -64.93), "St. Thomas": (18.34, -64.93), "St. Croix": (17.73, -64.75),
 "Irán": (35.7, 51.4), "Iran": (35.7, 51.4), "Israel": (31.8, 35.2), "Gaza": (31.5, 34.45), "Líbano": (33.9, 35.5), "Lebanon": (33.9, 35.5),
 "Siria": (33.5, 36.3), "Syria": (33.5, 36.3), "Irak": (33.3, 44.4), "Iraq": (33.3, 44.4), "Yemen": (15.4, 44.2), "Mar Rojo": (20.0, 38.5),
 "Red Sea": (20.0, 38.5), "Ucrania": (50.45, 30.5), "Ukraine": (50.45, 30.5), "Rusia": (55.75, 37.6), "Russia": (55.75, 37.6),
 "China": (39.9, 116.4), "Taiwán": (25.0, 121.5), "Taiwan": (25.0, 121.5), "Corea del Norte": (39.0, 125.75), "North Korea": (39.0, 125.75),
 "Corea del Sur": (37.55, 126.99), "South Korea": (37.55, 126.99), "Japón": (35.68, 139.7), "Japan": (35.68, 139.7), "Filipinas": (14.6, 121.0),
 "Philippines": (14.6, 121.0), "Pakistán": (33.7, 73.0), "Pakistan": (33.7, 73.0), "India": (28.6, 77.2), "Afganistán": (34.5, 69.2),
 "Afghanistan": (34.5, 69.2), "Arabia Saudita": (24.7, 46.7), "Saudi Arabia": (24.7, 46.7), "Qatar": (25.3, 51.5), "Turquía": (39.9, 32.85),
 "Turkey": (39.9, 32.85), "Egipto": (30.0, 31.2), "Egypt": (30.0, 31.2), "Reino Unido": (51.5, -0.13), "United Kingdom": (51.5, -0.13),
 "Londres": (51.5, -0.13), "London": (51.5, -0.13), "Francia": (48.85, 2.35), "France": (48.85, 2.35), "Alemania": (52.5, 13.4),
 "Germany": (52.5, 13.4), "Polonia": (52.2, 21.0), "Poland": (52.2, 21.0), "Canadá": (45.4, -75.7), "Canada": (45.4, -75.7),
 "Brasil": (-15.8, -47.9), "Brazil": (-15.8, -47.9), "Argentina": (-34.6, -58.4), "Chile": (-33.45, -70.66), "Perú": (-12.05, -77.04),
 "Ecuador": (-0.18, -78.47), "Groenlandia": (64.2, -51.7), "Greenland": (64.2, -51.7), "Ormuz": (26.6, 56.3), "Hormuz": (26.6, 56.3),
 "Somalia": (2.05, 45.3), "Sudán": (15.5, 32.5), "Sudan": (15.5, 32.5), "Nigeria": (9.06, 7.5), "Libia": (32.9, 13.2), "Libya": (32.9, 13.2),
 "Estados Unidos": (39.8, -98.6), "EE. UU.": (39.8, -98.6), "EE.UU.": (39.8, -98.6), "EEUU": (39.8, -98.6), "United States": (39.8, -98.6),
 "Trump": (38.9, -77.04), "Congreso federal": (38.89, -77.01), "Capitolio": (38.89, -77.01), "Corte Suprema de Estados Unidos": (38.89, -77.0),
 "FBI": (38.9, -77.02), "Fort Hood": (31.13, -97.78), "Nueva Orleans": (29.95, -90.07), "Chicago": (41.88, -87.63), "Los Ángeles": (34.05, -118.24),
 "Los Angeles": (34.05, -118.24), "Boston": (42.36, -71.06), "Filadelfia": (39.95, -75.17), "Atlanta": (33.75, -84.39), "Houston": (29.76, -95.37),
 "Dallas": (32.78, -96.8), "San Antonio": (29.42, -98.49), "Las Vegas": (36.17, -115.14), "Seattle": (47.61, -122.33), "San Francisco": (37.77, -122.42),
 "Tampa": (27.95, -82.46), "Nueva York": (40.71, -74.0),
 "Caracas": (10.5, -66.9), "La Habana": (23.1, -82.4), "Santo Domingo": (18.5, -69.9), "Puerto Príncipe": (18.6, -72.3), "Bogotá": (4.7, -74.1),
 "Medellín": (6.25, -75.56), "Ciudad de México": (19.4, -99.1), "Guadalajara": (20.67, -103.35), "Monterrey": (25.69, -100.32), "Cancún": (21.16, -86.85),
 "Buenos Aires": (-34.6, -58.4), "Lima": (-12.05, -77.04), "Quito": (-0.18, -78.47), "Santiago de Chile": (-33.45, -70.66), "Bolivia": (-16.5, -68.15),
 "Paraguay": (-25.3, -57.6), "Uruguay": (-34.9, -56.2), "Costa Rica": (9.93, -84.08), "El Salvador": (13.7, -89.2), "Belice": (17.25, -88.77),
 "Bahamas": (25.05, -77.35), "Barbados": (13.1, -59.6), "Trinidad": (10.65, -61.5), "Aruba": (12.52, -70.03), "Curazao": (12.12, -68.93),
 "Guadalupe": (16.25, -61.55), "Martinica": (14.6, -61.07), "Dominica": (15.3, -61.38), "Antigua": (17.12, -61.85), "San Martín": (18.07, -63.05),
 "Anguila": (18.22, -63.05), "Santa Lucía": (13.9, -60.98), "Granada": (12.05, -61.75), "Islas Caimán": (19.3, -81.38), "Guyana": (6.8, -58.16),
 "Surinam": (5.85, -55.2), "Guantánamo": (19.95, -75.15), "Guantanamo": (19.95, -75.15),
 "Cayman Islands": (19.3, -81.38), "Grand Cayman": (19.3, -81.38), "St. Maarten": (18.03, -63.05), "Sint Maarten": (18.03, -63.05), "Saint Martin": (18.07, -63.05), "Curacao": (12.12, -68.93), "Bonaire": (12.15, -68.27), "Saint Lucia": (13.9, -60.98), "St. Lucia": (13.9, -60.98), "Martinique": (14.6, -61.07), "Guadeloupe": (16.25, -61.55), "Grenada": (12.05, -61.75), "Belize": (17.25, -88.77), "Cozumel": (20.51, -86.95), "Costa Maya": (18.72, -87.7), "Roatán": (16.32, -86.53), "Roatan": (16.32, -86.53), "St. Kitts": (17.3, -62.72), "Saint Kitts": (17.3, -62.72), "San Cristóbal y Nieves": (17.3, -62.72), "Montego Bay": (18.47, -77.92), "Ocho Rios": (18.41, -77.1), "Ocho Ríos": (18.41, -77.1), "Nassau": (25.05, -77.35), "Tortola": (18.43, -64.62), "Islas Vírgenes Británicas": (18.43, -64.62), "British Virgin Islands": (18.43, -64.62), "La Romana": (18.43, -68.97), "Samaná": (19.2, -69.33), "Punta Cana": (18.58, -68.4), "Trinidad and Tobago": (10.65, -61.5), "St. Vincent": (13.16, -61.22), "Saint Vincent": (13.16, -61.22), "Turks and Caicos": (21.46, -71.14), "Bermuda": (32.3, -64.78), "Bermudas": (32.3, -64.78),
 "España": (40.42, -3.7), "Spain": (40.42, -3.7), "Madrid": (40.42, -3.7), "Barcelona": (41.39, 2.17), "Italia": (41.9, 12.5), "Italy": (41.9, 12.5),
 "Roma": (41.9, 12.5), "Rome": (41.9, 12.5), "Vaticano": (41.9, 12.45), "Vatican": (41.9, 12.45), "Portugal": (38.72, -9.14), "París": (48.85, 2.35),
 "Paris": (48.85, 2.35), "Berlín": (52.5, 13.4), "Moscú": (55.75, 37.6), "Kiev": (50.45, 30.5), "Kyiv": (50.45, 30.5), "Crimea": (45.0, 34.1), "Jet Set": (18.47, -69.93), "Grecia": (37.98, 23.73), "Suiza": (46.95, 7.45),
 "Países Bajos": (52.37, 4.9), "Bélgica": (50.85, 4.35), "Suecia": (59.33, 18.07), "Noruega": (59.91, 10.75), "Dinamarca": (55.68, 12.57),
 "Irlanda": (53.35, -6.26), "Escocia": (55.95, -3.19), "Austria": (48.2, 16.37), "Hungría": (47.5, 19.04), "Rumania": (44.43, 26.1),
 "Jerusalén": (31.77, 35.21), "Teherán": (35.7, 51.4), "Cisjordania": (31.95, 35.3), "Jordania": (31.95, 35.93), "Emiratos": (24.45, 54.38),
 "Dubái": (25.2, 55.27), "Kuwait": (29.37, 47.98), "Tokio": (35.68, 139.7), "Pekín": (39.9, 116.4), "Beijing": (39.9, 116.4), "Hong Kong": (22.32, 114.17),
 "Tailandia": (13.75, 100.5), "Thailand": (13.75, 100.5), "Vietnam": (21.03, 105.85), "Indonesia": (-6.2, 106.85), "Malasia": (3.14, 101.69),
 "Singapur": (1.35, 103.82), "Bangladés": (23.8, 90.4), "Myanmar": (16.84, 96.17), "Camboya": (11.56, 104.92), "Nepal": (27.7, 85.32),
 "Australia": (-35.28, 149.13), "Nueva Zelanda": (-41.29, 174.78), "Sudáfrica": (-25.75, 28.19), "Kenia": (-1.29, 36.82), "Etiopía": (9.03, 38.74),
 "Marruecos": (34.02, -6.83), "Argelia": (36.75, 3.06), "Túnez": (36.8, 10.18), "Congo": (-4.32, 15.31), "Mali": (12.64, -8.0), "Níger": (13.51, 2.11),
}
# ciudad o alias -> país (así el mapa colorea el país correcto)
PAIS_DE = {"Guantánamo": "Cuba", "Guantanamo": "Cuba", "Cayman Islands": "Islas Caimán", "Grand Cayman": "Islas Caimán", "St. Maarten": "San Martín", "Sint Maarten": "San Martín", "Saint Martin": "San Martín", "Curacao": "Curazao", "Saint Lucia": "Santa Lucía", "St. Lucia": "Santa Lucía", "Martinique": "Martinica", "Guadeloupe": "Guadalupe", "Grenada": "Granada", "Belize": "Belice", "Cozumel": "México", "Costa Maya": "México", "Roatán": "Honduras", "Roatan": "Honduras", "St. Kitts": "San Cristóbal y Nieves", "Saint Kitts": "San Cristóbal y Nieves", "Montego Bay": "Jamaica", "Ocho Rios": "Jamaica", "Ocho Ríos": "Jamaica", "Nassau": "Bahamas", "Tortola": "Islas Vírgenes Británicas", "British Virgin Islands": "Islas Vírgenes Británicas", "La Romana": "República Dominicana", "Samaná": "República Dominicana", "Punta Cana": "República Dominicana", "Trinidad and Tobago": "Trinidad", "St. Vincent": "San Vicente", "Saint Vincent": "San Vicente", "Turks and Caicos": "Turcas y Caicos", "Bermuda": "Bermudas",
  "EE. UU.": "Estados Unidos", "EE.UU.": "Estados Unidos", "EEUU": "Estados Unidos", "United States": "Estados Unidos",
  "Trump": "Estados Unidos", "Congreso federal": "Estados Unidos", "Capitolio": "Estados Unidos", "Corte Suprema de Estados Unidos": "Estados Unidos",
  "FBI": "Estados Unidos", "Fort Hood": "Estados Unidos", "Nueva Orleans": "Estados Unidos", "Chicago": "Estados Unidos", "Los Ángeles": "Estados Unidos",
  "Los Angeles": "Estados Unidos", "Boston": "Estados Unidos", "Filadelfia": "Estados Unidos", "Atlanta": "Estados Unidos", "Houston": "Estados Unidos",
  "Dallas": "Estados Unidos", "San Antonio": "Estados Unidos", "Las Vegas": "Estados Unidos", "Seattle": "Estados Unidos", "San Francisco": "Estados Unidos",
  "Tampa": "Estados Unidos", "Nueva York": "Estados Unidos",
  "Caracas": "Venezuela", "La Habana": "Cuba", "Santo Domingo": "República Dominicana", "Dominican Republic": "República Dominicana",
  "Puerto Príncipe": "Haití", "Haiti": "Haití", "Bogotá": "Colombia", "Medellín": "Colombia", "Ciudad de México": "México", "Guadalajara": "México",
  "Monterrey": "México", "Cancún": "México", "Mexico": "México", "Buenos Aires": "Argentina", "Lima": "Perú", "Quito": "Ecuador",
  "Santiago de Chile": "Chile", "Panama": "Panamá", "Virgin Islands": "Islas Vírgenes", "St. Thomas": "Islas Vírgenes", "St. Croix": "Islas Vírgenes",
  "Spain": "España", "Madrid": "España", "Barcelona": "España", "Italy": "Italia", "Roma": "Italia", "Rome": "Italia", "Vaticano": "Italia",
  "Vatican": "Italia", "París": "Francia", "Paris": "Francia", "France": "Francia", "Berlín": "Alemania", "Germany": "Alemania",
  "Moscú": "Rusia", "Russia": "Rusia", "Kiev": "Ucrania", "Kyiv": "Ucrania", "Crimea": "Ucrania", "Jet Set": "República Dominicana", "Ukraine": "Ucrania", "Londres": "Reino Unido", "London": "Reino Unido",
  "United Kingdom": "Reino Unido", "Escocia": "Reino Unido", "Jerusalén": "Israel", "Teherán": "Irán", "Iran": "Irán", "Dubái": "Emiratos",
  "Tokio": "Japón", "Japan": "Japón", "Pekín": "China", "Beijing": "China", "Hong Kong": "China", "Thailand": "Tailandia",
  "Lebanon": "Líbano", "Syria": "Siria", "Iraq": "Irak", "Taiwan": "Taiwán", "North Korea": "Corea del Norte", "South Korea": "Corea del Sur",
  "Philippines": "Filipinas", "Pakistan": "Pakistán", "Afghanistan": "Afganistán", "Saudi Arabia": "Arabia Saudita", "Turkey": "Turquía",
  "Egypt": "Egipto", "Poland": "Polonia", "Canada": "Canadá", "Brazil": "Brasil", "Greenland": "Groenlandia", "Sudan": "Sudán", "Libya": "Libia",
  "Hormuz": "Ormuz", "Red Sea": "Mar Rojo"}
EEUU_ALIAS = {k for k, v in PAIS_DE.items() if v == "Estados Unidos"} | {"Estados Unidos"}
# sede aproximada de cada noticiero (cuando la noticia no dice dónde pasó)
SEDES = {"El Nuevo Día": (18.403, -66.098), "Primera Hora": (18.400, -66.094), "Metro PR": (18.423, -66.058), "NotiCel": (18.414, -66.063),
         "El Vocero": (18.463, -66.088), "The Weekly Journal": (18.460, -66.083), "Telemundo PR": (18.388, -66.122),
         "Centro de Periodismo Investigativo": (18.399, -66.050), "NotiUno": (18.420, -66.066), "Radio Isla": (18.428, -66.073),
         "Es Noticia": (18.435, -66.060), "WAPA": (18.380, -66.130), "Wapa.tv": (18.380, -66.130), "Univision Puerto Rico": (18.372, -66.115)}
SEDE_DEFECTO = (18.43, -66.07)
PR = (18.22, -66.45)

def _rx(nombres):
    orden = sorted(nombres, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(_n(x)) for x in orden) + r")\b")
_NM = {_n(k): k for k in MUNICIPIOS}; _RXM = _rx(MUNICIPIOS)
_NB = {_n(k): v for k, v in BARRIOS.items()}; _RXB = _rx(BARRIOS)
_NE = {_n(k): k for k in ESTADOS}; _RXE = _rx(ESTADOS)
_NP = {_n(k): k for k in PAISES}; _RXP = _rx(PAISES)
_RXPR = re.compile(r"puerto ric|boricua|\bpr\b|borinquen")

def _jit(clave, lat, lon, r=0.035):
    h = zlib.crc32(clave.encode())
    return lat + ((h & 0xFF) / 255 - .5) * r, lon + (((h >> 8) & 0xFF) / 255 - .5) * r

def ubicar(texto, medio=None, preferir_pr=True):
    """Devuelve (lat, lon, lugar, precision) — precision: pueblo | estado | pais | noticiero | pr"""
    t = _n(texto)
    orden = [("pueblo", _RXM), ("barrio", _RXB), ("pais", _RXP), ("estado", _RXE)] if preferir_pr else \
            [("pais", _RXP), ("estado", _RXE), ("pueblo", _RXM), ("barrio", _RXB)]
    for tipo, rx in orden:
        ms = [x for x in rx.finditer(t) if not (x.group(1) == "carolina" and t[x.end():x.end() + 9] in (" del nort", " del sur"))]
        if tipo == "pais" and ms:   # si se menciona EE. UU. y otro país, la noticia es del otro país
            otros = [x for x in ms if _NP[x.group(1)] not in EEUU_ALIAS]
            # noticia de un medio de PR que solo dice "Estados Unidos": se queda en PR,
            # salvo que nombre un estado o ciudad de EE. UU. (eso lo decide el paso "estado")
            ms = otros or ([] if medio is not None else ms)
        m = ms[0] if ms else None
        if not m: continue
        k = m.group(1)
        if tipo == "pueblo": nom = _NM[k]; return (*MUNICIPIOS[nom], nom, "pueblo")
        if tipo == "barrio": nom = _NB[k]; return (*MUNICIPIOS[nom], nom, "pueblo")
        if tipo == "pais": nom = _NP[k]; return (*PAISES[nom], PAIS_DE.get(nom, nom), "pais")
        if tipo == "estado": nom = _NE[k]; return (*ESTADOS[nom], nom, "estado")
    if medio is not None:
        for k, v in SEDES.items():
            if _n(k) in _n(medio): return (*v, k, "noticiero")
        return (*SEDE_DEFECTO, medio or "Noticiero de PR", "noticiero")
    return (*PR, "Puerto Rico", "pr")

def menciona_pr(texto):
    return bool(_RXPR.search(_n(texto))) or bool(_RXM.search(_n(texto)))

_STOP = set("para como este esta pero sobre desde entre hasta tras ante bajo segun cuando donde porque sobre otro otra otros otras puerto rico with from that this have will after over into about their they what were your more than tras ellos ellas tiene tienen hace habia sera seran".split())
def _tokens(t):
    return {w for w in re.findall(r"[a-z0-9]{4,}", _n(t)) if w not in _STOP}

def _ecos(items):
    """Agrupa noticias parecidas de distintos noticieros. Devuelve por índice: (n_noticieros, horas_entre_primera_y_última)."""
    toks = [_tokens(a["titulo"]) for a in items]
    padre = list(range(len(items)))
    def raiz(i):
        while padre[i] != i: padre[i] = padre[padre[i]]; i = padre[i]
        return i
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = toks[i], toks[j]
            if len(a) >= 3 and len(b) >= 3 and len(a & b) / len(a | b) >= 0.3:
                padre[raiz(i)] = raiz(j)
    grupos = {}
    for i in range(len(items)): grupos.setdefault(raiz(i), []).append(i)
    res = [None] * len(items)
    for g in grupos.values():
        medios = {items[i].get("medio") for i in g}
        ts = [items[i]["t"] for i in g]
        h = (max(ts) - min(ts)).total_seconds() / 3600
        primero = min(g, key=lambda i: items[i]["t"])
        for i in g: res[i] = (len(medios), round(h, 1), len(g), min(g), i == primero)
    return res

ALIAS = {"metro puerto rico": "Metro PR", "metro": "Metro PR", "el vocero de puerto rico": "El Vocero", "telemundo puerto rico": "Telemundo PR",
         "wapa.tv": "WAPA", "wapa": "WAPA", "noticentro": "WAPA", "cpi": "Centro de Periodismo Investigativo", "univision": "Univision Puerto Rico"}
def canon(medio):
    m = _n(medio or "").strip()
    if not m: return "Noticiero de PR"
    if m in ALIAS: return ALIAS[m]
    for k in SEDES:
        if _n(k) in m or m.replace(" ", "") == _n(k).replace(" ", ""): return k
    return (medio or "").strip()

def _sede(medio):
    for k, v in SEDES.items():
        if _n(k) in _n(medio or ""): return v
    return SEDE_DEFECTO

def extracto(txt, maximo=160):
    """Extracto breve (no el artículo): primera frase del resumen que publica el propio medio en su RSS,
    cortado en una palabra completa. La noticia completa siempre se lee en la página del medio."""
    t = re.sub(r"\s+", " ", txt or "").strip()
    if len(t) <= maximo: return t
    f = re.split(r"(?<=[.!?])\s", t)[0]
    if 40 <= len(f) <= maximo: return f
    return t[:maximo].rsplit(" ", 1)[0].rstrip(",;:") + "…"

# Noticias de medios de PR que no dicen dónde pasaron: la sección de la URL y las palabras locales
# deciden si son de PR (se quedan en la sede del noticiero) o de afuera (se ubican fuera de PR o no van al mapa)
_SECC_EEUU = re.compile(r"/(estados-unidos|eeuu|ee-uu|nacion|washington|corresponsalias/washington)")
_SECC_FUERA = re.compile(r"/(mundo|internacional|internacionales|world|entretenimiento|farandula|deportes|estilo-vida|cine-tv|musica|tecnologia|ciencia)(/|$)")
_RX_LOCAL = re.compile(r"gobernador|jenniffer gonzalez|fortaleza|\bluma\b|\baee\b|\baaa\b|genera pr|hacienda|negociado de energia|nmead|"
                       r"alcalde|alcaldesa|legislatura|camara de representantes|senado de puerto|rivera schatz|\bdrna\b|\bdtop\b|"
                       r"departamento de (salud|educacion|justicia|la vivienda|recursos naturales|la familia|seguridad publica)|"
                       r"policia de puerto rico|negociado de la policia|tribunal de primera|tren urbano|\bla isla\b|boricua|hipodromo|\bbsn\b|cangrejer")
def _fuera_de_pr(txt, url, externas):
    """None si la noticia es de PR; si es de afuera, (lat, lon, lugar, precision) o "sin_lugar"."""
    t = _n(txt)
    if menciona_pr(txt) or _RX_LOCAL.search(t): return None
    eeuu = bool(_SECC_EEUU.search(url or "")) or bool(_RX_EEUU.search(t))
    if not (eeuu or _SECC_FUERA.search(url or "") or externas >= 1): return None
    lat, lon, lugar, prec = ubicar(txt, preferir_pr=False)
    if prec in ("pais", "estado"): return lat, lon, lugar, prec
    if eeuu: return 38.9, -77.04, "Estados Unidos", "pais"
    return "sin_lugar"

_RX_EEUU = re.compile(r"\bee\.?\s?uu\b|estados unidos|\btrump\b|casa blanca|congreso federal|congreso de (ee|los estados)|"
                      r"\bfbi\b|nueva york|manhattan|brooklyn|florida|texas|california|mangione|epstein|kamala|vance\b")

def geo_noticias(noticias_pr, titulares, limite_pr=120, externos=(), mundo=()):
    out = []
    mundo_tok = [_tokens(t) for t in mundo]
    def en_otros(titulo):   # la misma historia sale en medios de afuera (EE. UU. o el mundo)
        a = _tokens(titulo)
        return sum(1 for b in mundo_tok if len(a & b) >= 3 or (len(a & b) >= 2 and len(a & b) / max(1, min(len(a), len(b))) >= 0.4))
    ecos = _ecos(noticias_pr[:limite_pr])
    ext_tok = [_tokens(t) for t in externos]
    def externas(titulo):
        a = _tokens(titulo)
        return sum(1 for b in ext_tok if len(a & b) >= 2 and len(a & b) / max(1, min(len(a), len(b))) >= 0.34)
    def validacion(eco_m, ext):
        if (eco_m >= 2 and ext >= 1) or ext >= 2 or eco_m >= 3: return "alta"
        if eco_m >= 2 or ext >= 1: return "media"
        return "baja"
    for i, a in enumerate(noticias_pr[:limite_pr]):
        txt = a["titulo"] + " " + a.get("desc", "")
        # el titular manda: si dice dónde pasó, se usa eso; el resumen solo si el titular no dice nada
        lat, lon, lugar, prec = ubicar(a["titulo"].rsplit(" - ", 1)[0], medio=a.get("medio") or "")
        if prec == "noticiero":
            lat, lon, lugar, prec = ubicar(txt, medio=a.get("medio") or "")
        if prec == "noticiero":
            f = _fuera_de_pr(txt, a.get("url", ""), externas(a["titulo"]) + en_otros(a["titulo"]))
            if f == "sin_lugar": continue          # noticia de afuera sin lugar claro: no va al mapa (sigue en las listas)
            if f: lat, lon, lugar, prec = f
        lat, lon = _jit(a["titulo"], lat, lon, .05 if prec == "noticiero" else (.3 if prec == "pais" else .03))
        out.append({"tipo": "pr", "lat": round(lat, 4), "lon": round(lon, 4), "lugar": lugar, "precision": prec,
                    "titulo": a["titulo"].rsplit(" - ", 1)[0][:200], "url": a.get("url", ""), "medio": a.get("medio", ""),
                    "areas": a.get("areas", []), "hora_utc": a["t"].isoformat(timespec="minutes"),
                    "sede": list(_sede(a.get("medio"))), "medio_c": canon(a.get("medio")),
                    "eco_medios": ecos[i][0], "eco_horas": ecos[i][1], "eco_n": ecos[i][2], "eco_id": ecos[i][3], "primero": ecos[i][4],
                    "autor": a.get("autor", ""),
                    "resumen": extracto(a.get("desc", "")),
                    "externas": externas(a["titulo"]), "validacion": validacion(ecos[i][0], externas(a["titulo"]))})
    for t in titulares:
        if not menciona_pr(t["titulo"]): continue
        lat, lon, lugar, prec = ubicar(t["titulo"].replace("Puerto Rico", ""), preferir_pr=False)
        lat, lon = _jit(t["titulo"], lat, lon, .3 if prec in ("pais", "estado") else .05)
        out.append({"tipo": "mundo", "lat": round(lat, 4), "lon": round(lon, 4), "lugar": lugar, "precision": prec,
                    "titulo": t["titulo"].rsplit(" - ", 1)[0][:200], "url": t.get("url", ""), "medio": (t["titulo"].rsplit(" - ", 1) + [""])[1],
                    "tema": t.get("tema", ""), "hora_utc": t["hora_utc"]})
    return out
