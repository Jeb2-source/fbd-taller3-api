from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
from datetime import datetime
import os

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

#os.environ para despliegue. Descomente cuando ya probó todo local.
client = MongoClient(os.environ["MONGO_URI"])
# TODO: conectarse al cluster Admonsis  DONE
# client = MongoClient("mongodb://<usuario>:<contraseña>@157.253.236.88:8087")


# TODO: conectarse a la base de datos Admonsis DONE   
# db = client["ISIS*******"]
db = client[os.environ.get("DB_NAME", "ISIS2304E18202620")]

@app.get("/")
def inicio():
    return {"estado": "API funcionando correctamente"}

# Trae todos los comentarios de un bar
@app.get('/bares/{bar_id}/comentarios')
def get_comentarios(bar_id: int):
    return list(db["comentarios_bares"].find({"bar_id": bar_id}, {"_id": 0}))


#Post comentario 
@app.post('/bares/{bar_id}/comentarios')
def post_comentario(bar_id: int, datos: dict):
    datos['bar_id'] = bar_id
    datos['fecha']  = datetime.now().isoformat()
    # TODO: completar DONE 
    db["comentarios_bares"].insert_one(datos)
    return {'mensaje': 'Comentario guardado'}

# TODO: implementar GET /bares/{bar_id}/eventos
# Debe retornar todos los eventos del bar desde la colección 'eventos'
@app.get("/bares/{bar_id}/eventos")
def get_eventos(bar_id: int):
    return list(db["eventos"].find({"bar_id":bar_id},{"_id":0}))

# TODO: implementar POST /bares/{bar_id}/eventos  
# Debe insertar el evento en la colección 'eventos'
# Recuerde agregar bar_id y fecha_creacion al documento antes de insertar
@app.post("/bares/{bar_id}/eventos")
def post_evento(bar_id: int, datos: dict):
    datos['bar_id'] = bar_id
    datos['fecha_creacion'] = datetime.now().isoformat()
    
    db["eventos"].insert_one(datos)
    return {'mensaje': f"Evento del bar {bar_id} guardado!"}



from fastapi import HTTPException, Query
from pydantic import BaseModel, Field
from typing import Optional
from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError
from datetime import timedelta
import math

ZONA_HORARIA = "America/Bogota"
ESTADOS_ELIMINADA = ["eliminada", "eliminada_conductor"]
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
         "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]


class ResenaIn(BaseModel):
    id_viaje: int
    id_pasajero: int
    id_conductor: int
    calificacion: int = Field(..., ge=1, le=5)
    comentario: str = Field(..., min_length=1, max_length=1000)
    nombre_pasajero: Optional[str] = None
    nombre_conductor: Optional[str] = None
    universidad: Optional[str] = None
    localidad_origen: Optional[str] = None
    fecha_viaje: Optional[datetime] = None


class EdicionResenaIn(BaseModel):
    calificacion: int = Field(..., ge=1, le=5)
    comentario: str = Field(..., min_length=1, max_length=1000)
    id_pasajero: Optional[int] = None


class CalificacionIn(BaseModel):
    id_viaje: int
    id_conductor: int
    id_pasajero: int
    puntuacion: int = Field(..., ge=1, le=5)
    comentario: Optional[str] = Field(None, max_length=300)
    nombre_pasajero: Optional[str] = None
    nombre_conductor: Optional[str] = None
    fecha_viaje: Optional[datetime] = None


class RespuestaIn(BaseModel):
    texto: str = Field(..., min_length=1, max_length=1000)
    id_conductor: Optional[int] = None


def ahora():
    return datetime.utcnow()


def a_object_id(id_texto: str):
    try:
        return ObjectId(id_texto)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="El id de la reseña no es válido")


def buscar_resena(id_texto: str):
    resena = db["resenas"].find_one({"_id": a_object_id(id_texto)})
    if not resena:
        raise HTTPException(status_code=404, detail="La reseña no existe")
    return resena


def limpiar(doc: dict):
    doc["_id"] = str(doc["_id"])
    return doc


def tiene_respuesta(doc: dict):
    return bool((doc.get("respuesta") or {}).get("texto"))


def texto_o_none(valor):
    if valor is None:
        return None
    valor = valor.strip()
    return valor or None


def datos_del_viaje(id_viaje: int, id_conductor: int, nombre_conductor, universidad, localidad_origen, fecha_viaje):
    viaje = db["viajes"].find_one({"id_viaje": id_viaje})
    if viaje:
        if int(viaje["id_conductor"]) != id_conductor:
            raise HTTPException(status_code=400, detail="El viaje no pertenece a ese conductor")
        return {
            "fecha_viaje": viaje["fecha_salida"],
            "localidad_origen": viaje.get("localidad_origen"),
            "nombre_conductor": viaje.get("nombre_conductor"),
            "universidad": viaje.get("universidad"),
        }
    return {
        "fecha_viaje": fecha_viaje,
        "localidad_origen": texto_o_none(localidad_origen),
        "nombre_conductor": texto_o_none(nombre_conductor),
        "universidad": texto_o_none(universidad),
    }


def nombre_del_pasajero(id_pasajero: int, nombre_enviado):
    nombre = texto_o_none(nombre_enviado)
    if nombre:
        return nombre
    for coleccion in ("resenas", "calificaciones"):
        previo = db[coleccion].find_one({"pasajero.id_pasajero": id_pasajero}, {"pasajero.nombre": 1})
        if previo:
            return previo["pasajero"]["nombre"]
    return None


def exigir(datos: dict, campos: list, id_viaje: int):
    faltan = [c for c in campos if not datos.get(c)]
    if faltan:
        raise HTTPException(
            status_code=400,
            detail=f"El viaje {id_viaje} no está en la colección viajes. Envíe también: {', '.join(faltan)}",
        )


def rango_fechas(fecha_inicio: Optional[str], fecha_fin: Optional[str]):
    filtro = {}
    try:
        if fecha_inicio:
            filtro["$gte"] = datetime.strptime(fecha_inicio[:10], "%Y-%m-%d")
        if fecha_fin:
            filtro["$lt"] = datetime.strptime(fecha_fin[:10], "%Y-%m-%d") + timedelta(days=1)
    except ValueError:
        raise HTTPException(status_code=400, detail="Las fechas deben tener formato AAAA-MM-DD")
    if "$gte" in filtro and "$lt" in filtro and filtro["$gte"] >= filtro["$lt"]:
        raise HTTPException(status_code=400, detail="La fecha inicial debe ser anterior a la final")
    return filtro


def redondear(valor, decimales=2):
    return round(valor, decimales) if valor is not None else None


@app.post("/resenas")
def crear_resena(datos: ResenaIn):
    filtro_duplicado = {"id_viaje": datos.id_viaje, "pasajero.id_pasajero": datos.id_pasajero}
    if db["resenas"].find_one(filtro_duplicado):
        raise HTTPException(status_code=400, detail="El pasajero ya reseñó este viaje")

    viaje = datos_del_viaje(datos.id_viaje, datos.id_conductor, datos.nombre_conductor,
                            datos.universidad, datos.localidad_origen, datos.fecha_viaje)
    viaje["nombre_pasajero"] = nombre_del_pasajero(datos.id_pasajero, datos.nombre_pasajero)
    exigir(viaje, ["fecha_viaje", "localidad_origen", "nombre_conductor", "universidad", "nombre_pasajero"], datos.id_viaje)

    resena = {
        "id_viaje": datos.id_viaje,
        "fecha_viaje": viaje["fecha_viaje"],
        "localidad_origen": viaje["localidad_origen"],
        "conductor": {
            "id_conductor": datos.id_conductor,
            "nombre": viaje["nombre_conductor"],
            "universidad": viaje["universidad"],
        },
        "pasajero": {"id_pasajero": datos.id_pasajero, "nombre": viaje["nombre_pasajero"]},
        "calificacion": datos.calificacion,
        "comentario": datos.comentario.strip(),
        "fecha_creacion": ahora(),
        "estado": "publicada",
        "destacada": False,
        "votos_utiles": 0,
    }
    try:
        resultado = db["resenas"].insert_one(resena)
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="El pasajero ya reseñó este viaje")
    return {"mensaje": "Reseña creada", "_id": str(resultado.inserted_id)}


@app.get("/resenas/{id}")
def obtener_resena(id: str):
    return limpiar(buscar_resena(id))


@app.put("/resenas/{id}")
def editar_resena(id: str, datos: EdicionResenaIn):
    resena = buscar_resena(id)
    if datos.id_pasajero is not None and resena["pasajero"]["id_pasajero"] != datos.id_pasajero:
        raise HTTPException(status_code=403, detail="Solo el autor puede editar la reseña")
    if resena["estado"] == "eliminada_conductor":
        raise HTTPException(status_code=403, detail="La reseña fue eliminada por el conductor y no se puede editar")
    if resena["estado"] == "eliminada":
        raise HTTPException(status_code=400, detail="La reseña ya fue eliminada")
    db["resenas"].update_one(
        {"_id": resena["_id"], "estado": {"$ne": "eliminada_conductor"}},
        {"$set": {"calificacion": datos.calificacion,
                  "comentario": datos.comentario.strip(),
                  "fecha_edicion": ahora()}},
    )
    return {"mensaje": "Reseña actualizada", "_id": id}


@app.delete("/resenas/{id}/pasajero")
def eliminar_resena_pasajero(id: str, id_pasajero: Optional[int] = None):
    resena = buscar_resena(id)
    if id_pasajero is not None and resena["pasajero"]["id_pasajero"] != id_pasajero:
        raise HTTPException(status_code=403, detail="Solo el autor puede eliminar la reseña")
    if resena["estado"] in ESTADOS_ELIMINADA:
        raise HTTPException(status_code=400, detail="La reseña ya estaba eliminada")
    db["resenas"].update_one(
        {"_id": resena["_id"]},
        {"$set": {"estado": "eliminada", "fecha_eliminacion": ahora()}},
    )
    return {"mensaje": "Reseña eliminada por el pasajero", "_id": id}


@app.get("/conductores/{id_conductor}/resenas")
def resenas_de_conductor(id_conductor: int,
                         orden: str = "fecha",
                         pagina: int = Query(1, ge=1),
                         tamano: int = Query(10, ge=1, le=50)):
    if orden not in ("fecha", "utilidad"):
        raise HTTPException(status_code=400, detail="orden debe ser 'fecha' o 'utilidad'")
    filtro = {"conductor.id_conductor": id_conductor, "estado": "publicada"}
    if orden == "fecha":
        orden_mongo = [("fecha_creacion", -1)]
    else:
        orden_mongo = [("votos_utiles", -1), ("fecha_creacion", -1)]

    total = db["resenas"].count_documents(filtro)
    promedio = list(db["resenas"].aggregate([
        {"$match": filtro},
        {"$group": {"_id": None, "promedio": {"$avg": "$calificacion"}}},
    ]))
    cursor = (db["resenas"].find(filtro)
              .sort(orden_mongo)
              .skip((pagina - 1) * tamano)
              .limit(tamano))
    resenas = [{
        "_id": str(r["_id"]),
        "fecha_creacion": r["fecha_creacion"],
        "calificacion": r["calificacion"],
        "comentario": r["comentario"],
        "nombre_pasajero": r["pasajero"]["nombre"],
        "votos_utiles": r.get("votos_utiles", 0),
        "respuesta_conductor": (r.get("respuesta") or {}).get("texto"),
    } for r in cursor]
    return {
        "id_conductor": id_conductor,
        "promedio": redondear(promedio[0]["promedio"]) if promedio else None,
        "total": total,
        "pagina": pagina,
        "total_paginas": math.ceil(total / tamano) if total else 0,
        "resenas": resenas,
    }


@app.put("/resenas/{id}/util")
def votar_util(id: str):
    resena = buscar_resena(id)
    if resena["estado"] != "publicada":
        raise HTTPException(status_code=400, detail="Solo se votan reseñas publicadas")
    db["resenas"].update_one({"_id": resena["_id"]}, {"$inc": {"votos_utiles": 1}})
    return {"mensaje": "Voto registrado", "_id": id}


@app.get("/pasajeros/{id_pasajero}/resenas")
def resenas_de_pasajero(id_pasajero: int):
    cursor = db["resenas"].find({"pasajero.id_pasajero": id_pasajero}).sort("fecha_creacion", -1)
    return [{
        "_id": str(r["_id"]),
        "id_viaje": r["id_viaje"],
        "conductor": r["conductor"]["nombre"],
        "fecha_creacion": r["fecha_creacion"],
        "calificacion": r["calificacion"],
        "comentario": r["comentario"],
        "estado": "publicada" if r["estado"] == "publicada" else "eliminada",
        "detalle_estado": r["estado"],
        "tiene_respuesta": tiene_respuesta(r),
        "respuesta_conductor": (r.get("respuesta") or {}).get("texto"),
    } for r in cursor]


@app.post("/calificaciones")
def calificar_pasajero(datos: CalificacionIn):
    filtro_duplicado = {"id_viaje": datos.id_viaje, "pasajero.id_pasajero": datos.id_pasajero}
    if db["calificaciones"].find_one(filtro_duplicado):
        raise HTTPException(status_code=400, detail="El conductor ya calificó a este pasajero en este viaje")

    viaje = datos_del_viaje(datos.id_viaje, datos.id_conductor, datos.nombre_conductor,
                            None, None, datos.fecha_viaje)
    viaje["nombre_pasajero"] = nombre_del_pasajero(datos.id_pasajero, datos.nombre_pasajero)
    exigir(viaje, ["fecha_viaje", "nombre_conductor", "nombre_pasajero"], datos.id_viaje)

    calificacion = {
        "id_viaje": datos.id_viaje,
        "fecha_viaje": viaje["fecha_viaje"],
        "conductor": {"id_conductor": datos.id_conductor, "nombre": viaje["nombre_conductor"]},
        "pasajero": {"id_pasajero": datos.id_pasajero, "nombre": viaje["nombre_pasajero"]},
        "puntuacion": datos.puntuacion,
        "fecha_creacion": ahora(),
    }
    comentario = texto_o_none(datos.comentario)
    if comentario:
        calificacion["comentario"] = comentario
    try:
        resultado = db["calificaciones"].insert_one(calificacion)
    except DuplicateKeyError:
        raise HTTPException(status_code=400, detail="El conductor ya calificó a este pasajero en este viaje")
    return {"mensaje": "Calificación registrada", "_id": str(resultado.inserted_id)}


@app.get("/pasajeros/{id_pasajero}/calificaciones")
def calificaciones_de_pasajero(id_pasajero: int):
    filtro = {"pasajero.id_pasajero": id_pasajero}
    lista = [{
        "_id": str(c["_id"]),
        "id_viaje": c["id_viaje"],
        "conductor": c["conductor"]["nombre"],
        "puntuacion": c["puntuacion"],
        "comentario": c.get("comentario"),
        "fecha_creacion": c["fecha_creacion"],
    } for c in db["calificaciones"].find(filtro).sort("fecha_creacion", -1)]
    promedio = list(db["calificaciones"].aggregate([
        {"$match": filtro},
        {"$group": {"_id": None, "promedio": {"$avg": "$puntuacion"}}},
    ]))
    return {
        "id_pasajero": id_pasajero,
        "promedio": redondear(promedio[0]["promedio"]) if promedio else None,
        "total": len(lista),
        "calificaciones": lista,
    }


@app.put("/resenas/{id}/respuesta")
def responder_resena(id: str, datos: RespuestaIn):
    resena = buscar_resena(id)
    if datos.id_conductor is not None and resena["conductor"]["id_conductor"] != datos.id_conductor:
        raise HTTPException(status_code=403, detail="Solo el conductor reseñado puede responder")
    if resena["estado"] != "publicada":
        raise HTTPException(status_code=400, detail="Solo se pueden responder reseñas publicadas")
    if tiene_respuesta(resena):
        cambios = {"respuesta.texto": datos.texto.strip(), "respuesta.fecha_edicion": ahora()}
        mensaje = "Respuesta actualizada"
    else:
        cambios = {"respuesta": {"texto": datos.texto.strip(), "fecha": ahora()}}
        mensaje = "Respuesta publicada"
    db["resenas"].update_one({"_id": resena["_id"]}, {"$set": cambios})
    return {"mensaje": mensaje, "_id": id}


@app.delete("/resenas/{id}/conductor")
def eliminar_resena_conductor(id: str, id_conductor: Optional[int] = None):
    resena = buscar_resena(id)
    if id_conductor is not None and resena["conductor"]["id_conductor"] != id_conductor:
        raise HTTPException(status_code=403, detail="Solo el conductor reseñado puede eliminarla")
    if resena["estado"] in ESTADOS_ELIMINADA:
        raise HTTPException(status_code=400, detail="La reseña ya estaba eliminada")
    marca = ahora()
    db["resenas"].update_one(
        {"_id": resena["_id"]},
        {"$set": {"estado": "eliminada_conductor", "fecha_eliminacion": marca}},
    )
    return {"mensaje": "Reseña eliminada por el conductor", "_id": id, "fecha_eliminacion": marca}


@app.get("/conductores/{id_conductor}/resenas-recibidas")
def resenas_recibidas(id_conductor: int, orden: str = "fecha", direccion: str = "desc"):
    if orden not in ("fecha", "calificacion"):
        raise HTTPException(status_code=400, detail="orden debe ser 'fecha' o 'calificacion'")
    sentido = 1 if direccion == "asc" else -1
    if orden == "fecha":
        orden_mongo = [("fecha_creacion", sentido)]
    else:
        orden_mongo = [("calificacion", sentido), ("fecha_creacion", -1)]
    cursor = db["resenas"].find({"conductor.id_conductor": id_conductor}).sort(orden_mongo)
    lista = []
    for r in cursor:
        if r["estado"] in ESTADOS_ELIMINADA:
            estado = "eliminada"
        elif r.get("destacada"):
            estado = "destacada"
        else:
            estado = "publicada"
        lista.append({
            "_id": str(r["_id"]),
            "id_viaje": r["id_viaje"],
            "pasajero": r["pasajero"]["nombre"],
            "fecha_creacion": r["fecha_creacion"],
            "calificacion": r["calificacion"],
            "comentario": r["comentario"],
            "estado": estado,
            "respondida": tiene_respuesta(r),
            "respuesta": (r.get("respuesta") or {}).get("texto"),
            "fecha_eliminacion": r.get("fecha_eliminacion"),
        })
    return lista


@app.get("/consultas/rfc1")
def rfc1_top_conductores(fecha_inicio: str, fecha_fin: str, zona: Optional[str] = None):
    periodo = rango_fechas(fecha_inicio, fecha_fin)
    filtro = {"estado": "publicada", "fecha_viaje": periodo}
    condiciones_viaje = [
        {"$eq": ["$id_conductor", "$$id_conductor"]},
        {"$gte": ["$fecha_salida", periodo["$gte"]]},
        {"$lt": ["$fecha_salida", periodo["$lt"]]},
    ]
    if zona:
        filtro["localidad_origen"] = zona
        condiciones_viaje.append({"$eq": ["$localidad_origen", zona]})

    pipeline = [
        {"$match": filtro},
        {"$group": {
            "_id": "$conductor.id_conductor",
            "nombre": {"$first": "$conductor.nombre"},
            "universidad": {"$first": "$conductor.universidad"},
            "promedio": {"$avg": "$calificacion"},
            "total_resenas": {"$sum": 1},
        }},
        {"$sort": {"promedio": -1, "total_resenas": -1, "_id": 1}},
        {"$limit": 10},
        {"$lookup": {
            "from": "viajes",
            "let": {"id_conductor": "$_id"},
            "pipeline": [
                {"$match": {"$expr": {"$and": condiciones_viaje}}},
                {"$count": "total"},
            ],
            "as": "viajes",
        }},
        {"$project": {
            "_id": 0,
            "id_conductor": "$_id",
            "nombre": 1,
            "universidad": 1,
            "promedio": {"$round": ["$promedio", 2]},
            "total_resenas": 1,
            "viajes_completados": {"$ifNull": [{"$arrayElemAt": ["$viajes.total", 0]}, 0]},
        }},
    ]
    resultado = list(db["resenas"].aggregate(pipeline))
    for posicion, fila in enumerate(resultado, start=1):
        fila["puesto"] = posicion
    return resultado


@app.get("/consultas/rfc2")
def rfc2_evolucion_conductor(id_conductor: int, anio: int = Query(..., ge=2000, le=2100)):
    inicio = datetime(anio, 1, 1, 5)
    fin = datetime(anio + 1, 1, 1, 5)
    pipeline = [
        {"$match": {
            "conductor.id_conductor": id_conductor,
            "estado": "publicada",
            "fecha_creacion": {"$gte": inicio, "$lt": fin},
        }},
        {"$group": {
            "_id": {"$month": {"date": "$fecha_creacion", "timezone": ZONA_HORARIA}},
            "nombre": {"$first": "$conductor.nombre"},
            "promedio": {"$avg": "$calificacion"},
            "total_resenas": {"$sum": 1},
        }},
        {"$sort": {"_id": 1}},
    ]
    por_mes = {f["_id"]: f for f in db["resenas"].aggregate(pipeline)}
    nombre = next((f["nombre"] for f in por_mes.values()), None)
    meses = []
    anterior = None
    for numero in range(1, 13):
        fila = por_mes.get(numero)
        promedio = redondear(fila["promedio"]) if fila else None
        if promedio is None or anterior is None:
            tendencia = None
        elif promedio > anterior:
            tendencia = "sube"
        elif promedio < anterior:
            tendencia = "baja"
        else:
            tendencia = "igual"
        meses.append({
            "mes": numero,
            "nombre_mes": MESES[numero - 1],
            "promedio": promedio,
            "total_resenas": fila["total_resenas"] if fila else 0,
            "tendencia": tendencia,
        })
        if promedio is not None:
            anterior = promedio
    total = sum(m["total_resenas"] for m in meses)
    suma = sum(por_mes[m]["promedio"] * por_mes[m]["total_resenas"] for m in por_mes)
    return {
        "id_conductor": id_conductor,
        "nombre": nombre,
        "anio": anio,
        "promedio_anual": redondear(suma / total) if total else None,
        "total_resenas": total,
        "meses": meses,
    }


@app.get("/consultas/rfc3")
def rfc3_comparativo_universidad(universidad: str):
    publicada_del_conductor = {"$and": [
        {"$eq": ["$conductor.id_conductor", "$$id_conductor"]},
        {"$eq": ["$estado", "publicada"]},
    ]}
    publicada_de_la_zona = {"$and": [
        {"$eq": ["$localidad_origen", "$$zona"]},
        {"$eq": ["$estado", "publicada"]},
    ]}
    pipeline = [
        {"$match": {"universidad": universidad}},
        {"$group": {
            "_id": {"id_conductor": "$id_conductor", "zona": "$localidad_origen"},
            "nombre": {"$first": "$nombre_conductor"},
            "viajes": {"$sum": 1},
        }},
        {"$sort": {"viajes": -1}},
        {"$group": {
            "_id": "$_id.id_conductor",
            "nombre": {"$first": "$nombre"},
            "zona": {"$first": "$_id.zona"},
            "viajes_completados": {"$sum": "$viajes"},
        }},
        {"$lookup": {
            "from": "resenas",
            "let": {"id_conductor": "$_id"},
            "pipeline": [
                {"$match": {"$expr": publicada_del_conductor}},
                {"$group": {
                    "_id": None,
                    "promedio": {"$avg": "$calificacion"},
                    "total": {"$sum": 1},
                    "respondidas": {"$sum": {"$cond": [{"$ifNull": ["$respuesta.texto", False]}, 1, 0]}},
                }},
            ],
            "as": "propias",
        }},
        {"$lookup": {
            "from": "resenas",
            "let": {"zona": "$zona"},
            "pipeline": [
                {"$match": {"$expr": publicada_de_la_zona}},
                {"$group": {"_id": None, "promedio": {"$avg": "$calificacion"}}},
            ],
            "as": "zonal",
        }},
        {"$addFields": {
            "propias": {"$ifNull": [{"$arrayElemAt": ["$propias", 0]}, {"promedio": None, "total": 0, "respondidas": 0}]},
            "promedio_zonal": {"$arrayElemAt": ["$zonal.promedio", 0]},
        }},
        {"$project": {
            "_id": 0,
            "id_conductor": "$_id",
            "nombre": 1,
            "zona": 1,
            "viajes_completados": 1,
            "promedio": {"$round": ["$propias.promedio", 2]},
            "total_resenas": "$propias.total",
            "porcentaje_respondidas": {"$cond": [
                {"$gt": ["$propias.total", 0]},
                {"$round": [{"$multiply": [{"$divide": ["$propias.respondidas", "$propias.total"]}, 100]}, 1]},
                0,
            ]},
            "promedio_zonal": {"$round": ["$promedio_zonal", 2]},
            "por_debajo_del_promedio_zonal": {"$and": [
                {"$ne": [{"$ifNull": ["$propias.promedio", None]}, None]},
                {"$lt": ["$propias.promedio", "$promedio_zonal"]},
            ]},
        }},
        {"$sort": {"promedio": -1, "nombre": 1}},
    ]
    return list(db["viajes"].aggregate(pipeline))


@app.get("/consultas/rfa1")
def rfa1_tablero_conductor(id_conductor: int, fecha_inicio: Optional[str] = None, fecha_fin: Optional[str] = None):
    filtro = {"conductor.id_conductor": id_conductor}
    periodo = rango_fechas(fecha_inicio, fecha_fin)
    if periodo:
        filtro["fecha_creacion"] = periodo
    es_publicada = {"$eq": ["$estado", "publicada"]}
    pipeline = [
        {"$match": filtro},
        {"$facet": {
            "resumen": [
                {"$group": {
                    "_id": None,
                    "nombre": {"$first": "$conductor.nombre"},
                    "total_recibidas": {"$sum": 1},
                    "publicadas": {"$sum": {"$cond": [es_publicada, 1, 0]}},
                    "eliminadas_por_pasajero": {"$sum": {"$cond": [{"$eq": ["$estado", "eliminada"]}, 1, 0]}},
                    "eliminadas_por_conductor": {"$sum": {"$cond": [{"$eq": ["$estado", "eliminada_conductor"]}, 1, 0]}},
                    "respondidas": {"$sum": {"$cond": [{"$ifNull": ["$respuesta.texto", False]}, 1, 0]}},
                    "promedio_general": {"$avg": {"$cond": [es_publicada, "$calificacion", None]}},
                }},
            ],
            "evolucion": [
                {"$match": {"estado": "publicada"}},
                {"$group": {
                    "_id": {"$dateToString": {"format": "%Y-%m", "date": "$fecha_creacion", "timezone": ZONA_HORARIA}},
                    "promedio": {"$avg": "$calificacion"},
                    "total_resenas": {"$sum": 1},
                }},
                {"$sort": {"_id": 1}},
                {"$project": {"_id": 0, "mes": "$_id", "promedio": {"$round": ["$promedio", 2]}, "total_resenas": 1}},
            ],
            "distribucion": [
                {"$match": {"estado": "publicada"}},
                {"$group": {"_id": "$calificacion", "cantidad": {"$sum": 1}}},
                {"$sort": {"_id": -1}},
                {"$project": {"_id": 0, "estrellas": "$_id", "cantidad": 1}},
            ],
        }},
    ]
    resultado = list(db["resenas"].aggregate(pipeline))[0]
    resumen = resultado["resumen"][0] if resultado["resumen"] else {
        "nombre": None, "total_recibidas": 0, "publicadas": 0, "eliminadas_por_pasajero": 0,
        "eliminadas_por_conductor": 0, "respondidas": 0, "promedio_general": None,
    }
    resumen.pop("_id", None)
    total = resumen["total_recibidas"]
    resumen["promedio_general"] = redondear(resumen["promedio_general"])
    resumen["eliminadas"] = resumen["eliminadas_por_pasajero"] + resumen["eliminadas_por_conductor"]
    resumen["porcentaje_respondidas"] = round(resumen["respondidas"] * 100 / total, 1) if total else 0
    return {
        "id_conductor": id_conductor,
        "fecha_inicio": fecha_inicio,
        "fecha_fin": fecha_fin,
        "indicadores": resumen,
        "evolucion": resultado["evolucion"],
        "distribucion": resultado["distribucion"],
    }


@app.get("/consultas/rfa2")
def rfa2_tablero_pasajero(id_pasajero: int, fecha_inicio: Optional[str] = None, fecha_fin: Optional[str] = None):
    periodo = rango_fechas(fecha_inicio, fecha_fin)
    filtro_resenas = {"pasajero.id_pasajero": id_pasajero}
    filtro_calificaciones = {"pasajero.id_pasajero": id_pasajero}
    if periodo:
        filtro_resenas["fecha_creacion"] = periodo
        filtro_calificaciones["fecha_creacion"] = periodo
    pipeline = [
        {"$match": filtro_resenas},
        {"$facet": {
            "escritas": [
                {"$group": {
                    "_id": None,
                    "nombre": {"$first": "$pasajero.nombre"},
                    "total_escritas": {"$sum": 1},
                    "publicadas": {"$sum": {"$cond": [{"$eq": ["$estado", "publicada"]}, 1, 0]}},
                    "eliminadas": {"$sum": {"$cond": [{"$in": ["$estado", ESTADOS_ELIMINADA]}, 1, 0]}},
                    "promedio_otorgado": {"$avg": "$calificacion"},
                    "con_respuesta": {"$sum": {"$cond": [{"$ifNull": ["$respuesta.texto", False]}, 1, 0]}},
                }},
            ],
            "por_conductor": [
                {"$group": {
                    "_id": "$conductor.id_conductor",
                    "conductor": {"$first": "$conductor.nombre"},
                    "resenas": {"$sum": 1},
                    "promedio_otorgado": {"$avg": "$calificacion"},
                }},
                {"$sort": {"resenas": -1, "conductor": 1}},
                {"$project": {"_id": 0, "id_conductor": "$_id", "conductor": 1, "resenas": 1,
                              "promedio_otorgado": {"$round": ["$promedio_otorgado", 2]}}},
            ],
        }},
        {"$lookup": {
            "from": "calificaciones",
            "pipeline": [
                {"$match": filtro_calificaciones},
                {"$group": {
                    "_id": None,
                    "nombre": {"$first": "$pasajero.nombre"},
                    "promedio_recibido": {"$avg": "$puntuacion"},
                    "calificaciones_recibidas": {"$sum": 1},
                }},
            ],
            "as": "recibidas",
        }},
    ]
    resultado = list(db["resenas"].aggregate(pipeline))[0]
    escritas = resultado["escritas"][0] if resultado["escritas"] else {}
    recibidas = resultado["recibidas"][0] if resultado["recibidas"] else {}
    return {
        "id_pasajero": id_pasajero,
        "nombre": escritas.get("nombre") or recibidas.get("nombre"),
        "fecha_inicio": fecha_inicio,
        "fecha_fin": fecha_fin,
        "indicadores": {
            "total_resenas_escritas": escritas.get("total_escritas", 0),
            "publicadas": escritas.get("publicadas", 0),
            "eliminadas": escritas.get("eliminadas", 0),
            "promedio_otorgado": redondear(escritas.get("promedio_otorgado")),
            "resenas_con_respuesta": escritas.get("con_respuesta", 0),
            "promedio_recibido": redondear(recibidas.get("promedio_recibido")),
            "calificaciones_recibidas": recibidas.get("calificaciones_recibidas", 0),
        },
        "por_conductor": resultado["por_conductor"],
    }
