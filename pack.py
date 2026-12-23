"""PONER MODS EN EL PACK DE HHC ENTRE VARIOS (23-12-2026). Solo hace falta Python 3 y git.

Desde la carpeta de este repo (git clone https://github.com/oscar-GUS/hhc-modpack.git):

    python pack.py ver                                   que mods lleva el pack publicado
    python pack.py traer "<instancia>/.minecraft"        pone en tu instancia lo que otros hayan publicado, con el juego cerrado
    python pack.py subir "lo que cambia" mimod-1.2.0.jar [otro.jar]     publica SOLO esos mods
    python pack.py quitar "por que" <id del mod>         saca un mod del pack

Cada uno sube solo lo suyo encima de lo que haya publicado, asi que nadie pisa lo de otro. Se niega a subir una version igual o mas
vieja que la publicada, y a meter dos mods con las mismas clases. A los jugadores les llega al volver a abrir el juego.
"""
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.parse
import urllib.request
import zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
WEB = 'https://oscar-gus.github.io/hhc-modpack/'
ACTUALIZADOR = 'hhcactualizador'
# Los tocan los dos: solo salen con mod.py (repo privado del codigo), que antes suma lo del otro. Un jar suelto podria borrar trabajo.
COMUNES = ('hhcteclas', 'hhchud', 'hhccine')


def git(*a, falla=True):
    r = subprocess.run(['git', '-C', AQUI, *a], capture_output=True, encoding='utf-8', errors='replace')
    if falla and r.returncode:
        sys.exit(f'git {a[0]}: {(r.stderr or r.stdout).strip()}')
    return r


def sha(b, alg='sha512'):
    return hashlib.new(alg, b).hexdigest()


def leer(rel):
    with open(os.path.join(AQUI, rel), 'rb') as f:
        return f.read()


def escribir(rel, b):
    with open(os.path.join(AQUI, rel), 'wb') as f:
        f.write(b)


def mod(b, nombre):
    """El fabric.mod.json de un jar."""
    try:
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            m = json.loads(z.read('fabric.mod.json').decode('utf-8'), strict=False)
            return {'id': m['id'], 'version': str(m['version'])}
    except (KeyError, ValueError, zipfile.BadZipFile):
        sys.exit(f'{nombre} no es un mod de Fabric.')


def orden(v):
    """1.9.0 < 1.10.0; lo de detras del + solo desempata."""
    base, _, mas = v.partition('+')
    n = [int(x) for x in re.findall(r'\d+', base)]
    while n and n[-1] == 0:
        n.pop()
    return n, [int(x) for x in re.findall(r'\d+', mas)]


def clases(b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        return {n for n in z.namelist() if n.endswith('.class')}


def al_dia():
    """El repo, igual que lo publicado. No toca nada si hay cambios a medias."""
    sucio = [l for l in git('status', '--porcelain', '--untracked-files=no').stdout.splitlines() if l]
    if sucio:
        sys.exit('Hay cambios sin publicar en esta carpeta; no toco nada:\n' + '\n'.join(sucio))
    git('pull', '-q', '--ff-only')
    if git('rev-list', '--count', '@{u}..HEAD').stdout.strip() != '0':
        sys.exit('En esta carpeta hay versiones sin subir. Miralo antes de seguir: git log @{u}..HEAD')
    if not os.path.exists(os.path.join(AQUI, 'hhc.json')):
        sys.exit('El pack todavia no esta publicado: la primera version la saca Oscar.')
    return json.loads(leer('hhc.json'))


def contenido(f):
    """Los bytes de un fichero del pack: los propios estan en el repo; los demas, en Modrinth."""
    if f['url'].startswith('https://cdn.modrinth.com/'):
        r = urllib.request.Request(f['url'], headers={'User-Agent': 'hhc-modpack-publicar/1.0'})
        with urllib.request.urlopen(r, timeout=120) as x:
            b = x.read()
    else:
        b = leer(urllib.parse.unquote(f['url']))
    if sha(b) != f['sha512']:
        sys.exit(f"{f['ruta']}: lo descargado no cuadra")
    return b


def indice(quitar, poner):
    """Lo mismo para las instancias antiguas de packwiz: index.toml y pack.toml. Devuelve los .pw.toml que sobran."""
    cab, *bloques = leer('index.toml').decode().split('[[files]]\n')
    sobran, quedan = [], []
    for b in bloques:
        f = tomllib.loads(b)
        r = f['file']
        nombre = 'mods/' + tomllib.loads(leer(r).decode())['filename'] if f.get('metafile') else r
        if nombre in quitar:
            sobran.append(r)
        else:
            quedan.append((r, b))
    for r, b in poner.items():
        quedan.append((r, f'file = {json.dumps(r, ensure_ascii=False)}\nhash = "{sha(b, "sha256")}"\n\n'))
    return sobran, cab + ''.join('[[files]]\n' + b for _, b in sorted(quedan))


def publica(nota, jars, fuera, forzado):
    pack = al_dia()
    mods = {f['id']: f for f in pack['ficheros'] if f.get('id')}
    quitar, poner, nuevas = [], {}, []
    for ruta in jars:
        nombre = os.path.basename(ruta)
        with open(ruta, 'rb') as f:
            b = f.read()
        m = mod(b, nombre)
        if m['id'] in COMUNES and not forzado:
            sys.exit(f"{m['id']} lo tocais los dos: publicalo con  python mod.py publica {m['id']} \"lo que cambia\"")
        if m['id'] == ACTUALIZADOR and not forzado:
            sys.exit('El actualizador solo lo publica Oscar.')
        if not re.fullmatch(r'[A-Za-z0-9._+-]+\.jar', nombre):
            sys.exit(f'{nombre}: el nombre del jar, sin espacios ni signos raros.')
        ya = mods.get(m['id'])
        if ya:
            if ya['sha512'] == sha(b):
                print(f'{nombre} ya esta publicado')
                continue
            v = mod(contenido(ya), ya['ruta'])['version']
            if orden(m['version']) <= orden(v):
                sys.exit(f"{m['id']}: lo publicado es la {v} y la tuya es la {m['version']}. Parte de lo ultimo y sube el numero de version.")
            quitar.append(ya['ruta'])
        poner['mods/' + nombre] = b
        nuevas.append({'ruta': 'mods/' + nombre, 'sha512': sha(b), 'tam': len(b), 'url': 'mods/' + urllib.parse.quote(nombre), 'id': m['id'],
                       **({'fijo': True} if nombre.startswith('hhc') or ya and ya.get('fijo') else {})})
    for i in fuera:
        if i not in mods or i == ACTUALIZADOR:
            sys.exit(f'No puedo quitar {i}: ' + ('sin el, el pack deja de actualizarse.' if i == ACTUALIZADOR else 'no esta en el pack.'))
        quitar.append(mods[i]['ruta'])
    if not quitar and not poner:
        return None
    quedan = [f for f in pack['ficheros'] if f['ruta'] not in quitar]
    if {f['ruta'].lower() for f in quedan} & {r.lower() for r in poner}:
        sys.exit('Ya hay otro mod con ese nombre de jar en el pack.')
    # Dos mods con las mismas clases rompen el juego al arrancar (por ejemplo, el castillo dentro de hhcteclas y tambien aparte).
    de = {}
    for r, b in [(f['ruta'], leer(urllib.parse.unquote(f['url']))) for f in quedan if f['ruta'].startswith('mods/') and not f['url'].startswith('https:')] + list(poner.items()):
        for c in clases(b):
            if c in de and (r in poner or de[c] in poner):
                sys.exit(f'{r} y {de[c]} llevan las mismas clases ({c}): el juego no arrancaria.')
            de[c] = r
    sobran, idx = indice(quitar, poner)
    pack['ficheros'] = sorted(quedan + nuevas, key=lambda f: f['ruta'])
    pack['version'] += 1
    for r in sobran:
        os.remove(os.path.join(AQUI, r))
    for r, b in poner.items():
        escribir(r, b)
    escribir('index.toml', idx.encode())
    p = leer('pack.toml').decode()
    p = re.sub(r'(?m)^version = ".*"$', f'version = "{pack["version"]}"', p, count=1)
    p = re.sub(r'(?m)^hash = ".*"$', f'hash = "{sha(idx.encode(), "sha256")}"', p, count=1)
    escribir('pack.toml', p.encode())
    escribir('hhc.json', json.dumps(pack, indent=1, ensure_ascii=False).encode())
    toca = ['hhc.json', 'index.toml', 'pack.toml', *sobran, *poner]
    git('add', '--', *toca)
    git('commit', '-q', '-m', f'Version {pack["version"]}: {nota}', '--', *toca)
    r = git('push', '-q', falla=False)
    if r.returncode:
        git('reset', '-q', '--keep', 'HEAD~1')  # solo la version que se acaba de hacer aqui: al_dia() ha visto que no habia nada mas
        if 'rejected' in r.stderr or 'fetch first' in r.stderr:
            return 'otro'
        sys.exit('No se ha podido subir (¿tienes permiso en el repo?): ' + r.stderr.strip())
    return pack['version']


def espera(version):
    """GitHub tarda alrededor de un minuto en servir lo nuevo."""
    fin = time.time() + 300
    while time.time() < fin:
        try:
            with urllib.request.urlopen(f'{WEB}hhc.json?t={int(time.time())}', timeout=15) as x:
                if json.load(x)['version'] >= version:
                    print(f'Publicada la version {version}. A los jugadores les llega al volver a abrir el juego.')
                    return
        except (OSError, ValueError):
            pass
        time.sleep(5)
    sys.exit(f'La version {version} esta en GitHub, pero la web aun no la da. Mira la pestaña Actions del repo.')


def traer(mc):
    """Pone en una instancia de trabajo los mods del pack que falten o que sean mas nuevos. No toca nada mas, ni mete el actualizador."""
    d = os.path.join(mc, 'mods')
    if not os.path.isdir(d):
        sys.exit('No hay carpeta mods en ' + mc)
    hay = {}
    for n in os.listdir(d):
        if n.endswith('.jar'):
            try:
                with zipfile.ZipFile(os.path.join(d, n)) as z:
                    m = json.loads(z.read('fabric.mod.json').decode('utf-8'), strict=False)
                    hay.setdefault(m['id'], []).append((n, str(m['version'])))
            except (KeyError, ValueError, zipfile.BadZipFile):
                pass
    nada = True
    for f in al_dia()['ficheros']:
        i, n = f.get('id'), os.path.basename(f['ruta'])
        if not i or i == ACTUALIZADOR:
            continue
        mios = hay.get(i, [])
        if any(x == n for x, _ in mios) and sha(open(os.path.join(d, n), 'rb').read()) == f['sha512']:
            continue
        b = contenido(f)
        v = mod(b, n)['version']
        if any(orden(x) >= orden(v) for _, x in mios):
            continue  # lo tuyo es mas nuevo (o lo mismo): es lo que estas probando
        nada = False
        try:
            for x, _ in mios:
                os.remove(os.path.join(d, x))
        except PermissionError:
            sys.exit('El juego esta abierto: cierralo y repite.')
        with open(os.path.join(d, n), 'wb') as s:
            s.write(b)
        print(f'puesto {n}' + (f' (quitado {", ".join(x for x, _ in mios)})' if mios else ''))
    print('Ya lo tenias todo.' if nada else 'Hecho.')


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    if a[:1] == ['ver'] and len(a) == 1:
        p = al_dia()
        print(f"version {p['version']}, Minecraft {p['minecraft']}, Fabric {p['fabric']}")
        print('\n'.join(f"{f['id']:32} {os.path.basename(f['ruta'])}" for f in p['ficheros'] if f.get('id')))
    elif a[:1] == ['traer'] and len(a) == 2:
        traer(a[1])
    elif a[:1] in (['subir'], ['quitar']) and len(a) >= 3:
        subir = a[0] == 'subir'
        if subir and any(not x.endswith('.jar') or not os.path.isfile(x) for x in a[2:]):
            sys.exit('Despues de la nota van los .jar, y tienen que existir.')
        for _ in range(4):  # si el otro publica a la vez, se rehace encima de lo suyo
            v = publica(a[1], a[2:] if subir else [], [] if subir else a[2:], '--desde-mod.py' in sys.argv)
            if v != 'otro':
                break
        if v == 'otro':
            sys.exit('No hay manera de subir: hay otro publicando sin parar.')
        if v is None:
            print('No hay nada que publicar.')
        elif '--sin-esperar' in sys.argv:
            print('version', v)
        else:
            espera(v)
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main()
