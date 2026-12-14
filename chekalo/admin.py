"""Alta de proveedor por consola.

    python -m chekalo.admin crear-proveedor --nombre "Abarrotes X" --cuenta-llave
    python -m chekalo.admin crear-proveedor --nombre "Abarrotes X" --cuenta-pey ID
"""
from __future__ import annotations

import argparse
import time

from chekalo import config, db
from chekalo.pedidos.accesos import crear_invitacion


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m chekalo.admin")
    comandos = parser.add_subparsers(dest="comando", required=True)
    alta = comandos.add_parser("crear-proveedor", help="crea un proveedor e imprime su invitación")
    alta.add_argument("--nombre", required=True)
    cuenta = alta.add_mutually_exclusive_group(required=True)
    cuenta.add_argument("--cuenta-llave", action="store_true",
                        help="el dinero llega a la cuenta ligada a la llave de Pey")
    cuenta.add_argument("--cuenta-pey", metavar="ID", help="bankAccountId registrado en Pey")
    args = parser.parse_args(argv)

    nombre, cuenta_pey = args.nombre.strip(), (args.cuenta_pey or "").strip() or None
    if not nombre:
        parser.error("--nombre no puede ir vacío")
    if args.cuenta_pey is not None and cuenta_pey is None:
        parser.error("--cuenta-pey no puede ir vacío")
    cfg = config.cargar()
    if not cfg.telegram_bot_usuario:
        parser.error("falta TELEGRAM_BOT_USUARIO en .env para armar el enlace")

    db.preparar(cfg.ruta_bd)
    con = db.conectar(cfg.ruta_bd)
    try:
        with db.transaccion(con):
            proveedor_id = con.execute(
                "INSERT INTO proveedores (nombre, usa_cuenta_de_llave, pey_bank_account_id, creado_en)"
                " VALUES (?,?,?,?)", (nombre, int(args.cuenta_llave), cuenta_pey, int(time.time()))).lastrowid
            token = crear_invitacion(con, proveedor_id, "PROVEEDOR")
    finally:
        con.close()
    print(f"Proveedor {proveedor_id} creado: {nombre}")
    print(f"Invitación (un uso, 48 h): https://t.me/{cfg.telegram_bot_usuario}?start=p_{token}")


if __name__ == "__main__":
    main()
