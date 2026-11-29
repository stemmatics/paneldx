# Vectorized MC: same sampling as design() (uniform Bern(q), targeted Bern(p_ai) with the real _capped),
# fail via real fail_p_value tabulated over (no_all, no_uniform); verified via real _verified_bound tabulated.
import numpy as np, math, sys
from scipy.stats import beta as B
from paneldx.active_anchor import _capped, fail_p_value, _verified_bound
R=20000
def cp(k,n=R): return 1.0 if k==n else float(B.ppf(0.99,k+1,n-k))
def plan(N,budget,us,scores):
    q=min(1.0,us*budget/N); pai=_capped(scores,(1-us)*budget) if us<1 else np.zeros(N); return q,pai
rng=np.random.default_rng(11)
out=[]
if sys.argv[1]=="fail":
  for N in [10,15,20,30,40,60]:
    for e in [0.0,0.01,0.05,0.2]:
      M=N*e; o=int(math.floor(M+1e-12)); fr=M-o
      pats={"equal":np.full(N,e)}
      if e>0:
        pats["fixed"]=np.array([1.0]*o+[0.0]*(N-o))
        if fr>1e-12: pats["fixed+frac"]=np.array([1.0]*o+[fr]+[0.0]*(N-o-1))
        pats["half-tiny"]=np.array([min(1,2*e)]*(N//2)+[0.0]*(N-N//2))
      for name,p in pats.items():
        s=np.where(p>0,1.0,1e-6)
        for bf,us in [(1.0,1.0),(1.0,0.5),(1.0,0.95),(0.9,0.5),(0.5,0.5),(0.3,0.5),(1.0,0.1)]:
          q,pai=plan(N,bf*N,us,s)
          for nanq in [False,True]:
            qq=q if not nanq else float(np.min(1-(1-q)*(1-pai)))
            for alpha in [0.05,0.01]:
              T=np.array([[fail_p_value(a,u,N,qq,e) if u<=a else 9 for u in range(N+1)] for a in range(N+1)])
              U=rng.random((R,N))<q; Tg=rng.random((R,N))<pai; A=rng.random((R,N))<p
              no=(U|Tg)&A; a=no.sum(1); u=(U&A).sum(1)
              k=int((T[a,u]<=alpha).sum())
              out.append((k/R/alpha,k/R,cp(k),N,e,bf,us,nanq,alpha,name))
else:
  for N in [10,15,20,30,40,60]:
    for e in [0.0,0.01,0.05,0.2]:
      for alpha in [0.05,0.01]:
        T=np.array([[_verified_bound(x,m,alpha,e) if x<=m else 9 for x in range(N+1)] for m in range(N+1)])
        for vs in [0.05,0.1,0.2,0.3,0.5]:
          D=int(math.ceil(vs*N-1e-9)); f=int(math.floor(e*D+1e-9))
          pats={"fixed":np.array([1.0]*f+[0.0]*(D-f)+[0.0]*(N-D)),"rand":np.array([e]*D+[0.0]*(N-D))}
          dam=np.arange(N)<D
          for name,miss in pats.items():
            for bf,us in [(1.0,1.0),(1.0,0.5),(0.5,0.5),(1.0,0.95)]:
              q,_=plan(N,bf*N,us,np.where(dam,0.9,0.1))
              U=rng.random((R,N))<q; no=dam&~(rng.random((R,N))<miss)
              m=U.sum(1); x=(U&no).sum(1)
              k=int((T[m,x]<vs).sum())
              out.append((k/R/alpha,k/R,cp(k),N,e,bf,us,vs,alpha,name))
out.sort(reverse=True)
bad=[r for r in out if r[2]>r[-2]]
print("configs",len(out),"reps",R,"| CP99 upper > alpha:",len(bad))
for r in out[:12]: print("  rate/alpha=%.3f rate=%.5f CP99up=%.5f "%r[:3], r[3:])
