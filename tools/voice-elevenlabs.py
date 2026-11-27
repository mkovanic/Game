# Slovenský dabing cez ElevenLabs (platené – kredity účtu; angličtina ostáva edge-tts).
#   node tools-export.mjs > lines.json
#   python3 tools/voice-elevenlabs.py lines.json --sample OUT      # 1 replika na postavu (ukážka)
#   python3 tools/voice-elevenlabs.py lines.json --all             # celá slovenčina -> dist/voice/sk-*.mp3 + manifest
#   python3 tools/voice-elevenlabs.py lines.json --redo k1 k2 …    # pregenerovať vybrané repliky (zmaže ich z cache)
# Kľúč: ~/.elevenlabs-key (mimo repozitára). Obsadenie: tools/voice-cast.json (hlasy z knižnice ElevenLabs).
# Každá vygenerovaná replika sa uloží do .voice-cache/sk/<kľúč>.mp3 – opakované spustenie neplatí znova.
import json, os, sys, subprocess, tempfile, time, hashlib, urllib.request, urllib.error
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'dist', 'voice'); MAN = os.path.join(ROOT, 'src', 'voice-manifest.json')
CACHE = os.path.join(ROOT, '.voice-cache', 'sk'); os.makedirs(CACHE, exist_ok=True)
CAST = json.load(open(os.path.join(ROOT, 'tools', 'voice-cast.json')))
KEY = open(os.path.expanduser('~/.elevenlabs-key')).read().strip()
MODEL = os.environ.get('EL_MODEL', 'eleven_v4')
API = 'https://api.elevenlabs.io/v1'
SLOTS = 10  # Starter: max. 10 hlasov naraz v účte

def norm(t):  # skratky a čísla tak, ako sa vyslovujú
    for a, b in [('„', ''), ('“', ''), ('”', ''), ('"', ''), ('ŠtB', 'eštébé'), ('VPN', 'vépéen'), ('SNP', 'esenpé'),
                 ('ČSSR', 'čéeseser'), ('VB', 'vébé'), ('od 12:00 do 14:00', 'od dvanástej do štrnástej'),
                 ('22:00', 'dvadsaťdva nula nula'), ('11:50', 'jedenásť päťdesiat'), ('Grüß Gott', 'Grýs Got'),
                 ('Willkommen', 'Vilkomen')]:
        t = t.replace(a, b)
    return t

def req(method, path, body=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(API + path, data=data, method=method,
                               headers={'xi-api-key': KEY, 'Content-Type': 'application/json'})
    for i in range(4):
        try:
            with urllib.request.urlopen(r, timeout=120) as f:
                b = f.read(); return b if raw else json.loads(b or b'{}')
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors='replace')[:300]
            if e.code in (429, 500, 502, 503) and i < 3: time.sleep(3 + 4 * i); continue
            raise RuntimeError(f'{method} {path}: {e.code} {msg}')

# hlasy z knižnice treba mať v účte; pri limite 10 sa pridávajú/odoberajú podľa potreby
added = {}  # who -> voice_id v účte
def mine():
    return {v['voice_id']: v for v in req('GET', '/voices')['voices'] if v.get('category') != 'premade'}
def ensure(who):
    if who in added: return added[who]
    c = CAST[who]; acc = mine()
    if c['voice_id'] in acc: added[who] = c['voice_id']; return c['voice_id']
    while len(acc) >= SLOTS:  # uvoľniť slot – hlas, ktorý teraz netreba
        vid = next((v for v in acc if v not in added.values()), next(iter(acc)))
        req('DELETE', f'/voices/{vid}'); acc.pop(vid)
        for k in [k for k, v in added.items() if v == vid]: added.pop(k)
    r = req('POST', f"/voices/add/{c['public_owner_id']}/{c['voice_id']}", {'new_name': f"sviecky-{who}"})
    added[who] = r['voice_id']; return r['voice_id']

def tts(text, who, mp3):
    vid = ensure(who)
    body = {'text': norm(text), 'model_id': MODEL, 'language_code': 'sk'}
    try: audio = req('POST', f'/text-to-speech/{vid}?output_format=mp3_44100_128', body, raw=True)
    except RuntimeError as e:
        if 'language' not in str(e): raise
        body.pop('language_code'); audio = req('POST', f'/text-to-speech/{vid}?output_format=mp3_44100_128', body, raw=True)
    open(mp3, 'wb').write(audio)

def clip(l):  # replika z cache, inak vygenerovať (platené)
    p = os.path.join(CACHE, l['key'] + '.mp3'); meta = p + '.json'
    sig = hashlib.sha1(f"{MODEL}|{CAST[l['who']]['voice_id']}|{l['sk']}".encode()).hexdigest()
    if os.path.exists(p) and os.path.exists(meta) and json.load(open(meta)).get('sig') == sig: return p
    tts(l['sk'], l['who'], p); json.dump({'sig': sig, 'who': l['who'], 'chars': len(norm(l['sk']))}, open(meta, 'w'))
    print('  +', l['key'], l['who'], len(l['sk']), 'znakov', flush=True); return p

def ff(*a): subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', *a], check=True)
def dur(p): return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p]))
AF = 'aresample=44100,loudnorm=I=-16:TP=-1.5:LRA=11,apad=pad_dur=0.5'
ENC = ['-c:a', 'libmp3lame', '-b:a', '96k', '-ar', '44100', '-ac', '1']

def credits():
    s = req('GET', '/user/subscription'); return s['character_limit'] - s['character_count']

def main():
    lines = json.load(open(sys.argv[1])); tmp = tempfile.mkdtemp(); left = credits()
    if '--redo' in sys.argv:
        for k in sys.argv[sys.argv.index('--redo') + 1:]:
            for f in (k + '.mp3', k + '.mp3.json'):
                if os.path.exists(os.path.join(CACHE, f)): os.remove(os.path.join(CACHE, f))
        sys.argv.append('--all')
    if '--sample' in sys.argv:
        out = sys.argv[sys.argv.index('--sample') + 1]; os.makedirs(out, exist_ok=True)
        pick = {}
        for l in lines:  # pre každú postavu replika najbližšie k ~85 znakom
            if abs(len(l['sk']) - 85) < abs(len(pick.get(l['who'], {'sk': 'x' * 999})['sk']) - 85): pick[l['who']] = l
        for who in sorted(pick, key=lambda w: list(CAST).index(w)):
            l = pick[who]; ff('-i', clip(l), '-af', AF, *ENC, f"{out}/{list(CAST).index(who) + 1:02d}-{who}.mp3")
        print('kredity:', left, '->', credits()); return
    man = json.load(open(MAN)); man = {k: v for k, v in man.items() if not k.startswith('sk/')}
    for ch in dict.fromkeys(l['ch'] for l in lines):
        pos = 0.0; lst = []
        for i, l in enumerate(x for x in lines if x['ch'] == ch):
            wav = f'{tmp}/{ch}-{i}.wav'; ff('-i', clip(l), '-af', AF, '-ar', '44100', '-ac', '1', wav)
            d = dur(wav); man[f"sk/{l['key']}"] = [f'sk-{ch}.mp3', round(pos, 3), round(d - 0.45, 3)]
            pos += d; lst.append(f"file '{wav}'")
        open(f'{tmp}/{ch}.txt', 'w').write('\n'.join(lst))
        ff('-f', 'concat', '-safe', '0', '-i', f'{tmp}/{ch}.txt', *ENC, f'{OUT}/sk-{ch}.mp3')
        print('sk', ch, round(pos), 's', flush=True)
    json.dump(man, open(MAN, 'w'))
    print('kredity:', left, '->', credits())

main()
