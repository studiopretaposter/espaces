"""Espace client Prêt à Poster : génère site/<slug>/ (index.html + media/) à partir d'un spec JSON.
Usage : python3 build_espace.py spec.json
"""
import json, os, shutil, sys, html, hashlib, datetime as dt
from PIL import Image, ImageOps

HERE = os.path.dirname(os.path.abspath(__file__))
spec = json.load(open(sys.argv[1]))
ROOT = os.path.join(HERE, 'site', spec['client']['slug'])
MED = os.path.join(ROOT, 'media')
# Secours : si un fichier source a disparu, on reprend le média déjà publié pour le même post
FALLBACK = {}
_idx = os.path.join(ROOT, 'index.html')
if os.path.exists(_idx) and os.path.exists(MED):
    _t = open(_idx, encoding='utf-8').read()
    _a = _t.find('const DATA = ')
    if _a >= 0:
        _old = json.JSONDecoder().raw_decode(_t[_a + 13:])[0]
        _byid = {o['id']: o for o in _old.get('items', [])}
        _keep = os.path.join('/tmp', 'old_media_' + spec['client']['slug']); shutil.rmtree(_keep, ignore_errors=True); os.makedirs(_keep)
        for it in spec['items']:
            o = _byid.get(it['id'])
            if not o: continue
            for k, src in enumerate(it['media']):
                if not os.path.exists(src) and k < len(o.get('media', [])):
                    f = os.path.join(ROOT, o['media'][k]['file']); dst = os.path.join(_keep, os.path.basename(f))
                    if os.path.exists(f): shutil.copy(f, dst); FALLBACK[src] = dst
            c = it.get('cover')
            if c and not os.path.exists(c) and o.get('poster'):
                f = os.path.join(ROOT, o['poster']); dst = os.path.join(_keep, os.path.basename(f))
                if os.path.exists(f): shutil.copy(f, dst); FALLBACK[c] = dst
        op, sp = _old.get('profile', {}), spec.get('profile', {})
        for k, c in enumerate(sp.get('covers', [])):
            if not os.path.exists(c['file']) and k < len(op.get('covers', [])):
                f = os.path.join(ROOT, op['covers'][k]['file']); dst = os.path.join(_keep, os.path.basename(f))
                if os.path.exists(f): shutil.copy(f, dst); FALLBACK[c['file']] = dst
        if sp.get('photo') and not os.path.exists(sp['photo']) and op.get('photo'):
            f = os.path.join(ROOT, op['photo']); dst = os.path.join(_keep, os.path.basename(f))
            if os.path.exists(f): shutil.copy(f, dst); FALLBACK[sp['photo']] = dst
if os.path.exists(MED): shutil.rmtree(MED)
os.makedirs(MED)


def add(src, thumb_w=None):
    src = src if os.path.exists(src) else FALLBACK.get(src, src)
    ext = os.path.splitext(src)[1].lower()
    h = hashlib.md5(open(src, 'rb').read()).hexdigest()[:10]
    if ext in ('.jpg', '.jpeg', '.png'):
        name = f'{h}.jpg'
        if not os.path.exists(os.path.join(MED, name)):
            im = ImageOps.exif_transpose(Image.open(src))
            if im.mode in ('RGBA', 'LA', 'P'):
                im = im.convert('RGBA'); bg = Image.new('RGB', im.size, (250, 246, 240)); bg.paste(im, mask=im.split()[-1]); im = bg
            im = im.convert('RGB')
            if max(im.size) > 1440: im.thumbnail((1440, 1920))
            im.save(os.path.join(MED, name), quality=88, optimize=True)
        return f'media/{name}'
    name = f'{h}{ext}'; shutil.copy(src, os.path.join(MED, name)); return f'media/{name}'


items = []
for it in spec['items']:
    it = dict(it)
    it['media'] = [{'file': add(m), 'video': m.lower().endswith('.mp4')} for m in it['media']]
    if it.get('cover'): it['poster'] = add(it['cover'])
    items.append(it)
items.sort(key=lambda i: i['date'])

# semaines (lundi)
weeks = {}
for it in items:
    d = dt.date.fromisoformat(it['date']); mon = d - dt.timedelta(days=d.weekday())
    weeks.setdefault(mon.isoformat(), []).append(it['id'])
MOIS = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
wl = []
for k in sorted(weeks):
    d = dt.date.fromisoformat(k)
    wl.append({'id': k, 'label': f'Sem. du {d.day}{"er" if d.day == 1 else ""} {MOIS[d.month - 1]}', 'items': weeks[k]})

prof = dict(spec.get('profile', {}))
if prof.get('photo'): prof['photo'] = add(prof['photo'])
prof['covers'] = [{'label': c['label'], 'file': add(c['file'])} for c in prof.get('covers', [])]

# rappels agenda (.ics) : une alerte 30 min avant chaque publication datée avec une heure
import re
ev = []
for it in items:
    if it.get('remind') is False: continue
    m = re.search(r'(\d{1,2})h(\d{2})?', it.get('label', ''))
    if not m: continue
    d = it['date'].replace('-', ''); hh = int(m.group(1)); mm = int(m.group(2) or 0)
    tu = spec['client'].get('tone', 'tu') == 'tu'
    url = spec['client'].get('url', '')
    desc = (('Ouvre ton espace : ' if tu else 'Ouvrez votre espace : ') + url + '#pubs') if url else ''
    clean = lambda x: x.replace('\\', '\\\\').replace(',', '\\,').replace(';', '\\;').replace('\n', '\\n')
    ev.append('\r\n'.join(['BEGIN:VEVENT', f"UID:{spec['client']['slug']}-{it['id']}@pretaposter", f'DTSTAMP:{dt.datetime.utcnow():%Y%m%dT%H%M%SZ}',
        f'DTSTART:{d}T{hh:02d}{mm:02d}00', 'DURATION:PT15M', 'SUMMARY:' + clean(f"📲 À publier : {it['type']} · {it['title']}"),
        'DESCRIPTION:' + clean(desc), 'BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + clean(f"À publier : {it['title']}"), 'TRIGGER:-PT30M', 'END:VALARM', 'END:VEVENT']))
if ev:
    open(os.path.join(ROOT, 'rappels.ics'), 'w', newline='').write('\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Pret a Poster//Espace//FR', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:Prêt à Poster · ' + spec['client']['name']] + ev + ['END:VCALENDAR']) + '\r\n')

data = {k: spec[k] for k in ('client', 'pack', 'contact', 'texts', 'extras', 'kit') if k in spec}
data.update({'items': items, 'weeks': wl, 'profile': prof, 'ics': 'rappels.ics' if ev else ''})
tpl = open(os.path.join(HERE, 'template.html')).read()
out = tpl.replace('/*DATA*/', 'const DATA = ' + json.dumps(data, ensure_ascii=False) + ';').replace('{{TITLE}}', html.escape(spec['client']['name']))
open(os.path.join(ROOT, 'index.html'), 'w').write(out)
for f in ('logo.svg', 'logo.png'):
    if os.path.exists(os.path.join(HERE, 'assets', f)): shutil.copy(os.path.join(HERE, 'assets', f), os.path.join(ROOT, f))
tot = sum(os.path.getsize(os.path.join(MED, f)) for f in os.listdir(MED))
print(ROOT, len(items), 'publications,', tot // 1024 // 1024, 'Mo')
