# NEO 홍보 영상용 배경음악 (직접 합성, 36초, 104 BPM, Am-F-C-G)
import numpy as np, wave, sys
SR, DUR, BPM = 44100, 36.0, 104
beat = 60 / BPM
n = int(SR * DUR); t = np.arange(n) / SR
L = np.zeros(n); R = np.zeros(n)
def hz(m): return 440 * 2 ** ((m - 69) / 12)
def env(length, a, r):
    e = np.ones(length); a = min(int(a*SR), length); r = min(int(r*SR), length)
    e[:a] = np.linspace(0, 1, a); e[length-r:] *= np.linspace(1, 0, r); return e
def add(sig, start, pan=0.0, gain=1.0):
    s = int(start*SR); e = min(n, s+len(sig)); sig = sig[:e-s]*gain
    a = (pan + 1) * np.pi / 4                      # 같은 크기로 들리는 좌우 배치
    L[s:e] += sig*np.cos(a); R[s:e] += sig*np.sin(a)
chords = [[57,60,64],[53,57,60],[48,52,55,60],[55,59,62]]  # Am F C G
bar = 4*beat
# 패드
for i in range(int(DUR/bar)+1):
    c = chords[i % 4]; st = i*bar; ln = int(bar*SR*1.05); tt = np.arange(ln)/SR
    for k, m in enumerate(c):
        f = hz(m)
        w = sum(np.sin(2*np.pi*f*d*tt + k) for d in (0.997, 1.0, 1.004)) / 3
        add(w*env(ln, .6, .6)*0.07, st, pan=(k-1)*0.4)
    b = hz(c[0]-24); tt2 = np.arange(int(bar*SR))/SR
    add(np.sin(2*np.pi*b*tt2)*env(len(tt2), .02, .3)*0.16, st)
# 아르페지오 (6초부터)
for i in range(int(DUR/(beat/2))):
    st = i*beat/2
    if st < 4.6 or st > DUR-2: continue
    c = chords[int(st//bar) % 4]; m = (c + [c[0]+12])[i % 4] + 12
    ln = int(0.35*SR); tt = np.arange(ln)/SR
    w = (np.sin(2*np.pi*hz(m)*tt) + 0.3*np.sin(4*np.pi*hz(m)*tt)) * np.exp(-tt*9)
    add(w*0.07, st, pan=0.35 if i % 2 else -0.35)
# 킥·하이햇 (9.2초부터)
rng = np.random.default_rng(7)
for i in range(int(DUR/beat)):
    st = i*beat
    if st < 9.2 or st > DUR-3.6: continue
    ln = int(0.25*SR); tt = np.arange(ln)/SR
    kick = np.sin(2*np.pi*(50+90*np.exp(-tt*30))*tt) * np.exp(-tt*14)
    add(kick*0.33, st)
    hl = int(0.05*SR); hat = rng.standard_normal(hl) * np.exp(-np.arange(hl)/SR*80)
    hat = np.diff(np.concatenate([[0], hat]))
    add(hat*0.035, st + beat/2, pan=0.2)
mix = np.stack([L, R], 1)
fade = np.ones(n); fi = int(1.0*SR); fo = int(2.5*SR)
fade[:fi] = np.linspace(0, 1, fi); fade[-fo:] = np.linspace(1, 0, fo)
mix *= fade[:, None]
mix = np.tanh(mix * 1.2); mix /= np.abs(mix).max() / 0.8
with wave.open(sys.argv[1], 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix * 32767).astype('<i2').tobytes())
