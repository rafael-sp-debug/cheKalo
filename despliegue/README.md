# Despliegue de cheKalo en Ubuntu 22.04

Un solo proceso (`uvicorn` con un worker) detrás de Caddy, que pone el HTTPS. Sin Docker.
Reemplaza `<dominio>` por el dominio real y `<usuario>/<repo>` por el repositorio de GitHub; ningún valor
real vive en el repositorio.

Antes de empezar necesitas: un VPS con Ubuntu 22.04 y acceso `sudo`; un dominio donde puedas crear un registro A;
acceso de administrador al repositorio en GitHub (privado); acceso al portal de Pey (llave de API); y, si quieres
bot y panel, el token del bot y la clave que usarás para el panel.

Convenciones: el código vive en `/opt/chekalo`, lo ejecuta el usuario de sistema `chekalo` (sin shell) y tú, como
administrador, ejecutas todo lo de ese usuario con `sudo -H -u chekalo <comando>`. Usa siempre rutas absolutas:
tu carpeta actual no importa.

El orden importa: la app se niega a arrancar con una configuración incompleta (por ejemplo `PEY_MODO=real` sin
`PEY_WEBHOOK_SECRET`), así que el `.env` se escribe una sola vez, completo, después de tener el secreto de Pey.

## 1. Servidor, firewall y reloj

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install python3-venv python3-pip git sqlite3 ufw chrony curl
```

Firewall: solo SSH, HTTP y HTTPS. El puerto 8000 no se abre nunca.

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status
```

Reloj (NTP): el webhook rechaza firmas con más de 5 minutos de diferencia.

```bash
sudo systemctl enable --now chrony
chronyc tracking     # "Leap status: Normal"
```

## 2. Usuario, acceso al repositorio privado y código

El usuario `chekalo` tiene su home en `/var/lib/chekalo` (ahí van sus llaves SSH) y el código va aparte, en
`/opt/chekalo`, que creamos vacío y de su propiedad.

```bash
sudo useradd --system --create-home --home-dir /var/lib/chekalo --shell /usr/sbin/nologin chekalo
sudo install -d -o chekalo -g chekalo -m 755 /opt/chekalo
```

Llave de despliegue de solo lectura (deploy key), para que el servidor pueda clonar y hacer `git pull`:

```bash
sudo -H -u chekalo install -d -m 700 /var/lib/chekalo/.ssh
sudo -H -u chekalo ssh-keygen -t ed25519 -N '' -C 'chekalo-deploy' -f /var/lib/chekalo/.ssh/id_ed25519
sudo -H -u chekalo bash -c 'ssh-keyscan github.com >> /var/lib/chekalo/.ssh/known_hosts'
sudo cat /var/lib/chekalo/.ssh/id_ed25519.pub
```

Copia la línea que imprime el último comando. En GitHub: el repositorio, Settings, Deploy keys, Add deploy key;
título `servidor`, pega la llave y **deja sin marcar** "Allow write access". Comprueba el acceso (debe decir
"Hi <usuario>/<repo>! You've successfully authenticated"; el aviso de que GitHub no da shell es normal):

```bash
sudo -H -u chekalo ssh -T git@github.com
```

Clona, crea el entorno virtual y la carpeta de datos:

```bash
sudo -H -u chekalo git clone git@github.com:<usuario>/<repo>.git /opt/chekalo
sudo -H -u chekalo python3 -m venv /opt/chekalo/.venv
sudo -H -u chekalo /opt/chekalo/.venv/bin/pip install -r /opt/chekalo/requirements.txt
sudo -H -u chekalo mkdir -p /opt/chekalo/data
```

## 3. Dominio

En el panel de tu proveedor de dominio crea un registro A: `<dominio>` hacia la IP pública del servidor. Espera a que
propague y comprueba desde cualquier máquina que responde esa IP:

```bash
getent hosts <dominio>
```

## 4. Caddy (HTTPS)

```bash
sudo apt -y install debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt -y install caddy

sudo cp /opt/chekalo/despliegue/Caddyfile /etc/caddy/Caddyfile
sudo systemctl edit caddy
```

En el editor que abre `systemctl edit`, escribe (con tu dominio) **arriba, entre las líneas de comentario del inicio**, y guarda. Todo lo que quede debajo de la línea que dice "Lines below this comment will be discarded" se pierde sin aviso:

```
[Service]
Environment=DOMINIO=<dominio>
```

Comprueba que quedó guardado; debe mostrar tu dominio:

```bash
systemctl show caddy -p Environment
```

```bash
sudo systemctl restart caddy
sudo systemctl status caddy --no-pager
```

El certificado se pide solo; necesita el DNS del paso 3 y los puertos 80 y 443 abiertos. Hasta el paso 8, Caddy
responde 502 porque la app aún no corre; es lo esperado.

## 5. Webhook en Pey

No hace falta que el servidor esté arriba para esto.

1. En el portal de Pey: Developer, y el engranaje junto a la llave.
2. URL del webhook: `https://<dominio>/webhooks/pey`. Guardar.
3. Copia el secreto de firma que muestra el portal (lo pegas en el paso siguiente) y la llave de API.

## 6. Configuración (`.env`)

```bash
sudo -H -u chekalo cp /opt/chekalo/.env.example /opt/chekalo/.env
sudo -H -u chekalo chmod 600 /opt/chekalo/.env
sudo -H -u chekalo nano /opt/chekalo/.env
```

Valores para producción (todos juntos; la app valida el conjunto al arrancar):

- `PEY_MODO=real`, `PEY_API_KEY` y `PEY_WEBHOOK_SECRET` (los dos del paso 5; con `real` son obligatorios).
- `URL_PUBLICA=https://<dominio>` (con `PEY_MODO=falso` no puede empezar con `https://`).
- `COBROS_ACTIVOS=0` hasta que todo esté probado; después `1`.
- `MONTO_MAXIMO_CENTAVOS=100` (centavos; no lo subas sin hablarlo con el banco).
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USUARIO` (sin la @).
- `PANEL_USUARIO` y `PANEL_CLAVE` (una clave larga): las dos o ninguna; vacías, `/panel` responde 404.
- `IA_ACTIVA=0` (con `1` se exige `IA_API_KEY`).
- `VIDEO_URL` (opcional): enlace `https://` al video que la página pública consulta en `/api/publico/config`.
  No viene en `.env.example`; si la quieres, agrega la línea `VIDEO_URL=https://...` al final del `.env`.

El arranque falla con un mensaje que nombra la variable mala, nunca su valor.

## 7. Frontend (solo si existe `frontend/`)

Si el repositorio todavía no trae la carpeta `frontend/`, salta este paso: `/` muestra un aviso de que la página
se está construyendo. Si existe, instala Node 26 LTS (NodeSource) y compila:

```bash
sudo test -d /opt/chekalo/frontend && echo "hay frontend" || echo "sin frontend: salta al paso 8"
curl -fsSL https://deb.nodesource.com/setup_26.x | sudo -E bash -
sudo apt -y install nodejs
node --version     # v26.x
sudo -H -u chekalo bash -c 'cd /opt/chekalo/frontend && npm ci && npm run build'
```

(Alternativa sin repositorio: descarga el binario `node-v26.*-linux-x64.tar.xz` de https://nodejs.org/dist/latest-v26.x/
y descomprímelo en `/usr/local`.) FastAPI sirve `frontend/dist`; las rutas del cliente de React (por ejemplo
`/algo`) devuelven `index.html`. Caddy no necesita cambios.

## 8. Servicio de systemd

```bash
sudo cp /opt/chekalo/despliegue/chekalo.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now chekalo
sudo systemctl status chekalo --no-pager
sudo journalctl -u chekalo -n 50 --no-pager
curl -s http://127.0.0.1:8000/salud     # {"estado":"ok"}
```

El unit reintenta el arranque hasta 5 veces por minuto; si una variable del `.env` está mal, quedará en `failed`:
corrige el `.env` y ejecuta `sudo systemctl reset-failed chekalo && sudo systemctl restart chekalo`.

## 9. Comprobar

Desde tu computadora, no desde el servidor:

```bash
curl -sI https://<dominio>/salud                                   # HTTP/2 200, certificado válido
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://<dominio>/webhooks/pey -d '{}'   # 400
curl -s -o /dev/null -w "%{http_code}\n" https://<dominio>/        # 200
curl -s -m 5 -o /dev/null -w "%{http_code}\n" http://<ip-del-servidor>:8000/salud   # 000: sin respuesta
```

Reinicios: `sudo systemctl restart chekalo` y luego `sudo reboot`; tras cada uno `/salud` debe volver solo.

Manual: con un pago real de $0.01, el aviso debe aparecer como entregado con 200 en "Webhook Logs" del portal
de Pey y el pedido debe quedar como pagado.

## 10. Copia diaria de la base

Agrega la tarea sin borrar las que ya existan y sin duplicarla si repites el comando:

```bash
(sudo -u chekalo crontab -l 2>/dev/null | grep -vF respaldo.sh; echo '17 3 * * * /opt/chekalo/despliegue/respaldo.sh') | sudo -u chekalo crontab -
sudo -u chekalo crontab -l
```

Las copias quedan en `/opt/chekalo/respaldos` y se borran a los 14 días. Descarga una de vez en cuando a otra
máquina: una copia en el mismo disco no sirve si el servidor se pierde. Prueba una restauración:
`sqlite3 copia.db "PRAGMA integrity_check;"` debe responder `ok`.

## 11. Monitor externo

Crea un monitor gratuito (UptimeRobot, Better Stack o similar) que consulte `https://<dominio>/salud` cada
minuto y avise por correo o Telegram si no responde 200. `/salud` acepta GET y HEAD (el método por omisión de
varios monitores). Responde 503 si la base no contesta o si una tarea de fondo (conciliador o bot) murió; en ese
caso revisa `sudo journalctl -u chekalo -n 100`.

## Actualizar

```bash
sudo -H -u chekalo git -C /opt/chekalo pull
sudo -H -u chekalo /opt/chekalo/.venv/bin/pip install -r /opt/chekalo/requirements.txt
# solo si existe /opt/chekalo/frontend:
sudo -H -u chekalo bash -c 'cd /opt/chekalo/frontend && npm ci && npm run build'
sudo -H -u chekalo /opt/chekalo/despliegue/respaldo.sh
sudo systemctl restart chekalo
curl -sI https://<dominio>/salud
```

## Si algo falla

- `systemctl status chekalo` en rojo: `sudo journalctl -u chekalo -n 100`; casi siempre es una variable del `.env`.
- `/salud` responde 503 con `tareas caidas: bot`: el token del bot está mal o lo revocaron. En el journal sale
  `InvalidToken` (el token aparece como `***`). Corrige `TELEGRAM_BOT_TOKEN` y reinicia; el resto (página, webhook,
  conciliador) sigue funcionando mientras tanto.
- El webhook responde 503: falta `PEY_WEBHOOK_SECRET`. Responde 400 con un pago real: revisa que el secreto sea el
  del portal y que el reloj esté sincronizado (`chronyc tracking`).
- Caddy no consigue certificado: el DNS aún no apunta al servidor o el 80/443 está cerrado.
- `git clone` pide contraseña o dice "Permission denied (publickey)": la deploy key no está en el repositorio
  correcto; repite `sudo -H -u chekalo ssh -T git@github.com`.
