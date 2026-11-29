# (a) Default seed=0: the uniform sample is a fixed function of (sorted IDs, N, budget). With fixed disputes,
#     the verdict is deterministic; a dispute set overlapping the seed-0 uniform sample fails with certainty.
import numpy as np, math
from paneldx.active_anchor import design, estimate, FAIL, VERIFIED, binomial_tail
N,e,alpha=60,0.2,0.05
ids=[f"id{i:03d}" for i in range(N)]
d=design(ids,None,budget=30,seed=0)
U=np.flatnonzero(d.uniform); D=int(math.floor(e*N))
disputed=set(U[:D])          # 12 fixed false alarms (mean exactly e), all inside the seed-0 uniform sample
ans={ids[i]:(i in disputed) for i in np.flatnonzero(d.asked)}
r=estimate(d,ans,source_error=e,alpha=alpha)
print("seed 0: uniform size",len(U),"disputes",D,"verdict",r.verdict,"p",r.fail_p_value)
# Same dispute set, random seeds: rate
rng=np.random.default_rng(5); f=0; R=20000
for _ in range(R):
    d2=design(ids,None,budget=30,seed=int(rng.integers(2**62)))
    a2={ids[i]:(i in disputed) for i in np.flatnonzero(d2.asked)}
    f+=estimate(d2,a2,source_error=e,alpha=alpha).verdict==FAIL
print("same disputes, random seed: P(fail)=",f/R)
# (b) Seed shopping: re-drawing until fail. Prob at least one fail among K independent draws.
for K in [1,5,20]: print(f"K={K} redraws: P(some fail) <= {1-(1-0.857*alpha)**K:.3f} (worst exact per-draw 0.857*alpha)")
# (c) Correlated misses (outside the model): w.p. e the source answers 'one entity' for every ID.
N,e,alpha,vs=60,0.2,0.05,0.3
ids=list(range(N)); D=int(math.ceil(vs*N)); dam=np.zeros(N,bool); dam[:D]=True
rng=np.random.default_rng(7); v=0; R=20000
for _ in range(R):
    d=design(ids,None,budget=60,seed=int(rng.integers(2**62)))
    outage=rng.random()<e
    ans={i:(bool(dam[i]) and not outage) for i in np.flatnonzero(d.asked)}
    v+=estimate(d,ans,source_error=e,alpha=alpha,verify_share=vs).verdict==VERIFIED
print(f"correlated misses (avg miss = e={e}): P(false verified at theta={D/N})={v/R:.4f} vs alpha={alpha}")
# (d) Correlated false alarms (outside model): w.p. e every ID gets 'no'.
f=0
for _ in range(R):
    d=design(ids,None,budget=30,seed=int(rng.integers(2**62)))
    burst=rng.random()<e
    ans={i:burst for i in np.flatnonzero(d.asked)}
    f+=estimate(d,ans,source_error=e,alpha=alpha).verdict==FAIL
print(f"correlated false alarms (avg = e): P(false fail)={f/R:.4f}")
# (e) independent_errors=True with an AI aligned to fixed disputes (module docstring lines 46-53 say AI-proof)
N,e=60,0.2; ids=list(range(N)); D=12; p=np.zeros(N); p[:D]=1; s=np.where(p>0,1.0,1e-6)
f=0
for _ in range(R):
    d=design(ids,s,budget=12,seed=int(rng.integers(2**62)))
    ans={i:bool(p[i]) for i in np.flatnonzero(d.asked)}
    f+=estimate(d,ans,source_error=e,alpha=0.05,independent_errors=True).verdict==FAIL
print(f"independent_errors=True, aligned AI, fixed disputes: P(false fail)={f/R:.4f}")
