# Exact worst-case P(fail) on a correct key, over ANY AI (even one that knows realized answers):
# fail is monotone in no_all, and no_all <= S_all, so take no_all = S_all (AI asks every ID that would say no).
import numpy as np, itertools, sys
from paneldx.active_anchor import independent_trials_tail
def joint(p,q):
    N=len(p); D=np.zeros((N+1,N+1)); D[0,0]=1  # D[u,s]
    for x in p:
        new=D*(1-x)
        new[0:,1:]+= D[:, :-1]*x*(1-q)      # said no, not in uniform
        new[1:,1:]+= D[:-1,:-1]*x*q          # said no, in uniform
        D=new
    return D
def pfail(D,N,q,e,alpha):
    Tu=np.array([independent_trials_tail(k,N,q*e) for k in range(N+1)])
    Ta=np.array([independent_trials_tail(k,N,e) for k in range(N+1)])
    F=np.minimum(1,2*np.minimum(Tu[:,None],Ta[None,:]))<=alpha
    return float(D[F].sum())
res=[]
Ns=[10,12,15,20,25,30,40,50,60]; qs=[0.05,0.1,0.2,0.3,0.4,0.5,0.6,0.7,0.8,0.9,0.95,0.99,1.0]
for N in Ns:
  for e in [0.0,0.01,0.05,0.2]:
    vecs=[]
    M=N*e
    for o in range(int(np.floor(M+1e-12))+1):
        rem=M-o
        if rem<1e-12: vecs.append(("ones=%d"%o,np.array([1.0]*o+[0.0]*(N-o)))); continue
        for r in sorted(set([1,2,3,5,8,int(np.ceil(rem)),int(np.ceil(rem))+1,N//4,N//2,N-o])):
            if r<1 or r>N-o: continue
            a=rem/r
            if a>1: continue
            vecs.append((f"ones={o},r={r},a={a:.3g}",np.array([1.0]*o+[a]*r+[0.0]*(N-o-r))))
    for name,p in vecs:
        for q in qs:
            D=joint(p,q)
            for alpha in [0.05,0.01]:
                res.append((pfail(D,N,q,e,alpha)/alpha,N,e,q,alpha,name))
res.sort(reverse=True)
print("max P(fail)/alpha over",len(res),"configs:")
for r in res[:15]: print("  ratio=%.4f N=%d e=%g q=%g alpha=%g %s"%r)
