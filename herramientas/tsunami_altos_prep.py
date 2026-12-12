import json, numpy as np, rasterio
from rasterio.merge import merge
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy import ndimage
W,S,E,N = -67.30, 17.86, -65.20, 18.54          # Puerto Rico, Vieques y Culebra (sin Mona)
RES = 1/3600                                      # ~30 m
tr = from_origin(W, N, RES, RES)
cols, rows = int(round((E-W)/RES)), int(round((N-S)/RES))
dem = np.full((rows, cols), np.nan, np.float32)
from rasterio.warp import reproject
for t in ("n18w066","n18w067","n18w068","n19w066","n19w067","n19w068"):
    with rasterio.open(f"/tmp/dem/{t}.tif") as src:
        tmp = np.full((rows, cols), np.nan, np.float32)
        reproject(rasterio.band(src,1), tmp, src_nodata=src.nodata, dst_transform=tr, dst_crs="EPSG:4326",
                  dst_nodata=np.nan, resampling=Resampling.average)
        m = ~np.isnan(tmp); dem[m] = tmp[m]
print("dem", np.nanmin(dem), np.nanmax(dem), np.isnan(dem).mean())
land = (dem > 0.5)
# zonas de tsunami
z = json.load(open("/home/claude/repo-centinela/docs/tsunami_desalojo.geojson"))["features"] + \
    json.load(open("/home/claude/repo-centinela/docs/tsunami_inundacion.geojson"))["features"]
zona = rasterize(((f["geometry"],1) for f in z), out_shape=(rows,cols), transform=tr, fill=0, all_touched=True, dtype="uint8").astype(bool)
zona = ndimage.binary_dilation(zona, iterations=3)   # margen de ~90 m fuera de la zona
# distancia a la costa (en celdas de 30 m)
mar = ~land
dist = ndimage.distance_transform_edt(~mar) * 30.0
zdist = ndimage.distance_transform_edt(~zona) * 30.0     # distancia a la zona de tsunami
ok = land & ~zona & (dist <= 9000) & (dem >= 15) & (zdist >= 250)
np.save("/tmp/altos/dem.npy", dem)
# un candidato por bloque de 16x16 (~480 m): el punto más alto válido
B = 16
out = []
for i in range(0, rows, B):
    for j in range(0, cols, B):
        blk = np.where(ok[i:i+B, j:j+B], dem[i:i+B, j:j+B], -1)
        k = np.argmax(blk)
        if blk.flat[k] < 15: continue
        a, b = divmod(k, blk.shape[1])
        lat = N - (i + a + 0.5) * RES; lon = W + (j + b + 0.5) * RES
        out.append([round(lat, 5), round(lon, 5), int(round(blk.flat[k])), int(round(dist[i+a, j+b] / 100))])
print("candidatos", len(out))
json.dump({"fuente": "USGS 3DEP 1/3 arc-second DEM (dominio público); procesado por Alerta PR",
           "nota": "Punto más alto de cada bloque de ~480 m, fuera de las zonas de desalojo e inundación por tsunami de la Red Sísmica de PR, a menos de 9 km de la costa, con 15 m o más sobre el nivel del mar y a 250 m o más del borde de la zona. Formato: [lat, lon, altura m, distancia a la costa en cientos de m].",
           "p": out}, open("/tmp/altos/tsunami_altos.json", "w"), separators=(",", ":"))
