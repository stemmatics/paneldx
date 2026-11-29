# Exact P(false verified): theta=D/N >= verify_share, misses averaging <= e over damaged, false alarms 0,
# all answered. u_asked ~ Bin(N,q); u_no = sum over damaged of U_i*B_i.
import numpy as np, math
from paneldx.active_anchor import _verified_bound
def joint(N,miss_d,q):
    # (m, x) distribution; correct IDs contribute to m only
    D=np.zeros((N+1,N+1)); D[0,0]=1
    nd=len(miss_d)
    for i in range(N):
        new=D*(1-q)
        if i<nd:
            r=1-miss_d[i]
            new[1:,1:]+=D[:-1,:-1]*q*r
            new[1:,:]+=D[:-1,:]*q*(1-r)
        else:
            new[1:,:]+=D[:-1,:]*q
        D=new
    return D
cache={}
def table(N,alpha,e):
    key=(N,alpha,e)
    if key not in cache:
        cache[key]=np.array([[_verified_bound(x,m,alpha,e) if x<=m else 9 for x in range(N+1)] for m in range(N+1)])
    return cache[key]
res=[]
for N in [10,15,20,30,40,50,60,100]:
  for e in [0.0,0.01,0.05,0.2]:
    for alpha in [0.05,0.01]:
      T=table(N,alpha,e)
      for vs in sorted(set([0.02,0.05,0.1,0.15,0.2,0.3,0.4,0.5]+[d/N for d in range(1,N//2+1)])):
        D=int(math.ceil(vs*N-1e-9)); theta=D/N
        pats=[("rand e",np.full(D,e))]
        f=int(math.floor(e*D+1e-9))
        pats.append((f"fixed {f}/{D}",np.array([1.0]*f+[0.0]*(D-f))))
        if f<D and e*D-f>1e-9: pats.append(("fixed+frac",np.array([1.0]*f+[e*D-f]+[0.0]*(D-f-1))))
        for name,miss in pats:
          for q in [0.1,0.2,0.3,0.5,0.7,0.9,1.0]:
            J=joint(N,miss,q)
            P=float(J[T<vs].sum())
            res.append((P/alpha,P,N,e,alpha,vs,theta,q,name))
res.sort(reverse=True)
print("configs",len(res))
for r in res[:15]: print("  ratio=%.4f P=%.5f N=%d e=%g alpha=%g vs=%.3f theta=%.3f q=%g %s"%r)
