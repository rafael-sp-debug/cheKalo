"""Prueba manual con una persona presente: un cobro real de $0.01.

Uso: python -m chekalo.cobros.probar   (necesita PEY_MODO=real y PEY_API_KEY en .env)
No lo importa la app.
"""
from __future__ import annotations

import asyncio
import getpass
import re
import secrets
import sys
import time
import uuid
from typing import Optional

from chekalo import config
from chekalo.cobros.pey import PeyCliente, PeyError, PeyIncierto, PeyRechazo, Transaccion

MONTO_CENTAVOS = 1  # fijo a propósito: este script nunca cobra otra cifra
INTERVALO_SEGUNDOS = 10
ESPERA_MAXIMA_SEGUNDOS = 7 * 60
SALIDA_RECHAZO = 1
SALIDA_INCIERTO = 3


def _pesos(centavos: Optional[int]) -> str:
    return "no viene" if centavos is None else f"${centavos / 100:.2f}"


async def _esperar_pago(cliente: PeyCliente, transaction_id: str) -> tuple[str, Optional[Transaccion]]:
    limite = time.monotonic() + ESPERA_MAXIMA_SEGUNDOS
    estado = "PENDING"
    transaccion: Optional[Transaccion] = None
    while time.monotonic() < limite:
        await asyncio.sleep(INTERVALO_SEGUNDOS)
        try:
            transaccion = await cliente.consultar(transaction_id)
            estado = transaccion.estado
        except PeyError as e:
            print(f"  consulta fallida ({e.codigo}): {e}")
            continue
        print(f"  estado: {estado}")
        if estado == "PAID":
            break
    return estado, transaccion


async def _envio_incierto(cliente: PeyCliente, clave: str, creado_en: int, error: PeyError) -> int:
    print(f"No se sabe si el cobro salió ({error.codigo}): {error}")
    print("NO vuelvas a correr esta prueba: podrías cobrar dos veces. Revisa la app del banco.")
    try:
        hallada = await cliente.buscar_por_clave(clave, creado_en)
    except PeyError as e:
        print(f"La búsqueda por clave {clave} tampoco pudo confirmarlo ({e.codigo}): {e}")
    else:
        if hallada is None:
            print(f"Búsqueda por {clave}: NO aparece en la lista (puede tardar en aparecer).")
        else:
            print(f"Búsqueda por {clave}: aparece con estado {hallada.estado} (transactionId {hallada.id})")
    return SALIDA_INCIERTO


async def _probar(cfg: config.Config, telefono: str) -> int:
    clave = f"probar-{uuid.uuid4().hex[:12]}"
    async with PeyCliente(cfg.pey_api_key, "prueba-manual") as cliente:
        creado_en = int(time.time())
        try:
            enviado = await cliente.enviar_push(
                cobro_id=secrets.randbelow(8_999_999) + 1, cobro_clave=clave, telefono=telefono,
                monto_centavos=MONTO_CENTAVOS, concepto="Prueba cheKalo")
        except PeyIncierto as e:
            return await _envio_incierto(cliente, clave, creado_en, e)
        except PeyRechazo as e:
            print(f"El cobro no salió ({e.codigo}): {e}")
            return SALIDA_RECHAZO
        except PeyError as e:
            return await _envio_incierto(cliente, clave, creado_en, e)
        print(f"transactionId: {enviado.transaction_id}")
        print("Aprueba el cobro en tu app del banco.")
        estado, transaccion = await _esperar_pago(cliente, enviado.transaction_id)
        print("Resultado:", "PAGADO" if estado == "PAID" else f"sigue {estado} tras 7 minutos")
        if estado == "PAID" and transaccion is not None:
            print(f"Monto: {_pesos(transaccion.monto_centavos)}  Base: {_pesos(transaccion.base_centavos)}"
                  f"  Comisión: {_pesos(transaccion.comision_centavos)}")
        try:
            hallada = await cliente.buscar_por_clave(clave, creado_en)
        except PeyError as e:
            print(f"La búsqueda por clave falló ({e.codigo}): {e}")
            return 1
    if hallada is None:
        print(f"Búsqueda en GET /transaction/api-key por {clave}: NO aparece en la lista")
    else:
        print(f"Búsqueda en GET /transaction/api-key por {clave}: aparece con estado {hallada.estado}")
    return 0 if estado == "PAID" else 1


def principal() -> int:
    cfg = config.cargar()
    if cfg.pey_modo != "real":
        print("Esta prueba exige PEY_MODO=real; no se envió nada.")
        return 2
    telefono = getpass.getpass("Teléfono de 10 dígitos (no se muestra): ").strip()
    if not re.fullmatch(r"[0-9]{10}", telefono):
        print("El teléfono debe tener 10 dígitos; no se envió nada.")
        return 2
    respuesta = input(f"Se enviará un cobro de $0.01 a ••••{telefono[-4:]}. ¿Continuar? (s/N) ")
    if respuesta.strip().lower() != "s":
        print("Cancelado; no se envió nada.")
        return 2
    return asyncio.run(_probar(cfg, telefono))


if __name__ == "__main__":
    sys.exit(principal())
