# Check Hoeffding (1956) Thm 4 as implemented: P(S>=k) <= binomial_tail(k,n,pbar) for k >= n*pbar+1
# Extremal vectors per Hoeffding take values in {0, a, 1}; search those exhaustively + random vectors.
import numpy as np, itertools
from paneldx.active_anchor import binomial_tail, independent_trials_tail
def pb(p):
    d=np.zeros(len(p)+1); d[0]=1
    for x in p:
        d[1:]=d[1:]*(1-x)+d[:-1]*x; d[0]*=(1-x)
    return d
worst=0; worst_cfg=None; viol=[]
for n in list(range(1,31))+[40,50,60]:
    for z in range(n+1):
        for o in range(n+1-z):
            r=n-z-o
            for a in ([0.5] if r==0 else np.linspace(0.005,0.995,40)):
                p=np.array([0.0]*z+[1.0]*o+[a]*r)
                pbar=p.mean(); d=pb(p); tail=np.cumsum(d[::-1])[::-1]
                for k in range(n+1):
                    if k>=n*pbar+1:
                        b=binomial_tail(k,n,pbar)
                        if tail[k]>b*(1+1e-9)+1e-15: viol.append((n,z,o,a,k,tail[k],b))
                        rat=tail[k]/b if b>0 else 0
                        if rat>worst: worst=rat; worst_cfg=(n,z,o,a,k,tail[k],b)
print("violations",len(viol), viol[:5]); print("max ratio tail/bound",worst,worst_cfg)
# random vectors, and also check the function with mean_p = e >= pbar
rng=np.random.default_rng(1); v2=0
for _ in range(20000):
    n=rng.integers(1,61); p=rng.random(n)**rng.uniform(0.2,6)
    if rng.random()<0.3: p=(rng.random(n)<rng.random()).astype(float)
    e=min(0.49,p.mean()+rng.uniform(0,0.05)) if p.mean()<0.49 else None
    if e is None: continue
    d=pb(p); tail=np.cumsum(d[::-1])[::-1]
    for k in range(n+1):
        if tail[k]>independent_trials_tail(k,n,e)*(1+1e-9)+1e-15: v2+=1
print("random-vector violations of independent_trials_tail:",v2)
# How conservative is returning 1 for k in (n*pbar, n*pbar+1)? sup over vectors of P(S>=k)
for n,e in [(20,0.05),(50,0.05),(60,0.01),(30,0.2)]:
    k=int(np.floor(n*e))+1
    if k>=n*e+1: continue
    best=0
    for o in range(k):
        for r in range(1,n-o+1):
            a=(n*e-o)/r
            if 0<a<=1:
                d=pb(np.array([1.0]*o+[a]*r+[0.0]*(n-o-r))); best=max(best,d[k:].sum())
    print(f"n={n} e={e}: k={k} in (ne, ne+1): code returns 1, sup over {{0,a,1}} vectors of P(S>=k)={best:.3f}")
